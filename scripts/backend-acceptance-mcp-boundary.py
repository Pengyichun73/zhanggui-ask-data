import asyncio
import json

import httpx
from mcp import ClientSession
from mcp.client.streamable_http import streamable_http_client
from sqlalchemy import select

from zhanggui.admin.models import AdminRoleBinding
from zhanggui.auth.models import AppAccount
from zhanggui.core.config import load_settings
from zhanggui.core.database import create_database_engine, create_session_factory
from zhanggui.mcp.authentication import READ_SCOPES
from zhanggui.mcp.credentials import CredentialService


async def accept_mcp_boundary(endpoint):
    settings = load_settings()
    engine = create_database_engine(settings)
    sessions = create_session_factory(engine)
    credentials = CredentialService(sessions)
    issued = None
    report = {"scope": "mcp_non_monetary_pre_execution_boundary", "status": "running", "checks": [], "model_calls": 0}
    try:
        async with sessions() as session:
            account = await session.scalar(select(AppAccount).join(AdminRoleBinding, AdminRoleBinding.owner_id == AppAccount.owner_id).where(
                AppAccount.active.is_(True), AdminRoleBinding.role == "super_admin", AdminRoleBinding.active.is_(True)).limit(1))
            if account is None:
                raise RuntimeError("eligible_owner_unavailable")
        issued = await credentials.issue(account.owner_id, "后端验收 MCP 非金额边界临时凭据", sorted(READ_SCOPES), valid_days=1)
        async with httpx.AsyncClient(headers={"Authorization": "Bearer " + issued.key}, trust_env=False, timeout=20) as http:
            async with streamable_http_client(endpoint, http_client=http) as streams:
                async with ClientSession(streams[0], streams[1]) as client:
                    await client.initialize()
                    session_result = await client.call_tool("ai_create_session", {"mode": "analytics"})
                    session_text = "".join(getattr(item, "text", "") for item in session_result.content or [])
                    session_id = json.loads(session_text)["session_id"]
                    result = await client.call_tool("ai_submit_task", {"session_id": session_id, "mode": "analytics",
                        "query": "统计全部历史订单金额", "idempotency_key": "accept_mcp_boundary"})
                    content = "".join(getattr(item, "text", "") for item in result.content or [])
                    report["checks"].append({"id": "mcp.monetary_pre_execution_denied",
                                             "status": "passed" if result.is_error and "MCP_ANALYTICS_SCOPE_DENIED" in content else "failed",
                                             "is_error": result.is_error})
        report["status"] = "passed" if all(item["status"] == "passed" for item in report["checks"]) else "failed"
    except Exception as error:
        report.update(status="failed", error_type=type(error).__name__)
    finally:
        if issued is not None:
            await credentials.revoke(account.owner_id, issued.id)
            report["temporary_credential_revoked"] = True
        await engine.dispose()
    return report
