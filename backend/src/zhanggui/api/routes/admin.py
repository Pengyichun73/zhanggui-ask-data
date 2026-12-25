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


@router.get("/feedback/summary")
async def feedback_summary(
    request: Request,
    days: int = Query(7, ge=1, le=90),
    capability_id: str | None = Query(None, max_length=96),
    owner: str = Depends(require_admin_permission("audit.read")),
):
    from datetime import timedelta
    from sqlalchemy import select
    from zhanggui.storage.models import PlatformRunFeedback, PlatformWorkspaceTelemetry, utc_now_naive

    now = utc_now_naive()
    current_start = now - timedelta(days=days)
    prev_start = current_start - timedelta(days=days)

    try:
        async with request.app.state.session_factory() as session, session.begin():
            await require_transaction_permission(session, request.app.state.settings, owner, "audit.read")

            fb_stmt = select(PlatformRunFeedback).where(PlatformRunFeedback.created_at >= prev_start)
            if capability_id:
                fb_stmt = fb_stmt.where(PlatformRunFeedback.capability_id == capability_id)
            rows = list((await session.scalars(fb_stmt.order_by(PlatformRunFeedback.created_at.desc()))).all())

            current_rows = [r for r in rows if r.created_at >= current_start]
            prev_rows = [r for r in rows if r.created_at < current_start]

            up_count = sum(1 for r in current_rows if r.rating == "up")
            down_count = sum(1 for r in current_rows if r.rating == "down")
            total = up_count + down_count
            down_rate = round(down_count / total, 4) if total else 0.0

            prev_total = len(prev_rows)
            prev_down = sum(1 for r in prev_rows if r.rating == "down")
            prev_down_rate = round(prev_down / prev_total, 4) if prev_total else 0.0
            down_rate_delta = round(down_rate - prev_down_rate, 4)

            by_capability: dict[str, dict[str, int]] = {}
            by_reason: dict[str, int] = {}
            for r in current_rows:
                bucket = by_capability.setdefault(r.capability_id, {"up": 0, "down": 0})
                if r.rating in ("up", "down"):
                    bucket[r.rating] += 1
                if r.rating == "down":
                    key = r.reason_code or "unspecified"
                    by_reason[key] = by_reason.get(key, 0) + 1

            tel_rows = list(
                (
                    await session.scalars(
                        select(PlatformWorkspaceTelemetry).where(PlatformWorkspaceTelemetry.created_at >= current_start)
                    )
                ).all()
            )
            tel_counts: dict[str, int] = {}
            for t in tel_rows:
                tel_counts[t.event_type] = tel_counts.get(t.event_type, 0) + 1

            recent_negative_runs = [
                {
                    "run_id": r.run_id,
                    "session_id": r.session_id,
                    "capability_id": r.capability_id,
                    "reason_code": r.reason_code,
                    "comment": r.comment,
                    "created_at": r.created_at.isoformat(),
                }
                for r in current_rows
                if r.rating == "down"
            ][:20]

            return {
                "days": days,
                "total": total,
                "up_count": up_count,
                "down_count": down_count,
                "down_rate": down_rate,
                "down_rate_delta": down_rate_delta,
                "by_capability": by_capability,
                "by_reason": by_reason,
                "implicit_metrics": tel_counts,
                "recent_negative_runs": recent_negative_runs,
            }
    except SQLAlchemyError:
        raise PlatformError("ADMIN_FEEDBACK_UNAVAILABLE", "反馈质量汇总暂不可读，请检查连接和迁移。", 503) from None


