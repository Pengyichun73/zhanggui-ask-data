from collections.abc import AsyncIterator
from contextlib import asynccontextmanager
import asyncio
import logging
from typing import Any

from fastapi import FastAPI, Request
from fastapi.exceptions import RequestValidationError
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse

from zhanggui.api.routes.platform import router as platform_router
from zhanggui.api.routes.workspace_intelligence import router as workspace_intelligence_router
from zhanggui.api.routes.auth import router as auth_router
from zhanggui.auth.middleware import ApplicationAuthMiddleware, validate_auth_configuration
from zhanggui.api.routes.mcp import router as mcp_router
from zhanggui.api.routes.analytics import router as analytics_router
from zhanggui.api.routes.knowledge import router as knowledge_router
from zhanggui.api.routes.catalog import router as catalog_router
from zhanggui.api.routes.catalog_management import router as catalog_management_router
from zhanggui.api.routes.admin import router as admin_router
from zhanggui.api.routes.admin_reading import router as admin_reading_router
from zhanggui.api.routes.admin_proposals import router as admin_proposals_router
from zhanggui.api.routes.knowledge_uploads import router as knowledge_upload_router
from zhanggui.api.routes.knowledge_recovery import router as knowledge_recovery_router
from zhanggui.api.middleware import RequestLoggingMiddleware
from zhanggui.analytics.repository import MetaCatalog
from zhanggui.capabilities.registry import CapabilityRegistry
from zhanggui.capabilities.bootstrap import register_capabilities
from zhanggui.core.cache import create_cache_service
from zhanggui.core.config import Settings, load_settings
from zhanggui.core.database import (
    create_analytics_engines,
    create_customer_engine,
    create_database_engine,
    create_session_factory,
)
from zhanggui.core.errors import PlatformError
from zhanggui.core.logging import configure_logging
from zhanggui.storage.repository import PlatformRepository


logger = logging.getLogger(__name__)


