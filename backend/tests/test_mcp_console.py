from datetime import timedelta
from unittest.mock import AsyncMock

import pytest

from zhanggui.core.errors import PlatformError
from zhanggui.mcp.authentication import Principal
from zhanggui.mcp.console import ConsoleReader
from zhanggui.storage.models import utc_now_naive


@pytest.mark.asyncio
async def test_console_owner_check_precedes_tool_read(monkeypatch):
    principal = Principal("local-user", "credential", frozenset({"catalog.read"}), utc_now_naive() + timedelta(days=1))
    monkeypatch.setattr("zhanggui.mcp.console.authenticate", AsyncMock(return_value=principal))
    reader = ConsoleReader(None, None, enabled=True)
    reader.service.call_tool = AsyncMock()
    with pytest.raises(PlatformError) as failure:
        await reader.call("access:" + "a" * 48, "Bearer private", "catalog_search", {})
    assert failure.value.code == "MCP_CREDENTIAL_OWNER_MISMATCH"
    reader.service.call_tool.assert_not_awaited()
    assert reader.active == 0


@pytest.mark.asyncio
async def test_console_reuses_tool_service_and_limits_calls(monkeypatch):
    principal = Principal("local-user", "credential", frozenset({"catalog.read"}), utc_now_naive() + timedelta(days=1))
    monkeypatch.setattr("zhanggui.mcp.console.authenticate", AsyncMock(return_value=principal))
    reader = ConsoleReader(None, None, enabled=True)
    reader.service.call_tool = AsyncMock(return_value={"items": []})
    for attempt in range(60):
        assert await reader.call("local-user", "Bearer private", "catalog_search", {}) == {"items": []}
    with pytest.raises(PlatformError) as failure:
        await reader.call("local-user", "Bearer private", "catalog_search", {})
    assert failure.value.code == "MCP_RATE_LIMITED"
    assert reader.service.call_tool.await_count == 60
    assert reader.active == 0


@pytest.mark.asyncio
async def test_console_auth_timeout_is_safe(monkeypatch):
    monkeypatch.setattr("zhanggui.mcp.console.authenticate", AsyncMock(side_effect=TimeoutError))
    reader = ConsoleReader(None, None, enabled=True)
    with pytest.raises(PlatformError) as failure:
        await reader.call("local-user", "Bearer private", "catalog_search", {})
    assert failure.value.code == "MCP_AUTHENTICATION_UNAVAILABLE"
    assert reader.active == 0


@pytest.mark.asyncio
async def test_console_full_concurrency_rejects_before_auth(monkeypatch):
    authentication = AsyncMock()
    monkeypatch.setattr("zhanggui.mcp.console.authenticate", authentication)
    reader = ConsoleReader(None, None, enabled=True)
    reader.active = 4
    with pytest.raises(PlatformError) as failure:
        await reader.call("local-user", "Bearer private", "catalog_search", {})
    assert failure.value.status_code == 429
    authentication.assert_not_awaited()
    assert reader.active == 4
