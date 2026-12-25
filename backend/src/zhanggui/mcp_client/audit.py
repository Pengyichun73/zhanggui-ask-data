import uuid

from zhanggui.mcp_client.models import ExternalMcpAuditLog
from zhanggui.storage.models import utc_now_naive


async def record_audit(sessions, *, run_id, user_id, server, tool_name, namespaced_tool, outcome, duration_ms, error_code, args_digest):
    if sessions is None:
        return
    async with sessions() as session, session.begin():
        session.add(ExternalMcpAuditLog(id=uuid.uuid4().hex, run_id=run_id, user_id=user_id, server_id=server.id,
            server_slug=server.slug, tool_name=tool_name, namespaced_tool=namespaced_tool, outcome=outcome,
            duration_ms=max(0, int(duration_ms)), error_code=error_code, args_digest=args_digest, created_at=utc_now_naive()))