def create_app(
    settings: Settings | None = None,
    *,
    capabilities: CapabilityRegistry | None = None,
    checkpointer_factory: Any | None = None,
) -> FastAPI:
    resolved_settings = settings or load_settings()
    validate_auth_configuration(resolved_settings)
    configure_logging(resolved_settings, "api")
    registry = capabilities or CapabilityRegistry()
    engine = create_database_engine(resolved_settings)
    session_factory = create_session_factory(engine)
    if session_factory is not None:
        session_factory.configure(info={"app_auth_enabled": resolved_settings.app_auth_enabled})
    analytics_engines = create_analytics_engines(resolved_settings)
    analytics_session_factories = {
        name: create_session_factory(analytics_engine)
        for name, analytics_engine in analytics_engines.items()
    }
    customer_engine = create_customer_engine(resolved_settings)
    customer_session_factory = create_session_factory(customer_engine)
    repository = (
        PlatformRepository(
            session_factory,
            resolved_settings.worker_lease_seconds,
            resolved_settings.worker_concurrency,
        )
        if session_factory is not None
        else None
    )
    register_capabilities(
        registry, resolved_settings, analytics_session_factories, customer_session_factory, session_factory
    )

    cache = create_cache_service(resolved_settings)

    @asynccontextmanager
    async def lifespan(_: FastAPI) -> AsyncIterator[None]:
        logger.info("api.started", extra={"cache_backend": cache.active_backend})
        yield
        await cache.close()
        if engine is not None:
            await engine.dispose()
        for analytics_engine in analytics_engines.values():
            await analytics_engine.dispose()
        if customer_engine is not None:
            await customer_engine.dispose()
        logger.info("api.stopped")

    app = FastAPI(title="掌柜智元 API", version="1.0.0", lifespan=lifespan)
    app.add_middleware(ApplicationAuthMiddleware)
    app.add_middleware(RequestLoggingMiddleware)
    if resolved_settings.cors_origins:
        app.add_middleware(
            CORSMiddleware,
            allow_origins=resolved_settings.cors_origins,
            allow_credentials=False,
            allow_methods=["*"],
            allow_headers=["*"],
            expose_headers=["X-Request-ID"],
        )
    app.state.settings = resolved_settings
    app.state.cache = cache
    app.state.capabilities = registry
    app.state.checkpointer_factory = checkpointer_factory
    app.state.engine = engine
    app.state.session_factory = session_factory
    app.state.analytics_engines = analytics_engines
    app.state.analytics_session_factories = analytics_session_factories
    app.state.meta_catalog = MetaCatalog(analytics_session_factories.get("meta"))
    app.state.customer_engine = customer_engine
    app.state.customer_session_factory = customer_session_factory
    app.state.repository = repository
    app.state.original_gate = asyncio.Semaphore(resolved_settings.knowledge_original_concurrency)
    app.state.catalog_media_gate = asyncio.Semaphore(2)
    app.state.knowledge_upload_gate = asyncio.Semaphore(1)
    app.state.catalog_image_read_gate = asyncio.Semaphore(8)
    app.state.admin_proposal_gate = asyncio.Semaphore(2)
    app.state.catalog_requirement_gate = asyncio.Semaphore(4)

    @app.exception_handler(RequestValidationError)
    async def validation_error_handler(_: Request, error: RequestValidationError) -> JSONResponse:
        # 只传字段位置和错误类别。原始输入、上下文和异常文本可能含个人信息。
        fields = []
        for item in error.errors():
            code = item["type"]
            message = "请填写此项。" if code == "missing" else "请核对格式、范围或选项。"
            fields.append({"path": list(item["loc"]), "code": code, "message": message})
        return JSONResponse(status_code=422, headers={"Cache-Control": "private, no-store"},
                            content={"error": {"code": "INVALID_INPUT", "message": "请核对请求字段。",
                                               "details": {"fields": fields}}})

    @app.exception_handler(PlatformError)
    async def platform_error_handler(_: Request, error: PlatformError) -> JSONResponse:
        logger.log(
            logging.WARNING if error.status_code >= 500 else logging.INFO,
            "http.platform_error",
            extra={"error_code": error.code, "status_code": error.status_code},
        )
        payload: dict[str, Any] = {"code": error.code, "message": error.message}
        details = error.public_details()
        if details:
            payload["details"] = details
        return JSONResponse(status_code=error.status_code, content={"error": payload},
                            headers={"Cache-Control": "private, no-store"})

    async def _build_health_payload(*, include_worker: bool = False) -> dict[str, object]:
        payload: dict[str, object] = {
            "status": "ready",
            "environment": resolved_settings.environment,
            "source_sha": resolved_settings.source_sha,
            "api_sha": resolved_settings.source_sha,
            "image_tag": resolved_settings.image_tag,
            "cache_backend": cache.active_backend,
            "platform_database_configured": session_factory is not None,
            "analytics_databases": sorted(analytics_engines),
            "worker_concurrency": resolved_settings.worker_concurrency,
            "available_capabilities": sum(
                entry["available"] is True for entry in registry.public_status()
            ),
        }
        if not include_worker:
            return payload

        import json
        import time
        from pathlib import Path
        from sqlalchemy import text

        now = time.time()
        worker_info: dict[str, object] | None = None
        heartbeat_source = "none"

        # 1. Primary: Redis shared heartbeat (only if Redis is genuinely active)
        if hasattr(cache, "get") and getattr(cache, "active_backend", None) == "redis":
            try:
                hit, raw = await cache.get("zhanggui:worker:heartbeat:latest")
                if hit and raw and getattr(cache, "active_backend", None) == "redis":
                    worker_info = raw if isinstance(raw, dict) else json.loads(raw)
                    heartbeat_source = "redis"
            except Exception:
                logger.debug("healthz.worker_redis_read_failed", exc_info=True)

        # 2. Fallback: MySQL lightweight worker_heartbeats table
        if worker_info is None and session_factory is not None:
            try:
                async with session_factory() as db_session:
                    row = (await db_session.execute(
                        text(
                            "SELECT worker_id, status, source_sha, image_tag, active_runs, "
                            "UNIX_TIMESTAMP(updated_at) AS updated_at_epoch "
                            "FROM worker_heartbeats ORDER BY updated_at DESC LIMIT 1"
                        )
                    )).mappings().first()
                    if row:
                        worker_info = dict(row)
                        heartbeat_source = "mysql"
            except Exception:
                logger.debug("healthz.worker_mysql_read_failed", exc_info=True)

        # 3. Last-resort local file (only useful when API and Worker share /tmp)
        if worker_info is None:
            target = Path(resolved_settings.worker_health_file)
            if target.exists():
                try:
                    worker_info = json.loads(target.read_text(encoding="utf-8"))
                    heartbeat_source = "file"
                except Exception:
                    logger.debug("healthz.worker_file_read_failed", exc_info=True)

        if worker_info is None:
            payload["status"] = "degraded"
            payload["worker"] = {
                "status": "unknown",
                "heartbeat_source": "none",
                "version_consistent": False,
                "reason": "heartbeat_missing",
            }
            return payload

        hb_epoch = float(worker_info.get("updated_at_epoch") or worker_info.get("last_heartbeat_epoch") or 0.0)
        age = max(0.0, round(now - hb_epoch, 2)) if hb_epoch > 0 else None
        worker_sha = str(worker_info.get("source_sha") or "unknown")
        version_consistent = (worker_sha == resolved_settings.source_sha)
        reason = None
        if age is None or age > 30.0:
            payload["status"] = "degraded"
            reason = "heartbeat_stale"
        elif not version_consistent:
            payload["status"] = "degraded"
            reason = "version_mismatch"

        payload["worker"] = {
            "status": str(worker_info.get("status") or "unknown"),
            "worker_id": str(worker_info.get("worker_id") or ""),
            "source_sha": worker_sha,
            "image_tag": str(worker_info.get("image_tag") or "unknown"),
            "active_runs": int(worker_info.get("active_runs") or 0),
            "heartbeat_age_seconds": age,
            "heartbeat_source": heartbeat_source,
            "version_consistent": version_consistent,
            **({"reason": reason} if reason else {}),
        }
        return payload

    @app.get("/healthz")
    async def health() -> dict[str, object]:
        return await _build_health_payload(include_worker=False)

    @app.get("/api/v1/healthz")
    async def api_health() -> dict[str, object]:
        return await _build_health_payload(include_worker=True)

    from zhanggui.api.media_router import router as media_router
    app.include_router(media_router)
    app.include_router(platform_router, prefix="/api/v1")
    app.include_router(workspace_intelligence_router, prefix="/api/v1")
    app.include_router(auth_router, prefix="/api/v1")
    app.include_router(mcp_router, prefix="/api/v1")
    app.include_router(analytics_router, prefix="/api/v1")
    app.include_router(knowledge_router, prefix="/api/v1")
    app.include_router(knowledge_upload_router, prefix="/api/v1")
    app.include_router(knowledge_recovery_router, prefix="/api/v1")
    app.include_router(catalog_router, prefix="/api/v1")
    app.include_router(catalog_management_router, prefix="/api/v1")
    app.include_router(admin_router, prefix="/api/v1")
    app.include_router(admin_reading_router, prefix="/api/v1")
    app.include_router(admin_proposals_router, prefix="/api/v1")
    from zhanggui.api.routes.mcp_external import router as external_mcp_router
    app.include_router(external_mcp_router, prefix="/api/v1")
    from zhanggui.api.routes.commerce import router as commerce_router
    app.include_router(commerce_router, prefix="/api/v1")
    return app