@router.get("/observability/summary")
async def observability_summary(
    request: Request,
    days: int = Query(7, ge=1, le=90),
    owner: str = Depends(require_admin_permission("audit.read")),
):
    from datetime import timedelta
    from sqlalchemy import text
    from zhanggui.storage.models import utc_now_naive

    cache = getattr(request.app.state, "cache", None)
    cache_key = f"admin:observability:{days}"

    async def compute():
        now = utc_now_naive()
        since = now - timedelta(days=days)
        try:
            async with request.app.state.session_factory() as session, session.begin():
                await require_transaction_permission(session, request.app.state.settings, owner, "audit.read")

                total_skus = int((await session.execute(text("SELECT COUNT(*) FROM catalog_skus"))).scalar() or 0)
                known_specs = int((await session.execute(text("SELECT COUNT(*) FROM catalog_spec_values WHERE quality = 'known'"))).scalar() or 0)
                zero_spec_skus = int((await session.execute(text(
                    "SELECT COUNT(*) FROM catalog_skus s WHERE NOT EXISTS ("
                    "SELECT 1 FROM catalog_spec_values v WHERE v.sku_id = s.id AND v.quality = 'known')"
                ))).scalar() or 0)
                described_skus = int((await session.execute(text(
                    "SELECT COUNT(*) FROM catalog_products "
                    "WHERE description IS NOT NULL AND CHAR_LENGTH(TRIM(description)) >= 50 "
                    "AND description NOT LIKE '%本地知识库目录登记%'"
                ))).scalar() or 0)

                total_docs = int((await session.execute(text("SELECT COUNT(*) FROM knowledge_documents"))).scalar() or 0)
                published_docs = int((await session.execute(text(
                    "SELECT COUNT(*) FROM knowledge_documents WHERE published_revision_id IS NOT NULL"
                ))).scalar() or 0)

                total_keys = int((await session.execute(text("SELECT COUNT(*) FROM mcp_api_credentials"))).scalar() or 0)
                active_keys = int((await session.execute(text(
                    "SELECT COUNT(*) FROM mcp_api_credentials WHERE revoked_at IS NULL AND expires_at > :now"
                ), {"now": now})).scalar() or 0)

                runs_count = int((await session.execute(text(
                    "SELECT COUNT(*) FROM platform_runs WHERE created_at >= :since"
                ), {"since": since})).scalar() or 0)
                fb_total = int((await session.execute(text(
                    "SELECT COUNT(*) FROM platform_run_feedback WHERE created_at >= :since"
                ), {"since": since})).scalar() or 0)
                fb_down = int((await session.execute(text(
                    "SELECT COUNT(*) FROM platform_run_feedback WHERE created_at >= :since AND rating = 'down'"
                ), {"since": since})).scalar() or 0)
                fb_down_rate = round(fb_down / fb_total, 4) if fb_total else 0.0

                proposals_total = int((await session.execute(text(
                    "SELECT COUNT(*) FROM admin_ai_proposals WHERE created_at >= :since"
                ), {"since": since})).scalar() or 0)
                proposals_applied = int((await session.execute(text(
                    "SELECT COUNT(*) FROM admin_ai_proposals WHERE created_at >= :since AND status = 'applied'"
                ), {"since": since})).scalar() or 0)

                return {
                    "days": days,
                    "generated_at": now.isoformat(),
                    "catalog": {
                        "total_skus": total_skus,
                        "known_specs": known_specs,
                        "zero_spec_skus": zero_spec_skus,
                        "described_skus": described_skus,
                    },
                    "knowledge": {
                        "total_documents": total_docs,
                        "published_documents": published_docs,
                    },
                    "mcp": {
                        "total_keys": total_keys,
                        "active_keys": active_keys,
                    },
                    "workspace": {
                        "runs_count": runs_count,
                        "feedback_total": fb_total,
                        "feedback_down_count": fb_down,
                        "feedback_down_rate": fb_down_rate,
                        "proposals_total": proposals_total,
                        "proposals_applied": proposals_applied,
                    },
                }
        except SQLAlchemyError:
            raise PlatformError("ADMIN_OBSERVABILITY_UNAVAILABLE", "可观测性统计暂不可读，请检查连接和迁移。", 503) from None

    if cache is not None:
        return await cache.get_or_set(cache_key, 60, compute)
    return await compute()
