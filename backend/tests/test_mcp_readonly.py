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
async def test_ai_tools_are_visible_only_for_granted_scopes(monkeypatch):
    principal = Principal(
        OWNER, "a" * 32,
        frozenset({"ai.submit", "ai.result.read", "ai.knowledge.read"}),
        utc_now_naive() + timedelta(days=1),
    )
    monkeypatch.setattr("zhanggui.mcp.tools.authenticate", AsyncMock(return_value=principal))
    tools = await ReadToolService(None, SimpleNamespace(), enabled=True).list_tools("Bearer " + TOKEN)
    names = {tool["name"] for tool in tools}
    assert {"ai_create_session", "ai_submit_task", "ai_get_task"}.issubset(names)
    assert "ai_create_service_case" not in names


@pytest.mark.asyncio
async def test_ai_service_case_uses_auto_session_and_auto_task(monkeypatch):
    principal = Principal(
        OWNER, "a" * 32,
        frozenset({"ai.submit", "ai.service.read"}),
        utc_now_naive() + timedelta(days=1),
    )
    monkeypatch.setattr("zhanggui.mcp.tools.authenticate", AsyncMock(return_value=principal))
    repository = SimpleNamespace(
        create_session=AsyncMock(return_value=SimpleNamespace(id="session-1", mode="auto", version=1)),
        get_session=AsyncMock(return_value=SimpleNamespace(mode="auto")),
        create_run=AsyncMock(return_value=(SimpleNamespace(
            id="run-service-1", session_id="session-1", mode="auto", status="queued",
        ), True)),
    )
    case_repository = SimpleNamespace(create=AsyncMock(return_value={
        "case_id": "case-1", "session_id": "session-1", "version": 1, "status": "open",
    }))
    service = ReadToolService(None, repository, enabled=True, case_repository=case_repository)

    session = await service.call_tool("Bearer " + TOKEN, "ai_create_session", {"mode": "auto"})
    assert session["session_id"] == "session-1"

    case = await service.call_tool("Bearer " + TOKEN, "ai_create_service_case", {
        "session_id": "session-1", "idempotency_key": "case-1",
    })
    assert case["case_id"] == "case-1"
    case_repository.create.assert_awaited_once_with(OWNER, "session-1", "case-1", None)

    result = await service.call_tool("Bearer " + TOKEN, "ai_submit_task", {
        "session_id": "session-1", "query": "查询我的订单物流", "mode": "auto",
        "case_id": "case-1", "expected_case_version": 1, "idempotency_key": "run-1",
    })
    assert result["mode"] == "auto"
    request = repository.create_run.await_args.kwargs
    assert request["capability_id"] == "orchestration.auto"
    assert request["input_value"]["case_id"] == "case-1"


@pytest.mark.asyncio
@pytest.mark.parametrize("tool_name", ["ai_get_task", "ai_submit_input", "ai_cancel_task"])
@pytest.mark.parametrize("credential_scope,case_id,allowed", [
    ("ai.service.read", "case-1", True),
    ("ai.knowledge.read", "case-1", False),
    ("ai.service.read", None, False),
    ("ai.knowledge.read", None, True),
])
async def test_auto_task_lifecycle_scope_uses_stored_context(monkeypatch, tool_name, credential_scope, case_id, allowed):
    principal = Principal(OWNER, "a" * 32, frozenset({"ai.submit", "ai.result.read", credential_scope}),
                          utc_now_naive() + timedelta(days=1))
    monkeypatch.setattr("zhanggui.mcp.tools.authenticate", AsyncMock(return_value=principal))
    run_id = "d3d98173-2a07-4738-b9f5-666d0fabdc36"
    record = SimpleNamespace(id=run_id, session_id="session-1", mode="auto", status="waiting_input",
                             capability_id="orchestration.auto", input_json={"query": "查询订单", "case_id": case_id},
                             result_json=None, error_json=None, created_at=utc_now_naive(), attempt=1,
                             last_event_sequence=4)
    repository = SimpleNamespace(get_run=AsyncMock(return_value=record),
                                 get_latest_run_for_session=AsyncMock(return_value=record),
                                 create_input_run=AsyncMock(return_value=(record, True)),
                                 cancel_run=AsyncMock(return_value=record))
    arguments = {"run_id": run_id}
    if tool_name == "ai_submit_input":
        arguments = {"session_id": "session-1", "interaction_id": "interaction-1", "interaction_version": 1,
                     "text": "继续查询", "idempotency_key": "input-context-1"}
    service = ReadToolService(None, repository, enabled=True)
    if allowed:
        result = await service.call_tool("Bearer " + TOKEN, tool_name, arguments)
        assert result["run_id"] == run_id
    else:
        with pytest.raises(PlatformError) as caught:
            await service.call_tool("Bearer " + TOKEN, tool_name, arguments)
        assert caught.value.code == "MCP_SCOPE_REQUIRED"
        repository.create_input_run.assert_not_awaited()
        repository.cancel_run.assert_not_awaited()


@pytest.mark.asyncio
async def test_ai_knowledge_task_reuses_platform_task_repository(monkeypatch):
    principal = Principal(
        OWNER, "a" * 32,
        frozenset({"ai.submit", "ai.knowledge.read"}),
        utc_now_naive() + timedelta(days=1),
    )
    monkeypatch.setattr("zhanggui.mcp.tools.authenticate", AsyncMock(return_value=principal))
    repository = SimpleNamespace(
        create_run=AsyncMock(return_value=(SimpleNamespace(
            id="run-1", session_id="session-1", mode="knowledge", status="queued",
        ), True)),
    )
    service = ReadToolService(None, repository, enabled=True)
    result = await service.call_tool("Bearer " + TOKEN, "ai_submit_task", {
        "session_id": "session-1", "query": "这款商品支持哪些接口？", "mode": "knowledge",
        "idempotency_key": "knowledge-1",
    })
    assert result == {"run_id": "run-1", "session_id": "session-1", "mode": "knowledge", "status": "queued"}
    request = repository.create_run.await_args.kwargs
    assert request["owner_id"] == OWNER
    assert request["capability_id"] == "knowledge.query"
    assert request["input_value"]["mcp_request"] == {"non_monetary_analytics": False}


