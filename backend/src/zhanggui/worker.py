import asyncio
import logging

from zhanggui.capabilities.registry import CapabilityRegistry
from zhanggui.capabilities.bootstrap import register_capabilities
from zhanggui.core.config import load_settings
from zhanggui.core.database import (
    create_analytics_engines,
    create_customer_engine,
    create_database_engine,
    create_session_factory,
)
from zhanggui.core.errors import PlatformError
from zhanggui.core.logging import configure_logging
from zhanggui.storage.repository import PlatformRepository
from zhanggui.workers.runner import RunWorker


async def main() -> None:
    settings = load_settings()
    configure_logging(settings, "worker")
    engine = create_database_engine(settings)
    sessions = create_session_factory(engine)
    if engine is None or sessions is None:
        raise PlatformError("DEPENDENCY_UNAVAILABLE", "请配置 PLATFORM_DATABASE_URL。", 503)
    analytics_engines = create_analytics_engines(settings)
    analytics_sessions = {
        name: create_session_factory(analytics_engine)
        for name, analytics_engine in analytics_engines.items()
    }
    customer_engine = create_customer_engine(settings)
    customer_sessions = create_session_factory(customer_engine)
    registry = register_capabilities(
        CapabilityRegistry(), settings, analytics_sessions, customer_sessions, sessions
    )
    try:
        worker = RunWorker(
            PlatformRepository(sessions, settings.worker_lease_seconds),
            registry,
            settings,
        )
        logging.getLogger(__name__).info("worker.started")
        await worker.run_forever()
    except Exception:
        logging.getLogger(__name__).exception("worker.stopped_unexpectedly")
        raise
    finally:
        await engine.dispose()
        for analytics_engine in analytics_engines.values():
            await analytics_engine.dispose()
        if customer_engine is not None:
            await customer_engine.dispose()


if __name__ == "__main__":
    asyncio.run(main())
