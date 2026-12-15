from types import SimpleNamespace
from unittest.mock import AsyncMock

from fastapi import FastAPI
from fastapi.responses import JSONResponse
import httpx
import pytest
from sqlalchemy.exc import OperationalError

from zhanggui.api.dependencies import get_owner_id
from zhanggui.api.routes.admin import router
from zhanggui.core.config import Settings
from zhanggui.core.errors import PlatformError


@pytest.mark.asyncio
@pytest.mark.parametrize("enabled,permissions,revoked,status", [
    (False, [], False, 404), (True, [], False, 403),
    (True, ["admin.access", "catalog.manage"], False, 403),
    (True, ["admin.access", "audit.read"], True, 403),
    (True, ["admin.access", "audit.read"], False, 200),
])
async def test_readiness_requires_audit_permission_and_transaction_recheck(monkeypatch, enabled, permissions, revoked, status):
    app = FastAPI()
    app.include_router(router, prefix="/api/v1")
    app.dependency_overrides[get_owner_id] = lambda: "isolated-owner"
    app.state.settings = Settings(ADMIN_GOVERNANCE_ENABLED=enabled)
    access = {"roles": [], "permissions": permissions}
    role_access = AsyncMock(side_effect=[access, {"roles": [], "permissions": []} if revoked else access])
    monkeypatch.setattr("zhanggui.admin.authorization.role_access", role_access)
    counts = {"skus": 4, "applicable_specifications": 13, "known_specifications": 10,
              "without_current_manual": 0, "without_image": 3, "published_documents": 37, "failed_revisions": 27,
              "unpublished_latest_revisions": 45, "expired_processing_leases": 1}
    execute = AsyncMock(return_value=SimpleNamespace(mappings=lambda: SimpleNamespace(one=lambda: counts)))

    class Session:
        async def __aenter__(self):
            return self

        async def __aexit__(self, *arguments):
            return False

        def begin(self):
            return self

    session = Session()
    session.execute = execute
    app.state.session_factory = lambda: session

    @app.exception_handler(PlatformError)
    async def failure(request, error):
        return JSONResponse(status_code=error.status_code, content={"error": {"code": error.code}})

    async with httpx.AsyncClient(transport=httpx.ASGITransport(app=app), base_url="http://isolated") as client:
        response = await client.get("/api/v1/admin/service-readiness")
    assert response.status_code == status
    if status == 200:
        result = response.json()
        assert result["data"] == counts
        assert result["policy"]["routing_version"] == "readonly-service.v3"
        assert "isolated-owner" not in response.text
        assert "database" not in response.text
        assert role_access.await_count == 2
    else:
        execute.assert_not_awaited()


@pytest.mark.asyncio
async def test_readiness_database_failure_never_returns_zero_counts():
    from zhanggui.admin.readiness import read_service_readiness

    session = SimpleNamespace(execute=AsyncMock(side_effect=OperationalError("SELECT", {}, Exception("unavailable"))))
    with pytest.raises(OperationalError):
        await read_service_readiness(session, Settings())


def test_default_execution_budget_is_finite_but_explicit_opt_out_is_preserved(monkeypatch):
    monkeypatch.delenv("AI_MAX_TOTAL_TOKENS", raising=False)
    monkeypatch.delenv("AI_RUN_TIMEOUT_SECONDS", raising=False)
    settings = Settings(_env_file=None)
    assert settings.ai_run_timeout_seconds == 180 and settings.ai_max_total_tokens == 32000
    assert Settings(AI_MAX_TOTAL_TOKENS=0, AI_RUN_TIMEOUT_SECONDS=0).ai_max_total_tokens == 0
