from collections.abc import AsyncIterator
from contextlib import asynccontextmanager
import asyncio
import logging
from typing import Any

from fastapi import FastAPI, Request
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

    @app.exception_handler(PlatformError)
    async def platform_error_handler(_: Request, error: PlatformError) -> JSONResponse:
        logger.log(
            logging.WARNING if error.status_code >= 500 else logging.INFO,
            "http.platform_error",
            extra={"error_code": error.code, "status_code": error.status_code},
        )
        return JSONResponse(
            status_code=error.status_code,
            content={"error": {"code": error.code, "message": error.message}},
        )

    @app.get("/healthz")
    async def health() -> dict[str, object]:
        return {
            "status": "ready",
            "environment": resolved_settings.environment,
            "cache_backend": cache.active_backend,
            "platform_database_configured": session_factory is not None,
            "analytics_databases": sorted(analytics_engines),
            "available_capabilities": sum(
                entry["available"] is True for entry in registry.public_status()
            ),
        }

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
    return app
