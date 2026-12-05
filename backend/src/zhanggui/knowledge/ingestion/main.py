import asyncio
import logging
import signal
import uuid
from contextlib import suppress

from zhanggui.core.config import load_settings
from zhanggui.core.database import create_database_engine, create_session_factory
from zhanggui.core.logging import configure_logging, log_context
from zhanggui.knowledge.ingestion.errors import IngestionError, LeaseLost
from zhanggui.knowledge.ingestion.pipeline import Pipeline
from zhanggui.knowledge.ingestion.repository import Lease, Repository
from zhanggui.knowledge.ingestion.scanner import Scanner
from zhanggui.knowledge.ingestion.batch import Batch


logger = logging.getLogger("zhanggui.knowledge.ingestion")


async def _wait(stop: asyncio.Event, seconds: float) -> None:
    with suppress(TimeoutError):
        await asyncio.wait_for(stop.wait(), timeout=seconds)


async def _process(repository: Repository, pipeline: Pipeline, lease: Lease) -> None:
    with log_context(revision_id=lease.revision_id):
        await _process_revision(repository, pipeline, lease)


async def _process_revision(repository: Repository, pipeline: Pipeline, lease: Lease) -> None:
    seconds = pipeline.settings.knowledge_ingest_lease_seconds

    async def renew() -> None:
        while True:
            await asyncio.sleep(max(0.2, seconds / 3))
            await repository.renew(lease, seconds)

    work = asyncio.create_task(pipeline.process(lease))
    heartbeat = asyncio.create_task(renew())
    try:
        done, _ = await asyncio.wait((work, heartbeat), return_when=asyncio.FIRST_COMPLETED)
        if work in done:
            await work
        else:
            await heartbeat
        logger.info("ingestion.revision.published", extra={"revision_id": lease.revision_id})
    except LeaseLost:
        logger.warning("ingestion.revision.lease_lost", extra={"revision_id": lease.revision_id})
        raise
    except Exception as exc:
        work.cancel()
        heartbeat.cancel()
        await asyncio.gather(work, heartbeat, return_exceptions=True)
        code = exc.code if isinstance(exc, IngestionError) else "INGESTION_FAILED"
        try:
            await repository.fail(
                lease, code, pipeline.settings.knowledge_ingest_max_attempts,
                pipeline.settings.knowledge_ingest_retry_seconds,
            )
        except LeaseLost:
            pass
        except Exception:
            logger.warning("ingestion.failure_record.unavailable", extra={"revision_id": lease.revision_id})
        logger.warning("ingestion.revision.failed", extra={"revision_id": lease.revision_id, "error_code": code}, exc_info=True)
        raise IngestionError(code) from None
    finally:
        work.cancel()
        heartbeat.cancel()
        await asyncio.gather(work, heartbeat, return_exceptions=True)


async def run() -> None:
    settings = load_settings()
    engine = create_database_engine(settings)
    sessions = create_session_factory(engine)
    if engine is None or sessions is None:
        raise ValueError("知识入库需要 PLATFORM_DATABASE_URL")
    repository = Repository(sessions)
    pipeline = None
    tasks: list[asyncio.Task] = []
    stop = asyncio.Event()
    loop = asyncio.get_running_loop()
    for signal_number in (signal.SIGINT, signal.SIGTERM):
        try:
            loop.add_signal_handler(signal_number, stop.set)
        except (NotImplementedError, RuntimeError):
            pass
    owner = uuid.uuid4().hex

    async def worker_heartbeat() -> None:
        while not stop.is_set():
            try:
                await repository.record_worker_heartbeat(settings.knowledge_ingest_enabled)
            except Exception:
                logger.warning("worker_heartbeat_unavailable")
            await _wait(stop, max(1, min(15, settings.knowledge_ingest_lease_seconds / 3)))

    try:
        await repository.record_worker_heartbeat(settings.knowledge_ingest_enabled)
        tasks.append(asyncio.create_task(worker_heartbeat()))
        if not settings.knowledge_ingest_enabled:
            logger.info("ingestion_disabled")
            await stop.wait()
            return
        batch = Batch(settings)
        pipeline = Pipeline(repository, settings)
        scanner = Scanner(repository, settings, pipeline, owner, batch)
        try:
            await scanner.scan_once()
        except Exception as exc:
            batch.pause(getattr(exc, "code", "SOURCE_SCAN_FAILED"))
            raise

        async def scan_loop() -> None:
            delay = settings.knowledge_scan_interval_seconds
            if settings.knowledge_file_stable_seconds > 0:
                delay = min(delay, settings.knowledge_file_stable_seconds + 1)
            while not stop.is_set():
                await _wait(stop, delay)
                if stop.is_set():
                    return
                try:
                    await scanner.scan_once()
                except LeaseLost:
                    batch.pause("LEASE_LOST")
                    raise
                except Exception as exc:
                    batch.pause(getattr(exc, "code", "SOURCE_SCAN_FAILED"))
                    raise
                delay = settings.knowledge_scan_interval_seconds

        async def worker_loop() -> None:
            while not stop.is_set():
                lease = None
                try:
                    lease = await repository.claim(
                        owner, pipeline.version, settings.knowledge_ingest_lease_seconds,
                        settings.knowledge_ingest_max_attempts,
                        document_ids=batch.document_ids,
                    )
                    if lease is not None:
                        await _process(repository, pipeline, lease)
                        continue
                except Exception as exc:
                    batch.pause(getattr(exc, "code", "INGESTION_FAILED"), lease.revision_id if lease else None)
                    raise
                await _wait(stop, min(2, settings.knowledge_scan_interval_seconds))

        tasks.extend((asyncio.create_task(scan_loop()), asyncio.create_task(worker_loop())))
        stop_task = asyncio.create_task(stop.wait())
        tasks.append(stop_task)
        done, _ = await asyncio.wait(tasks, return_when=asyncio.FIRST_COMPLETED)
        for task in done:
            await task
    finally:
        for task in tasks:
            task.cancel()
        await asyncio.gather(*tasks, return_exceptions=True)
        if pipeline is not None:
            with suppress(Exception):
                await asyncio.to_thread(pipeline.writer.close)
        await engine.dispose()


def main() -> None:
    configure_logging(load_settings(), "knowledge-ingest")
    logging.getLogger("pymilvus").setLevel(logging.CRITICAL + 1)
    logging.getLogger("httpx").setLevel(logging.WARNING)
    logging.getLogger("httpcore").setLevel(logging.CRITICAL + 1)
    try:
        asyncio.run(run())
    except KeyboardInterrupt:
        pass
    except Exception:
        logger.exception("ingestion.startup.failed")
        raise SystemExit(1) from None


if __name__ == "__main__":
    main()
