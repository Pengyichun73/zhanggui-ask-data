import asyncio
import json
from contextlib import asynccontextmanager

import httpx2
from httpcore2._backends.auto import AutoBackend

from zhanggui.core.errors import PlatformError
from zhanggui.mcp_client.crypto import decrypt_secret
from zhanggui.mcp_client.ssrf import assert_resolved_target, validate_endpoint


def validate_auth(auth_type, header, token):
    forbidden = {'host', 'cookie', 'connection', 'content-length', 'transfer-encoding', 'origin', 'referer', 'proxy-authorization', 'accept', 'content-type'}
    if header and (header.lower() in forbidden or header.lower().startswith(('x-forwarded-', 'sec-', 'cf-'))):
        raise PlatformError('MCP_EXTERNAL_AUTH_INVALID', '该请求头不能用于外部凭据。', 422)
    if token and any(ord(char) < 32 or ord(char) == 127 for char in token):
        raise PlatformError('MCP_EXTERNAL_AUTH_INVALID', '外部凭据包含无效字符。', 422)
    if auth_type != 'none' and not token:
        raise PlatformError('MCP_EXTERNAL_SECRET_INVALID', '外部服务凭据未配置。', 409)


def headers_for(settings, server):
    secret = decrypt_secret(settings, server.encrypted_secret)
    headers = {'Accept': 'application/json, text/event-stream'}
    if server.auth_type == 'none':
        return headers
    token = str(secret.get('token') or secret.get('api_key') or '')
    validate_auth(server.auth_type, server.auth_header_name, token)
    if not token:
        raise PlatformError('MCP_EXTERNAL_SECRET_INVALID', '外部服务凭据未配置。', 409)
    if server.auth_type == 'bearer':
        headers['Authorization'] = f'Bearer {token}'
    elif server.auth_type == 'api_key_header':
        name = server.auth_header_name or 'X-API-Key'
        headers[name] = token
    else:
        raise PlatformError('MCP_EXTERNAL_AUTH_UNSUPPORTED', '当前仅支持 Bearer 和自定义请求头凭据。', 422)
    return headers


class ValidatedBackend(AutoBackend):
    def __init__(self, settings, endpoint):
        self.settings, self.endpoint = settings, endpoint
        self.target, self.port = validate_endpoint(settings, endpoint)

    async def connect_tcp(self, host, port, timeout=None, local_address=None, socket_options=None):
        if host != self.target.hostname or port != self.port:
            raise PlatformError('MCP_EXTERNAL_ENDPOINT_DENIED', '外部服务不得切换连接目标。', 422)
        addresses = await asyncio.to_thread(assert_resolved_target, self.settings, self.endpoint)
        return await super().connect_tcp(addresses[0], port, timeout, local_address, socket_options)


class ValidatedTransport(httpx2.AsyncHTTPTransport):
    def __init__(self, settings, endpoint):
        super().__init__(trust_env=False, retries=0)
        self.origin = httpx2.URL(endpoint)
        self._pool._network_backend = ValidatedBackend(settings, endpoint)

    async def handle_async_request(self, request):
        if (request.url.scheme, request.url.host, request.url.port) != (self.origin.scheme, self.origin.host, self.origin.port):
            raise PlatformError('MCP_EXTERNAL_ENDPOINT_DENIED', '外部服务不得跨源重定向。', 422)
        return await super().handle_async_request(request)


@asynccontextmanager
async def open_session(settings, server):
    from mcp import ClientSession
    from mcp.client.sse import sse_client
    from mcp.client.streamable_http import streamable_http_client

    timeout = max(1, min(int(server.timeout_ms or 15000), 60000)) / 1000
    headers = headers_for(settings, server)
    async with asyncio.timeout(timeout):
        async with httpx2.AsyncClient(transport=ValidatedTransport(settings, server.endpoint_url), headers=headers, timeout=timeout, trust_env=False, follow_redirects=False) as http:
            if server.transport == 'sse':
                def factory(**kwargs):
                    return httpx2.AsyncClient(transport=ValidatedTransport(settings, server.endpoint_url), timeout=timeout, trust_env=False, follow_redirects=False, **{key: value for key, value in kwargs.items() if key in {'headers', 'auth'}})
                connection = sse_client(server.endpoint_url, headers=headers, timeout=timeout, sse_read_timeout=timeout, httpx_client_factory=factory)
            else:
                connection = streamable_http_client(server.endpoint_url, http_client=http)
            async with connection as streams:
                async with ClientSession(*streams, read_timeout_seconds=timeout) as session:
                    await session.initialize()
                    yield session


async def discover_tools(settings, server):
    discovered, cursors = [], set()
    async with open_session(settings, server) as client:
        cursor = None
        for _ in range(20):
            from mcp.types import PaginatedRequestParams
            page = await client.list_tools(params=PaginatedRequestParams(cursor=cursor) if cursor else None)
            discovered.extend(tool_snapshot(tool) for tool in page.tools)
            if len(discovered) > 200:
                break
            cursor = page.next_cursor
            if not cursor:
                if len({tool['name'] for tool in discovered}) != len(discovered):
                    break
                return discovered
            if cursor in cursors:
                break
            cursors.add(cursor)
    raise PlatformError('MCP_EXTERNAL_TOOLS_INVALID', '工具目录过大或分页无效。', 422)


def tool_snapshot(tool):
    from zhanggui.mcp_client.policy import namespaced
    namespaced('validation', tool.name)
    annotations = getattr(tool, 'annotations', None)
    schema = tool.input_schema
    if not isinstance(schema, dict) or len(json.dumps(schema).encode()) > 32768:
        raise PlatformError('MCP_EXTERNAL_TOOLS_INVALID', '工具参数定义无效或过大。', 422)
    return {'name': str(tool.name)[:128], 'description': str(tool.description or '')[:1000], 'input_schema': schema,
            'read_only_hint': getattr(annotations, 'readOnlyHint', False) is True,
            'destructive_hint': getattr(annotations, 'destructiveHint', True) is not False,
            'enabled': False, 'admin_readonly': False}


def result_payload(result):
    content = []
    for item in getattr(result, 'content', []) or []:
        text = getattr(item, 'text', None)
        content.append({'type': getattr(item, 'type', 'text'), 'text': text} if text is not None else {'type': getattr(item, 'type', 'unknown')})
    return {'is_error': bool(getattr(result, 'is_error', False)), 'content': content, 'structured': getattr(result, 'structured_content', None)}
