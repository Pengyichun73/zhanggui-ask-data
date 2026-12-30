import re
import os
from typing import Annotated, Any, Literal

from fastapi import APIRouter, Depends, Path, Query, Request, Response
from pydantic import Field, JsonValue, SecretStr
from sqlalchemy import func, select

from zhanggui.mcp_client.client import validate_auth
from zhanggui.mcp_client.ssrf import validate_endpoint
from zhanggui.api.dependencies import get_owner_id, require_admin_permission
from zhanggui.catalog.schemas import StrictModel
from zhanggui.core.errors import PlatformError
from zhanggui.mcp_client.executor import ExternalMcpExecutor
from zhanggui.mcp_client.models import ExternalMcpAuditLog
from zhanggui.mcp_client.registry import ExternalMcpRegistry
from zhanggui.mcp_client.access import active_access
from zhanggui.api.routes.mcp import require_write_origin


async def external_guard(request: Request, response: Response):
    response.headers['Cache-Control'] = 'no-store'
    if not request.app.state.settings.mcp_external_enabled:
        raise PlatformError('MCP_EXTERNAL_DISABLED', '外部 MCP 接入尚未开放。', 404)
    if request.app.state.session_factory is None:
        raise PlatformError('DEPENDENCY_UNAVAILABLE', '平台数据库未配置。', 503)
    if request.method not in {'GET', 'HEAD', 'OPTIONS'}:
        require_write_origin(request)


router = APIRouter(prefix='/mcp/external', tags=['mcp-external'], dependencies=[Depends(external_guard)])
ServerId = Annotated[str, Path(pattern=r'^[0-9a-f]{32}$')]
Slug = Annotated[str, Field(pattern=r'^[a-z][a-z0-9_]{1,46}$')]


class ToolChange(StrictModel):
    name: str = Field(min_length=1, max_length=128)
    enabled: bool
    readonly: bool = False


class CreateServer(StrictModel):
    slug: Slug
    display_name: str = Field(min_length=1, max_length=120)
    transport: Literal['streamable_http', 'sse'] = 'streamable_http'
    endpoint_url: str = Field(min_length=8, max_length=1024)
    auth_type: Literal['none', 'bearer', 'api_key_header'] = 'bearer'
    auth_header_name: str | None = Field(None, pattern=r'^[A-Za-z0-9-]{1,64}$')
    secret: SecretStr | None = Field(None, min_length=1, max_length=4096)
    allowed_roles: list[Literal['super_admin', 'platform_admin', 'catalog_admin', 'knowledge_admin', 'auditor', 'operations_reader', 'customer_user']] = Field(min_length=1, max_length=7)
    readonly_only: bool = True
    timeout_ms: int = Field(15000, ge=1000, le=60000)


class UpdateServer(StrictModel):
    expected_version: int = Field(ge=1)
    display_name: str | None = Field(None, min_length=1, max_length=120)
    transport: Literal['streamable_http', 'sse'] | None = None
    endpoint_url: str | None = Field(None, min_length=8, max_length=1024)
    auth_type: Literal['none', 'bearer', 'api_key_header'] | None = None
    auth_header_name: str | None = Field(None, pattern=r'^[A-Za-z0-9-]{1,64}$')
    secret: SecretStr | None = Field(None, min_length=1, max_length=4096)
    allowed_roles: list[Literal['super_admin', 'platform_admin', 'catalog_admin', 'knowledge_admin', 'auditor', 'operations_reader', 'customer_user']] | None = Field(None, min_length=1, max_length=7)
    readonly_only: bool | None = None
    timeout_ms: int | None = Field(None, ge=1000, le=60000)
    enabled: bool | None = None
    tools: list[ToolChange] | None = Field(None, max_length=200)


class InvokeTool(StrictModel):
    name: str = Field(pattern=r'^ext__[a-z][a-z0-9_]{1,46}__[A-Za-z][A-Za-z0-9_.-]{0,127}$')
    arguments: dict[str, JsonValue] = Field(default_factory=dict, max_length=30)


def registry(request: Request):
    if request.app.state.session_factory is None:
        raise PlatformError('DEPENDENCY_UNAVAILABLE', '平台数据库未配置。', 503)
    return ExternalMcpRegistry(request.app.state.session_factory, request.app.state.settings)


class ImportJsonRequest(StrictModel):
    mcpServers: dict[str, dict[str, Any]] = Field(min_length=1, max_length=20)
    auto_sync: bool = True
    allowed_roles: list[Literal['super_admin', 'platform_admin', 'catalog_admin', 'knowledge_admin', 'auditor', 'operations_reader', 'customer_user']] = Field(
        default_factory=lambda: ['super_admin', 'platform_admin'],
        min_length=1,
        max_length=7,
    )
    readonly_only: bool = True


_FORBIDDEN_STDIO_KEYS = {'command', 'args', 'env', 'cwd'}


