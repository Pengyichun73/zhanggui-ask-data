from fastapi import APIRouter, Depends, Query, Request
from sqlalchemy.exc import SQLAlchemyError

from zhanggui.admin.audit import audit_page
from zhanggui.admin.authorization import request_access, require_transaction_permission
from zhanggui.admin.schemas import AdminAccess, AuditPage
from zhanggui.admin.readiness import ServiceReadiness, read_service_readiness
from zhanggui.api.dependencies import get_owner_id, require_admin_permission
from zhanggui.core.errors import PlatformError

router = APIRouter(prefix="/admin", tags=["admin-governance"])


@router.get("/access", response_model=AdminAccess)
async def access(request: Request, owner: str = Depends(get_owner_id)):
    cache = getattr(request.app.state, "cache", None)
    if cache is not None:
        return await cache.get_or_set(f"access:{owner}:admin", 45, lambda: request_access(request, owner))
    return await request_access(request, owner)


@router.get("/service-readiness", response_model=ServiceReadiness)
async def service_readiness(request: Request, owner: str = Depends(require_admin_permission("audit.read"))):
    try:
        async with request.app.state.session_factory() as session, session.begin():
            await require_transaction_permission(session, request.app.state.settings, owner, "audit.read")
            return await read_service_readiness(session, request.app.state.settings)
    except SQLAlchemyError:
        raise PlatformError("ADMIN_READINESS_UNAVAILABLE", "服务能力与资料统计暂不可读，请检查连接和迁移。", 503) from None


@router.get("/audit-logs", response_model=AuditPage)
async def audit_logs(request: Request, cursor: str | None = Query(None, max_length=256),
                     limit: int = Query(50, ge=1, le=100), owner: str = Depends(require_admin_permission("audit.read"))):
    try:
        async with request.app.state.session_factory() as session, session.begin():
            await require_transaction_permission(session, request.app.state.settings, owner, "audit.read")
            return await audit_page(session, owner, cursor, limit)
    except SQLAlchemyError:
        raise PlatformError("ADMIN_GOVERNANCE_UNAVAILABLE", "审计记录暂不可读，请维护者检查连接与迁移。", 503) from None
