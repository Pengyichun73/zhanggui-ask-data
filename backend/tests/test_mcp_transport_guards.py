import asyncio
import json
import time
from datetime import timedelta
from unittest.mock import AsyncMock

import pytest

from zhanggui.mcp.authentication import Principal
from zhanggui.mcp.server import LocalAuthentication, authorization_context
from zhanggui.storage.models import utc_now_naive


def principal(identifier="credential"):
    return Principal("access:" + "a" * 48, identifier, frozenset({"catalog.read"}), utc_now_naive() + timedelta(days=1))


async def invoke(application, *, peer="127.0.0.1", headers=None, method="POST", path="/mcp"):
    messages = []
    async def send(message):
        messages.append(message)
    await application({"type": "http", "client": (peer, 12345), "path": path, "method": method,
                       "headers": headers or [(b"authorization", b"Bearer test")]}, AsyncMock(), send)
    return messages


async def successful_app(scope, receive, send):
    await send({"type": "http.response.start", "status": 200, "headers": [(b"cache-control", b"public")]})
    await send({"type": "http.response.body", "body": b"{}"})


@pytest.mark.asyncio
@pytest.mark.parametrize("arguments,expected", [
    ({"peer": "192.0.2.1", "headers": [(b"x-forwarded-for", b"127.0.0.1")]}, 403),
    ({"headers": [(b"origin", b"https://example.invalid")]}, 403),
    ({"method": "GET"}, 404), ({"method": "DELETE"}, 404), ({"path": "/mcp/other"}, 404),
])
async def test_transport_rejects_disallowed_requests_before_database(monkeypatch, arguments, expected):
    authentication = AsyncMock(return_value=principal())
    monkeypatch.setattr("zhanggui.mcp.server.authenticate", authentication)
    messages = await invoke(LocalAuthentication(successful_app, None, enabled=True), **arguments)
    assert messages[0]["status"] == expected
    authentication.assert_not_awaited()


@pytest.mark.asyncio
async def test_duplicate_authorization_is_not_silently_selected(monkeypatch):
    authentication = AsyncMock(return_value=principal())
    monkeypatch.setattr("zhanggui.mcp.server.authenticate", authentication)
    await invoke(LocalAuthentication(successful_app, None, enabled=True), headers=[(b"authorization", b"first"), (b"authorization", b"second")])
    assert authentication.call_args.args[0] is None


@pytest.mark.asyncio
async def test_container_mode_accepts_only_exact_gateway(monkeypatch):
    authentication = AsyncMock(return_value=principal())
    monkeypatch.setattr("zhanggui.mcp.server.authenticate", authentication)
    application = LocalAuthentication(successful_app, None, enabled=True, container_gateway="172.24.0.1")
    assert (await invoke(application, peer="172.24.0.1"))[0]["status"] == 200
    assert (await invoke(application, peer="172.24.0.2"))[0]["status"] == 403
    assert (await invoke(application, peer="127.0.0.1"))[0]["status"] == 200
    assert authentication.await_count == 2


@pytest.mark.parametrize("gateway", ["8.8.8.8", "127.0.0.1", "::1", "invalid"])
def test_container_gateway_must_be_private_ipv4(gateway):
    with pytest.raises(ValueError):
        LocalAuthentication(successful_app, None, enabled=True, container_gateway=gateway)


@pytest.mark.asyncio
async def test_request_rate_limit_does_not_leak_concurrency_slot(monkeypatch):
    monkeypatch.setattr("zhanggui.mcp.server.authenticate", AsyncMock(return_value=principal()))
    application = LocalAuthentication(successful_app, None, enabled=True)
    application.windows["credential"] = (time.monotonic(), 60)
    messages = await invoke(application)
    assert messages[0]["status"] == 429
    assert application.active == 0
    assert authorization_context.get() is None


@pytest.mark.asyncio
async def test_authentication_concurrency_is_bounded_and_cancellation_releases_it(monkeypatch):
    entered = asyncio.Event()
    wait = asyncio.Event()
    count = 0
    async def authenticate(*arguments, **keywords):
        nonlocal count
        count += 1
        if count == 4:
            entered.set()
        await wait.wait()
        return principal()
    monkeypatch.setattr("zhanggui.mcp.server.authenticate", authenticate)
    application = LocalAuthentication(successful_app, None, enabled=True)
    pending = [asyncio.create_task(invoke(application)) for index in range(4)]
    try:
        await asyncio.wait_for(entered.wait(), 1)
        messages = await invoke(application)
        assert messages[0]["status"] == 429
        assert count == 4
    finally:
        for task in pending:
            task.cancel()
        await asyncio.gather(*pending, return_exceptions=True)
    assert application.active == 0


@pytest.mark.asyncio
async def test_response_is_private_and_context_cleared_after_success(monkeypatch):
    monkeypatch.setattr("zhanggui.mcp.server.authenticate", AsyncMock(return_value=principal()))
    application = LocalAuthentication(successful_app, None, enabled=True)
    messages = await invoke(application)
    assert dict(messages[0]["headers"])[b"cache-control"] == b"no-store"
    assert application.active == 0
    assert authorization_context.get() is None


@pytest.mark.asyncio
async def test_downstream_failure_restores_context_without_double_response(monkeypatch):
    monkeypatch.setattr("zhanggui.mcp.server.authenticate", AsyncMock(return_value=principal()))
    async def failed_app(scope, receive, send):
        assert authorization_context.get() == "Bearer test"
        raise ValueError("private downstream details")
    application = LocalAuthentication(failed_app, None, enabled=True)
    with pytest.raises(ValueError):
        await invoke(application)
    assert application.active == 0
    assert authorization_context.get() is None


@pytest.mark.asyncio
async def test_authentication_timeout_returns_safe_error(monkeypatch):
    monkeypatch.setattr("zhanggui.mcp.server.authenticate", AsyncMock(side_effect=TimeoutError("private")))
    application = LocalAuthentication(successful_app, None, enabled=True)
    messages = await invoke(application)
    assert messages[0]["status"] == 503
    body = json.loads(messages[1]["body"])
    assert body["error"]["code"] == "MCP_REQUEST_UNAVAILABLE"
    assert application.active == 0