def _normalize_slug(raw_name: str) -> str:
    slug = re.sub(r'[^a-z0-9_]+', '_', raw_name.strip().lower()).strip('_')
    if not slug or not slug[0].isalpha():
        slug = f'mcp_{slug}' if slug else 'mcp_server'
    return slug[:47]


def prepare_import(payload, settings):
    prepared = {}
    for raw_name, cfg in payload.mcpServers.items():
        if not raw_name.strip() or len(raw_name) > 120:
            raise ValueError()
        if not isinstance(cfg, dict):
            raise PlatformError('MCP_EXTERNAL_INVALID_JSON', f'服务 "{raw_name}" 配置必须为 JSON 对象。', 422)
        bad_keys = _FORBIDDEN_STDIO_KEYS.intersection(cfg.keys())
        raw_type = str(cfg.get('type') or cfg.get('transport') or 'streamable_http').strip().lower()
        if bad_keys or raw_type == 'stdio':
            raise PlatformError(
                'MCP_EXTERNAL_STDIO_FORBIDDEN',
                f'服务 "{raw_name}" 包含本地进程字段 ({", ".join(sorted(bad_keys)) or "stdio"})。网页端外接 MCP 仅支持 HTTP/HTTPS 协议，本地 npx/uvx 服务请通过 supergateway 转为 HTTP 后接入。',
                422,
            )
        if raw_type in {'streamable-http', 'streamable_http', 'http'}:
            transport: Literal['streamable_http', 'sse'] = 'streamable_http'
        elif raw_type == 'sse':
            transport = 'sse'
        else:
            raise PlatformError('MCP_EXTERNAL_UNSUPPORTED_TRANSPORT', f'服务 "{raw_name}" 不支持该传输协议，仅支持 streamable-http 或 sse。', 422)

        if cfg.keys() - {'type', 'transport', 'url', 'headers', 'secret_env', 'timeout_sec', 'timeout'} or ('type' in cfg and 'transport' in cfg) or ('timeout' in cfg and 'timeout_sec' in cfg):
            raise ValueError()
        url = str(cfg.get('url') or '').strip()
        if not url:
            raise PlatformError('MCP_EXTERNAL_URL_REQUIRED', f'服务 "{raw_name}" 缺少有效的 HTTP/HTTPS url 字段。', 422)

        headers = cfg.get('headers', {})
        if not isinstance(headers, dict) or len(headers) > 1:
            raise PlatformError('MCP_EXTERNAL_AUTH_INVALID', '每项服务仅支持一个凭据请求头。', 422)
        auth_type, auth_header_name, secret = 'none', None, None
        secret_env = cfg.get('secret_env')
        if secret_env is not None:
            prefixes = tuple(
                p.strip()
                for p in str(getattr(settings, 'mcp_external_allowed_env_prefixes', 'FIRECRAWL_,EXT_MCP_')).split(',')
                if p.strip()
            )
            if (
                not isinstance(secret_env, str)
                or not re.fullmatch(r'[A-Z][A-Z0-9_]{2,63}', secret_env)
                or not any(secret_env.startswith(p) for p in prefixes)
            ):
                raise PlatformError('MCP_EXTERNAL_SECRET_REF_INVALID', f'secret_env 只允许受控前缀 ({", ".join(prefixes)}) 的环境变量名。', 422)
            env_token = os.environ.get(secret_env)
            if not env_token:
                raise PlatformError('MCP_EXTERNAL_SECRET_UNAVAILABLE', f'服务器环境变量 {secret_env} 未配置。', 422)
            headers = {'Authorization': f'Bearer {env_token}'}
        if headers:
            header, token = next(iter(headers.items()))
            if not isinstance(token, str) or not token.strip():
                raise ValueError()
            auth_type, auth_header_name = 'api_key_header', header
            if header.lower() == 'authorization':
                if not token.lower().startswith('bearer '):
                    raise PlatformError('MCP_EXTERNAL_AUTH_INVALID', 'Authorization 仅支持 Bearer。', 422)
                auth_type, auth_header_name, token = 'bearer', None, token[7:]
            validate_auth(auth_type, auth_header_name, token)
            if not token.strip() or '${' in token:
                raise ValueError()
            secret = SecretStr(token.strip())
        validate_endpoint(settings, url)
        seconds = cfg.get('timeout_sec', cfg.get('timeout', 15))
        if type(seconds) not in (int, float) or not 1 <= seconds <= 60:
            raise ValueError()
        timeout_ms = int(seconds * 1000)
        create_req = CreateServer(
            slug=_normalize_slug(raw_name),
            display_name=raw_name.strip()[:120] or _normalize_slug(raw_name),
            transport=transport,
            endpoint_url=url,
            auth_type=auth_type,
            auth_header_name=auth_header_name,
            secret=secret,
            allowed_roles=payload.allowed_roles,
            readonly_only=payload.readonly_only,
            timeout_ms=timeout_ms,
        )
        if '__' in create_req.slug or create_req.slug in prepared:
            raise PlatformError('MCP_EXTERNAL_SLUG_INVALID', '批次内服务标识重复或无效。', 422)
        prepared[create_req.slug] = (raw_name, create_req)
    return prepared.values()