@pytest.mark.asyncio
async def test_ai_analytics_rejects_monetary_queries_before_task_creation(monkeypatch):
    principal = Principal(
        OWNER, "a" * 32,
        frozenset({"ai.submit", "ai.analytics.read"}),
        utc_now_naive() + timedelta(days=1),
    )
    monkeypatch.setattr("zhanggui.mcp.tools.authenticate", AsyncMock(return_value=principal))
    repository = SimpleNamespace(create_run=AsyncMock())
    service = ReadToolService(None, repository, enabled=True)
    with pytest.raises(PlatformError) as caught:
        await service.call_tool("Bearer " + TOKEN, "ai_submit_task", {
            "session_id": "session-1", "query": "查询销售额", "mode": "analytics",
            "idempotency_key": "analytics-1",
        })
    assert caught.value.code == "MCP_ANALYTICS_SCOPE_DENIED"
    repository.create_run.assert_not_awaited()


@pytest.mark.asyncio
async def test_ai_result_returns_only_owner_run(monkeypatch):
    principal = Principal(
        OWNER, "a" * 32,
        frozenset({"ai.result.read", "ai.knowledge.read"}),
        utc_now_naive() + timedelta(days=1),
    )
    monkeypatch.setattr("zhanggui.mcp.tools.authenticate", AsyncMock(return_value=principal))
    record = SimpleNamespace(
        id="run-2", session_id="session-2", mode="knowledge", status="completed",
        capability_id="knowledge.query",
        result_json={"blocks": [{"type": "text", "text": "已找到资料"}]},
        error_json=None, created_at=utc_now_naive(), attempt=1, last_event_sequence=4,
    )
    repository = SimpleNamespace(get_run=AsyncMock(return_value=record))
    run_id = "d3d98173-2a07-4738-b9f5-666d0fabdc36"
    result = await ReadToolService(None, repository, enabled=True).call_tool(
        "Bearer " + TOKEN, "ai_get_task", {"run_id": run_id},
    )
    assert result["result"] == record.result_json
    repository.get_run.assert_awaited_once_with(OWNER, run_id)


@pytest.mark.asyncio
async def test_ai_cancel_checks_capability_scope_before_cancelling(monkeypatch):
    principal = Principal(OWNER, "a" * 32, frozenset({"ai.submit"}), utc_now_naive() + timedelta(days=1))
    monkeypatch.setattr("zhanggui.mcp.tools.authenticate", AsyncMock(return_value=principal))
    run_id = "d3d98173-2a07-4738-b9f5-666d0fabdc36"
    repository = SimpleNamespace(
        get_run=AsyncMock(return_value=SimpleNamespace(capability_id="analytics.query")),
        cancel_run=AsyncMock(),
    )
    with pytest.raises(PlatformError) as caught:
        await ReadToolService(None, repository, enabled=True).call_tool(
            "Bearer " + TOKEN, "ai_cancel_task", {"run_id": run_id},
        )
    assert caught.value.code == "MCP_SCOPE_REQUIRED"
    repository.get_run.assert_awaited_once_with(OWNER, run_id)
    repository.cancel_run.assert_not_awaited()


@pytest.mark.asyncio
async def test_ai_submit_input_requires_scope_for_waiting_task(monkeypatch):
    principal = Principal(OWNER, "a" * 32, frozenset({"ai.submit"}), utc_now_naive() + timedelta(days=1))
    monkeypatch.setattr("zhanggui.mcp.tools.authenticate", AsyncMock(return_value=principal))
    repository = SimpleNamespace(
        get_latest_run_for_session=AsyncMock(return_value=SimpleNamespace(
            capability_id="analytics.query", status="waiting_input", input_json={"query": "订单数"},
        )),
        create_input_run=AsyncMock(),
    )
    with pytest.raises(PlatformError) as caught:
        await ReadToolService(None, repository, enabled=True).call_tool("Bearer " + TOKEN, "ai_submit_input", {
            "session_id": "session-1", "interaction_id": "interaction-1", "interaction_version": 1,
            "text": "继续", "idempotency_key": "input-1",
        })
    assert caught.value.code == "MCP_SCOPE_REQUIRED"
    repository.create_input_run.assert_not_awaited()


@pytest.mark.asyncio
async def test_ai_submit_input_rejects_money_in_original_or_followup_query(monkeypatch):
    principal = Principal(
        OWNER, "a" * 32, frozenset({"ai.submit", "ai.analytics.read"}), utc_now_naive() + timedelta(days=1),
    )
    monkeypatch.setattr("zhanggui.mcp.tools.authenticate", AsyncMock(return_value=principal))
    repository = SimpleNamespace(
        get_latest_run_for_session=AsyncMock(return_value=SimpleNamespace(
            capability_id="analytics.query", status="waiting_input", input_json={"query": "统计销售额"},
        )),
        create_input_run=AsyncMock(),
    )
    with pytest.raises(PlatformError) as caught:
        await ReadToolService(None, repository, enabled=True).call_tool("Bearer " + TOKEN, "ai_submit_input", {
            "session_id": "session-1", "interaction_id": "interaction-1", "interaction_version": 1,
            "text": "继续", "idempotency_key": "input-2",
        })
    assert caught.value.code == "MCP_FINANCIAL_SCOPE_DENIED"
    repository.create_input_run.assert_not_awaited()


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
