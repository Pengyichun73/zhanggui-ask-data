from datetime import timedelta
from types import SimpleNamespace
from unittest.mock import AsyncMock

import pytest
from starlette.requests import Request

from zhanggui.api.routes.mcp import require_write_origin
from zhanggui.core.errors import PlatformError
from zhanggui.mcp.authentication import Principal, authenticate, credential_digest
from zhanggui.mcp.credentials import CredentialService
from zhanggui.mcp.tools import ReadToolService
from zhanggui.storage.models import utc_now_naive


TOKEN = "zg_mcp_" + "a" * 43
OWNER = "access:" + "a" * 48


class Session:
    def __init__(self, record):
        self.record = record

    async def __aenter__(self):
        return self

    async def __aexit__(self, *arguments):
        return False

    async def scalar(self, statement):
        return self.record


def key_record(**changes):
    values = {"id": "a" * 32, "owner_id": OWNER, "key_digest": credential_digest(TOKEN),
              "expires_at": utc_now_naive() + timedelta(days=1), "revoked_at": None,
              "scopes": ["catalog.read", "platform.self.read"]}
    return SimpleNamespace(**{**values, **changes})


@pytest.mark.asyncio
@pytest.mark.parametrize("changes", [
    {"revoked_at": utc_now_naive()}, {"expires_at": utc_now_naive() - timedelta(seconds=1)},
    {"scopes": ["admin.write"]}, {"scopes": []}, {"scopes": "catalog.read"},
    {"owner_id": "other-owner"}, {"key_digest": "0" * 64},
])
async def test_invalid_credentials_never_fall_back_to_local_owner(changes):
    with pytest.raises(PlatformError) as caught:
        await authenticate("Bearer " + TOKEN, lambda: Session(key_record(**changes)), enabled=True)
    assert caught.value.status_code == 401


@pytest.mark.asyncio
async def test_authentication_rechecks_revocation_on_next_call():
    record = key_record()
    principal = await authenticate("Bearer " + TOKEN, lambda: Session(record), enabled=True)
    assert principal.owner_id == OWNER
    record.revoked_at = utc_now_naive()
    with pytest.raises(PlatformError) as caught:
        await authenticate("Bearer " + TOKEN, lambda: Session(record), enabled=True)
    assert caught.value.code == "MCP_CREDENTIAL_INVALID"


@pytest.mark.asyncio
@pytest.mark.parametrize("enabled,expected", [(False, "MCP_DISABLED"), (True, "MCP_AUTHENTICATION_UNAVAILABLE")])
async def test_disabled_and_missing_database_fail_closed(enabled, expected):
    with pytest.raises(PlatformError) as caught:
        await authenticate("Bearer " + TOKEN, None, enabled=enabled)
    assert caught.value.code == expected


@pytest.mark.asyncio
async def test_run_projection_excludes_stored_answer_and_error(monkeypatch):
    principal = Principal(OWNER, "a" * 32, frozenset({"platform.self.read"}), utc_now_naive() + timedelta(days=1))
    auth = AsyncMock(return_value=principal)
    monkeypatch.setattr("zhanggui.mcp.tools.authenticate", auth)
    run_id = "d3d98173-2a07-4738-b9f5-666d0fabdc36"
    record = SimpleNamespace(id=run_id, session_id="session", mode="knowledge", status="completed",
                             created_at=utc_now_naive(), attempt=1, last_event_sequence=3,
                             result_json={"private": "answer"}, error_json={"private": "error"})
    repository = SimpleNamespace(get_run=AsyncMock(return_value=record))
    service = ReadToolService(None, repository, enabled=True)
    result = await service.call_tool("Bearer " + TOKEN, "platform_get_run", {"run_id": run_id})
    repository.get_run.assert_awaited_once_with(OWNER, run_id)
    assert set(result) == {"run_id", "session_id", "mode", "status", "created_at", "attempt", "last_event_sequence"}
    await service.list_tools("Bearer " + TOKEN)
    assert auth.await_count == 2


@pytest.mark.asyncio
async def test_hidden_tool_is_still_scope_checked(monkeypatch):
    principal = Principal(OWNER, "a" * 32, frozenset({"platform.self.read"}), utc_now_naive() + timedelta(days=1))
    monkeypatch.setattr("zhanggui.mcp.tools.authenticate", AsyncMock(return_value=principal))
    service = ReadToolService(None, None, enabled=True)
    with pytest.raises(PlatformError) as caught:
        await service.call_tool("Bearer " + TOKEN, "catalog_search", {})
    assert caught.value.code == "MCP_SCOPE_REQUIRED"


@pytest.mark.asyncio
async def test_client_cannot_override_owner(monkeypatch):
    principal = Principal(OWNER, "a" * 32, frozenset({"platform.self.read"}), utc_now_naive() + timedelta(days=1))
    monkeypatch.setattr("zhanggui.mcp.tools.authenticate", AsyncMock(return_value=principal))
    with pytest.raises(PlatformError) as caught:
        await ReadToolService(None, None, enabled=True).call_tool("Bearer " + TOKEN, "platform_list_sessions", {"owner_id": "local-user"})
    assert caught.value.code == "MCP_ARGUMENTS_INVALID"


@pytest.mark.asyncio
async def test_cli_revoke_rejects_invalid_id_before_database():
    with pytest.raises(PlatformError) as caught:
        await CredentialService(None).revoke(OWNER, "invalid")
    assert caught.value.code == "MCP_CREDENTIAL_ID_INVALID"


@pytest.mark.parametrize("origin,intent,site,allowed", [
    ("https://ask.example", "mcp-keys.v1", "same-origin", True),
    ("https://evil.example", "mcp-keys.v1", "same-origin", False),
    ("https://ask.example", "wrong", "same-origin", False),
    ("https://ask.example", "mcp-keys.v1", "cross-site", False),
])
def test_web_key_writes_require_configured_origin_and_intent(origin, intent, site, allowed):
    settings = SimpleNamespace(mcp_management_origins="https://ask.example")
    headers = [(b"origin", origin.encode()), (b"x-mcp-intent", intent.encode()), (b"sec-fetch-site", site.encode())]
    request = Request({"type": "http", "headers": headers, "app": SimpleNamespace(state=SimpleNamespace(settings=settings))})
    if allowed:
        require_write_origin(request)
    else:
        with pytest.raises(PlatformError) as caught:
            require_write_origin(request)
        assert caught.value.status_code == 403