@router.post('/import-json', status_code=201)
async def import_mcp_json(payload: ImportJsonRequest, request: Request, owner: str = Depends(get_owner_id)):
    reg = registry(request)
    imported: list[dict[str, Any]] = []
    errors: list[dict[str, str]] = []
    try:
        prepared = prepare_import(payload, request.app.state.settings)
    except (ValueError, TypeError, OverflowError):
        raise PlatformError('MCP_EXTERNAL_INVALID_JSON', '请核对服务名称、地址、超时与凭据格式。', 422) from None
    for raw_name, create_req in prepared:
        try:
            created = await reg.create(owner, create_req)
        except Exception as failure:
            message = failure.message if isinstance(failure, PlatformError) else '创建未完成，请回读服务列表。'
            errors.append({'name': raw_name, 'stage': 'create', 'message': message})
            continue
        if payload.auto_sync:
            try:
                created = await reg.sync(owner, created['id'])
                if created['health_status'] != 'healthy':
                    errors.append({'name': raw_name, 'stage': 'sync', 'message': created['last_error'] or '同步失败'})
            except Exception:
                errors.append({'name': raw_name, 'stage': 'sync', 'message': '已创建，请在服务列表重试同步。'})
        imported.append(created)
    return {'imported': imported, 'errors': errors}


@router.get('/servers')
async def list_servers(request: Request, owner: str = Depends(get_owner_id), offset: int = Query(0, ge=0), limit: int = Query(15, ge=1, le=50)):
    return await registry(request).list(owner, offset, limit)


@router.post('/servers', status_code=201)
async def create_server(payload: CreateServer, request: Request, owner: str = Depends(get_owner_id)):
    return await registry(request).create(owner, payload)


@router.patch('/servers/{server_id}')
async def update_server(server_id: ServerId, payload: UpdateServer, request: Request, owner: str = Depends(get_owner_id)):
    return await registry(request).update(owner, server_id, payload)


@router.post('/servers/{server_id}/sync')
async def sync_server(server_id: ServerId, request: Request, owner: str = Depends(get_owner_id)):
    return await registry(request).sync(owner, server_id)


@router.delete('/servers/{server_id}')
async def delete_server(server_id: ServerId, request: Request, owner: str = Depends(get_owner_id)):
    return await registry(request).delete(owner, server_id)


@router.get('/tools')
async def visible_tools(request: Request, owner: str = Depends(get_owner_id)):
    async with request.app.state.session_factory() as session:
        access = await active_access(session, owner)
    items = await ExternalMcpRegistry(request.app.state.session_factory, request.app.state.settings).enabled_tools(access['roles'], owner=owner)
    return {'items': [{'name': item['namespaced_name'], 'description': item.get('description') or '', 'server': item['display_name'], 'readonly': bool(item.get('read_only_hint')), 'scope': item.get('scope', 'shared')} for item in items]}


@router.post('/tools/call')
async def call_tool(payload: InvokeTool, request: Request, owner: str = Depends(get_owner_id)):
    async with request.app.state.session_factory() as session:
        access = await active_access(session, owner)
    result = await ExternalMcpExecutor(request.app.state.session_factory, request.app.state.settings).call(owner=owner, roles=access['roles'], namespaced_name=payload.name, arguments=payload.arguments)
    return {'result': result, 'external_data': True}


@router.get('/audit')
async def audit(request: Request, owner: str = Depends(get_owner_id), offset: int = Query(0, ge=0), limit: int = Query(15, ge=1, le=100)):
    async with request.app.state.session_factory() as session:
        access = await active_access(session, owner)
    admin = 'audit.read' in access['permissions']
    async with request.app.state.session_factory() as session:
        condition = [] if admin else [ExternalMcpAuditLog.user_id == owner]
        total = await session.scalar(select(func.count()).select_from(ExternalMcpAuditLog).where(*condition))
        rows = list(await session.scalars(select(ExternalMcpAuditLog).where(*condition).order_by(ExternalMcpAuditLog.created_at.desc()).offset(offset).limit(limit)))
    return {'items': [{'id': row.id, 'run_id': row.run_id, 'server_slug': row.server_slug, 'tool': row.namespaced_tool, 'outcome': row.outcome, 'duration_ms': row.duration_ms, 'error_code': row.error_code, 'created_at': row.created_at.isoformat() + 'Z'} for row in rows], 'total': int(total or 0), 'offset': offset, 'limit': limit, 'scope': 'all' if admin else 'self'}
