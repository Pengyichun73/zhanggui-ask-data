import asyncio
import logging
import signal
from contextlib import suppress

from zhanggui.capabilities.registry import CapabilityRegistry
from zhanggui.capabilities.bootstrap import register_capabilities
from zhanggui.commerce.expiry import scan_due_orders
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
        async def expiry_loop() -> None:
            delay = settings.commerce_expiry_scan_interval_seconds
            while True:
                try:
                    released = await scan_due_orders(sessions)
                    if released:
                        logging.getLogger(__name__).info("commerce.expiry.released", extra={"orders": released})
                except asyncio.CancelledError:
                    raise
                except Exception:
                    logging.getLogger(__name__).exception("commerce.expiry.scan_failed")
                await asyncio.sleep(delay)

        worker = RunWorker(
            PlatformRepository(sessions, settings.worker_lease_seconds, settings.worker_concurrency),
            registry,
            settings,
        )
        logging.getLogger(__name__).info("worker.started")
        execution = asyncio.create_task(worker.run_forever())
        expiry_execution = asyncio.create_task(expiry_loop())
        loop = asyncio.get_running_loop()
        managed_signal = False
        try:
            try:
                loop.add_signal_handler(signal.SIGTERM, execution.cancel)
                managed_signal = True
            except (NotImplementedError, RuntimeError):
                pass
            await execution
        finally:
            if managed_signal:
                loop.remove_signal_handler(signal.SIGTERM)
            if not execution.done():
                execution.cancel()
            with suppress(asyncio.CancelledError):
                await execution
            if not expiry_execution.done():
                expiry_execution.cancel()
            with suppress(asyncio.CancelledError):
                await expiry_execution
    except asyncio.CancelledError:
        logging.getLogger(__name__).info("worker.shutdown", extra={"reason": "worker_shutdown"})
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
