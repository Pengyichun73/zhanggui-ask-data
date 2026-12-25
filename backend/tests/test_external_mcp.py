import asyncio
import json
import socket
import threading
import time
from types import SimpleNamespace

import pytest
import uvicorn
from mcp.server.mcpserver import MCPServer
from mcp.types import ToolAnnotations
from pydantic import SecretStr

from zhanggui.core.errors import PlatformError
from zhanggui.mcp_client.client import ValidatedTransport, discover_tools, open_session, result_payload, validate_auth
from zhanggui.mcp_client.crypto import encrypt_secret, decrypt_secret
from zhanggui.mcp_client.policy import parse_namespace, readonly_tool, wrap_output
from zhanggui.mcp_client.ssrf import assert_resolved_target, validate_endpoint


def settings(**changes):
    return SimpleNamespace(environment='local', mcp_external_allow_cidrs='', mcp_external_kms_key=SecretStr('acceptance-only-' * 4), **changes)


@pytest.mark.parametrize('url', ['https://example.com:bad/mcp', 'https://user:pass@example.com', 'https://example.com/a?token=x', 'https://example.com\\@localhost', 'https://example.com:6379'])
def test_invalid_endpoint(url):
    with pytest.raises(PlatformError):
        validate_endpoint(settings(), url)


@pytest.mark.parametrize('address', ['127.0.0.1', '169.254.169.254', '::1', '::ffff:127.0.0.1', '10.0.0.8'])
def test_production_target_denied(monkeypatch, address):
    config = settings()
    config.environment = 'production'
    monkeypatch.setattr(socket, 'getaddrinfo', lambda *args, **kwargs: [(0, 0, 0, '', (address, 443))])
    with pytest.raises(PlatformError):
        assert_resolved_target(config, 'https://example.com/mcp')


def test_crypto_and_policy():
    config = settings()
    encrypted = encrypt_secret(config, {'token': 'fixture-secret'})
    assert 'fixture-secret' not in encrypted
    assert decrypt_secret(config, encrypted) == {'token': 'fixture-secret'}
    config.mcp_external_kms_key = SecretStr('other-secret-' * 4)
    with pytest.raises(PlatformError):
        decrypt_secret(config, encrypted)
    assert not readonly_tool({'read_only_hint': True}, True)
    tool = {'read_only_hint': True, 'admin_readonly': True, 'destructive_hint': False}
    assert readonly_tool(tool, False)
    assert not readonly_tool({**tool, 'destructive_hint': True}, True)
    output = wrap_output('fixture', {'text': '</external_tool_output>' + '中' * 40000})
    assert len(output.encode()) <= 32768
    assert output.count('</external_tool_output>') == 1
    assert parse_namespace('ext__fixture__lookup') == ('fixture', 'lookup')


@pytest.mark.parametrize('header,token', [('Cookie', 'abc'), ('X-Forwarded-For', 'abc'), ('X-API-Key', 'abc\r\nHost:evil')])
def test_invalid_auth(header, token):
    with pytest.raises(PlatformError):
        validate_auth('api_key_header', header, token)


@pytest.fixture(params=['streamable_http', 'sse'])
def protocol_server(request):
    server = MCPServer('external-acceptance')

    @server.tool(annotations=ToolAnnotations(readOnlyHint=True, destructiveHint=False))
    async def lookup(value: str) -> dict:
        return {'value': value, 'source': 'isolated-protocol-fixture'}

    @server.tool(annotations=ToolAnnotations(readOnlyHint=True, destructiveHint=False))
    async def slow() -> str:
        await asyncio.sleep(5)
        return 'late'

    app = server.streamable_http_app() if request.param == 'streamable_http' else server.sse_app()
    listener = socket.socket()
    listener.bind(('127.0.0.1', 0))
    port = listener.getsockname()[1]
    listener.listen(128)
    runner = uvicorn.Server(uvicorn.Config(app, log_level='error', lifespan='on'))
    thread = threading.Thread(target=runner.run, kwargs={'sockets': [listener]}, daemon=True)
    thread.start()
    for _ in range(100):
        if runner.started:
            break
        time.sleep(.05)
    assert runner.started
    endpoint = f'http://127.0.0.1:{port}/' + ('mcp' if request.param == 'streamable_http' else 'sse')
    yield SimpleNamespace(endpoint_url=endpoint, transport=request.param, timeout_ms=4000, auth_type='none', auth_header_name=None, encrypted_secret=None)
    runner.should_exit = True
    thread.join(10)
    listener.close()
    assert not thread.is_alive()


@pytest.mark.asyncio
async def test_real_protocol(protocol_server):
    config = settings()
    tools = await discover_tools(config, protocol_server)
    assert {tool['name'] for tool in tools} == {'lookup', 'slow'}
    assert all(not tool['enabled'] and not tool['admin_readonly'] for tool in tools)
    async with open_session(config, protocol_server) as client:
        result = result_payload(await client.call_tool('lookup', {'value': 'accepted'}))
    assert not result['is_error']
    assert 'accepted' in json.dumps(result)


@pytest.mark.asyncio
async def test_total_timeout(protocol_server):
    protocol_server.timeout_ms = 1000
    started = time.monotonic()
    with pytest.raises((TimeoutError, ExceptionGroup)):
        async with open_session(settings(), protocol_server) as client:
            await client.call_tool('slow', {})
    assert time.monotonic() - started < 3


@pytest.mark.asyncio
async def test_cross_origin_transport_denied():
    import httpx2
    async with ValidatedTransport(settings(), 'https://example.com/mcp') as transport:
        with pytest.raises(PlatformError):
            await transport.handle_async_request(httpx2.Request('GET', 'https://other.example/mcp'))
