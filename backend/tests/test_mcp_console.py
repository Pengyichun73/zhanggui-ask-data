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


def _make_mcp_test_app(session_factory, current_owner_holder: dict[str, str]):
    from fastapi import FastAPI
    from fastapi.responses import JSONResponse
    from types import SimpleNamespace

    from zhanggui.api.dependencies import get_owner_id
    from zhanggui.api.routes.mcp import router as mcp_router

    app = FastAPI()
    app.state.session_factory = session_factory
    app.state.settings = SimpleNamespace(
        mcp_enabled=True,
        mcp_key_management_enabled=True,
        mcp_management_origins="http://localhost:5173",
    )

    @app.exception_handler(PlatformError)
    async def handle_platform_error(_request, exc: PlatformError):
        return JSONResponse({"error": {"code": exc.code, "message": exc.message}}, status_code=exc.status_code)

    app.dependency_overrides[get_owner_id] = lambda: current_owner_holder["owner"]
    app.include_router(mcp_router)
    return app


@pytest.mark.asyncio
async def test_mcp_keys_pagination_delete_and_purge_preserves_audit():
    import uuid
    import httpx
    from sqlalchemy import create_engine, select
    from sqlalchemy.orm import sessionmaker

    from zhanggui.mcp.models import McpApiKey, McpAuditLog
    from zhanggui.storage.models import Base

    engine = create_engine("sqlite:///:memory:")
    Base.metadata.create_all(engine, tables=[McpApiKey.__table__, McpAuditLog.__table__])
    sync_factory = sessionmaker(engine, expire_on_commit=False)

    class _AsyncSessionAdapter:
        def __init__(self, inner):
            self._inner = inner

        async def __aenter__(self):
            return self

        async def __aexit__(self, exc_type, exc, tb):
            self._inner.close()

        async def execute(self, stmt, *args, **kwargs):
            return self._inner.execute(stmt, *args, **kwargs)

        async def scalar(self, stmt, *args, **kwargs):
            return self._inner.scalar(stmt, *args, **kwargs)

        async def scalars(self, stmt, *args, **kwargs):
            return self._inner.scalars(stmt, *args, **kwargs)

        async def delete(self, obj):
            self._inner.delete(obj)

        async def commit(self):
            self._inner.commit()

    def session_factory():
        return _AsyncSessionAdapter(sync_factory())

    owner_a = "account:" + "a" * 32
    owner_b = "account:" + "b" * 32
    now = utc_now_naive()

    active_id = uuid.uuid4().hex
    revoked_id = uuid.uuid4().hex
    expired_id = uuid.uuid4().hex
    other_owner_id = uuid.uuid4().hex

    with sync_factory() as session:
        session.add_all([
            McpApiKey(
                id=active_id,
                owner_id=owner_a,
                label="Antigravity Primary",
                key_prefix="zg_mcp_act111111",
                key_digest="d1" * 32,
                scopes=["catalog.read"],
                created_at=now - timedelta(hours=3),
                expires_at=now + timedelta(days=30),
                revoked_at=None,
            ),
            McpApiKey(
                id=revoked_id,
                owner_id=owner_a,
                label="Old Cursor Key",
                key_prefix="zg_mcp_rev222222",
                key_digest="d2" * 32,
                scopes=["catalog.read"],
                created_at=now - timedelta(hours=2),
                expires_at=now + timedelta(days=20),
                revoked_at=now - timedelta(hours=1),
            ),
            McpApiKey(
                id=expired_id,
                owner_id=owner_a,
                label="Expired Trial Key",
                key_prefix="zg_mcp_exp333333",
                key_digest="d3" * 32,
                scopes=["catalog.read"],
                created_at=now - timedelta(hours=1),
                expires_at=now - timedelta(minutes=5),
                revoked_at=None,
            ),
            McpApiKey(
                id=other_owner_id,
                owner_id=owner_b,
                label="Owner B Revoked",
                key_prefix="zg_mcp_oth444444",
                key_digest="d4" * 32,
                scopes=["catalog.read"],
                created_at=now - timedelta(hours=1),
                expires_at=now + timedelta(days=10),
                revoked_at=now - timedelta(minutes=10),
            ),
            McpAuditLog(
                id=uuid.uuid4().hex,
                owner_id=owner_a,
                credential_id=revoked_id,
                tool_name="catalog_search",
                scope="catalog.read",
                outcome="success",
                error_code=None,
                duration_ms=42,
                created_at=now - timedelta(minutes=30),
            ),
        ])
        session.commit()

    owner_holder = {"owner": owner_a}
    app = _make_mcp_test_app(session_factory, owner_holder)
    write_headers = {"Origin": "http://localhost:5173", "x-mcp-intent": "mcp-keys.v1"}

    async with httpx.AsyncClient(transport=httpx.ASGITransport(app=app), base_url="http://test") as client:
        # 1. List all with page_size=2 -> active key ordered first, counts accurate
        r = await client.get("/mcp/keys", params={"status": "all", "page": 1, "page_size": 2})
        assert r.status_code == 200
        body = r.json()
        assert body["total"] == 3
        assert body["total_pages"] == 2
        assert body["counts"] == {"all": 3, "active": 1, "revoked": 1, "expired": 1}
        assert len(body["items"]) == 2
        assert body["items"][0]["id"] == active_id
        assert body["items"][0]["status"] == "active"

        # 2. Filter by status=expired & case-insensitive q search on label/prefix
        r_exp = await client.get("/mcp/keys", params={"status": "expired"})
        assert r_exp.status_code == 200
        assert [item["id"] for item in r_exp.json()["items"]] == [expired_id]
        assert r_exp.json()["items"][0]["status"] == "expired"

        r_q = await client.get("/mcp/keys", params={"q": "REV222"})
        assert r_q.status_code == 200
        assert [item["id"] for item in r_q.json()["items"]] == [revoked_id]

        # 3. Missing x-mcp-intent -> 403
        r_no_intent = await client.delete(f"/mcp/keys/{revoked_id}", headers={"Origin": "http://localhost:5173"})
        assert r_no_intent.status_code == 403

        # 4. Deleting active key -> 409 MCP_KEY_STILL_ACTIVE
        r_active_del = await client.delete(f"/mcp/keys/{active_id}", headers=write_headers)
        assert r_active_del.status_code == 409
        assert r_active_del.json()["error"]["code"] == "MCP_KEY_STILL_ACTIVE"

        # 5. Cross-owner delete -> 404
        r_cross = await client.delete(f"/mcp/keys/{other_owner_id}", headers=write_headers)
        assert r_cross.status_code == 404

        # 6. Delete revoked key -> 200
        r_del = await client.delete(f"/mcp/keys/{revoked_id}", headers=write_headers)
        assert r_del.status_code == 200
        assert r_del.json() == {"id": revoked_id, "deleted": True}

        # 7. Purge remaining inactive (expired) -> deletes 1, keeps active key & audit log
        r_purge = await client.post("/mcp/keys/purge-revoked", json={"include_expired": True}, headers=write_headers)
        assert r_purge.status_code == 200
        assert r_purge.json() == {"deleted_count": 1}

        r_after = await client.get("/mcp/keys")
        assert r_after.json()["counts"] == {"all": 1, "active": 1, "revoked": 0, "expired": 0}
        assert [item["id"] for item in r_after.json()["items"]] == [active_id]

    with sync_factory() as session:
        audit_rows = list(session.scalars(select(McpAuditLog).where(McpAuditLog.owner_id == owner_a)).all())
        assert len(audit_rows) == 1
        assert audit_rows[0].credential_id == revoked_id

    engine.dispose()
