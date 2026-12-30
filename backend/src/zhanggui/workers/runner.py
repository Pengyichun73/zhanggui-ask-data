import asyncio
import json
import logging
import socket
import time
import uuid
from contextlib import suppress
from dataclasses import dataclass
from pathlib import Path
from typing import Any

from sqlalchemy.exc import DBAPIError

from zhanggui.capabilities.registry import CapabilityRegistry
from zhanggui.core.config import Settings
from zhanggui.core.errors import PlatformError
from zhanggui.core.logging import log_context
from zhanggui.orchestration.harness import execute_capability
from zhanggui.orchestration.suggestions import SuggestionGenerator
from zhanggui.storage.repository import PlatformRepository
from zhanggui.orchestration.delivery import EventBuffer, bind_delivery, reset_delivery


logger = logging.getLogger(__name__)


@dataclass(frozen=True, slots=True)
class WorkerRunContext:
    run_id: str
    session_id: str
    owner_id: str
    attempt: int
    worker_id: str
    mode: str | None = None


class RunWorker:
    def __init__(
        self,
        repository: PlatformRepository,
        capabilities: CapabilityRegistry,
        settings: Settings,
    ) -> None:
        self._repository = repository
        self._capabilities = capabilities
        self._settings = settings
        self._worker_id = f"{socket.gethostname()}:{uuid.uuid4()}"
        self._draining: set[asyncio.Task[Any]] = set()
        self._suggestion_generator = SuggestionGenerator(repository._sessions, settings)
        self._health_last_written = 0.0
        self._health_status = "starting"
        self._shared_hb_table_ready = False

    async def _write_shared_heartbeat(self, status: str | None = None, *, active_runs: int | None = None) -> None:
        now = time.time()
        if status is not None:
            self._health_status = status
        payload = {
            "status": self._health_status,
            "worker_id": self._worker_id,
            "source_sha": self._settings.source_sha,
            "image_tag": self._settings.image_tag,
            "worker_concurrency": self._settings.worker_concurrency,
            "active_runs": active_runs if active_runs is not None else len(self._draining),
            "updated_at_epoch": now,
        }
        cache = getattr(self, "_cache", None)
        if cache is None:
            with suppress(Exception):
                from zhanggui.core.cache import create_cache_service
                cache = create_cache_service(self._settings)
                self._cache = cache
        if cache is not None and hasattr(cache, "set") and getattr(cache, "active_backend", None) == "redis":
            try:
                encoded = json.dumps(payload, ensure_ascii=True)
                await cache.set(f"zhanggui:worker:heartbeat:{self._worker_id}", encoded, ttl_seconds=30.0)
                await cache.set("zhanggui:worker:heartbeat:latest", encoded, ttl_seconds=30.0)
                if getattr(cache, "active_backend", None) == "redis":
                    return
            except Exception:
                logger.warning("worker.shared_heartbeat_redis_failed", exc_info=True)
        # Fallback: MySQL lightweight worker_heartbeats table
        try:
            from sqlalchemy import text
            async with self._repository._sessions() as session:
                if not self._shared_hb_table_ready:
                    await session.execute(text(
                        "CREATE TABLE IF NOT EXISTS worker_heartbeats ("
                        "worker_id VARCHAR(128) PRIMARY KEY, "
                        "status VARCHAR(32) NOT NULL, "
                        "source_sha VARCHAR(128) NOT NULL, "
                        "image_tag VARCHAR(128) NOT NULL, "
                        "active_runs INT NOT NULL DEFAULT 0, "
                        "updated_at DATETIME(6) NOT NULL"
                        ")"
                    ))
                    self._shared_hb_table_ready = True
                await session.execute(
                    text(
                        "INSERT INTO worker_heartbeats (worker_id, status, source_sha, image_tag, active_runs, updated_at) "
                        "VALUES (:worker_id, :status, :source_sha, :image_tag, :active_runs, UTC_TIMESTAMP(6)) "
                        "ON DUPLICATE KEY UPDATE status=VALUES(status), source_sha=VALUES(source_sha), "
                        "image_tag=VALUES(image_tag), active_runs=VALUES(active_runs), updated_at=VALUES(updated_at)"
                    ),
                    {
                        "worker_id": self._worker_id[:128],
                        "status": str(payload["status"])[:32],
                        "source_sha": str(payload["source_sha"])[:128],
                        "image_tag": str(payload["image_tag"])[:128],
                        "active_runs": int(payload["active_runs"]),
                    },
                )
                await session.commit()
        except Exception:
            logger.warning("worker.shared_heartbeat_mysql_failed", exc_info=True)

    async def _shared_heartbeat_loop(self) -> None:
        while True:
            await self._write_shared_heartbeat()
            await asyncio.sleep(10.0)

    def _write_health(self, status: str | None = None, *, active_runs: int | None = None) -> None:
        now = time.time()
        if status is not None:
            self._health_status = status
        if now - self._health_last_written < 2.0 and status is None:
            return
        target = Path(self._settings.worker_health_file)
        payload = {
            "status": self._health_status,
            "worker_id": self._worker_id,
            "source_sha": self._settings.source_sha,
            "image_tag": self._settings.image_tag,
            "worker_concurrency": self._settings.worker_concurrency,
            "active_runs": active_runs if active_runs is not None else len(self._draining),
            "last_heartbeat_epoch": now,
        }
        try:
            target.parent.mkdir(parents=True, exist_ok=True)
            temporary = target.with_suffix(target.suffix + ".tmp")
            temporary.write_text(json.dumps(payload, ensure_ascii=True), encoding="utf-8")
            temporary.replace(target)
            self._health_last_written = now
        except OSError:
            logger.warning("worker.health_write_failed", extra={"path": str(target)}, exc_info=True)

    def _schedule_suggestions(self, run_id: str) -> None:
        async def _run() -> None:
            try:
                await self._suggestion_generator.generate_for_run(run_id)
            except Exception:
                logger.debug("worker.suggestions.background_skipped", extra={"run_id": run_id}, exc_info=True)

        task = asyncio.create_task(_run())
        self._draining.add(task)
        task.add_done_callback(self._draining.discard)

    async def run_forever(self) -> None:
        self._write_health("idle")
        async with asyncio.TaskGroup() as task_group:
            task_group.create_task(self._shared_heartbeat_loop())
            for worker_index in range(self._settings.worker_concurrency):
                task_group.create_task(self._run_loop(worker_index))

    async def _run_loop(self, worker_index: int) -> None:
        analytics = None if self._settings.worker_concurrency == 1 else worker_index == 0
        connection_failures = 0
        while True:
            try:
                self._write_health("idle")
                run = await self._repository.claim_next_run(self._worker_id, analytics=analytics)
            except DBAPIError as error:
                error_code = getattr(error.orig, "args", (None,))[0] if getattr(error.orig, "args", ()) else None
                if not error.connection_invalidated and error_code not in {2002, 2003, 2006, 2013, 2055}:
                    raise
                delay = min(30, 2 ** connection_failures)
                connection_failures = min(connection_failures + 1, 5)
                logger.warning("worker.queue.connection_retry", extra={
                    "worker_id": self._worker_id, "worker_index": worker_index,
                    "retry_delay_seconds": delay, "database_error_code": error_code,
                })
                self._write_health("degraded")
                await asyncio.sleep(delay)
                continue
            connection_failures = 0
            if run is None:
                await asyncio.sleep(self._settings.worker_poll_interval_seconds)
                continue
            self._write_health("running", active_runs=1)
            await self._execute_run(run)
            self._write_health("idle")

    async def _execute_run(self, run: Any) -> None:
        with log_context(
            run_id=run.id, session_id=getattr(run, "session_id", None), attempt=run.attempt,
            worker_id=self._worker_id, capability_id=run.capability_id,
            execution_id=str(uuid.uuid4()),
        ):
            await self._execute_claimed_run(run)

    async def _execute_claimed_run(self, run: Any) -> None:
        executor = self._capabilities.executor_for(run.capability_id)
        if executor is None:
            await self._fail_if_still_owner(
                run,
                PlatformError("CAPABILITY_UNAVAILABLE", "当前 Worker 尚未注册该业务能力。", 503),
            )
            return

        context = WorkerRunContext(
            run_id=run.id,
            session_id=run.session_id,
            owner_id=run.owner_id,
            attempt=run.attempt,
            worker_id=self._worker_id,
            mode=run.mode,
        )
        buffer = EventBuffer(self._repository, run, self._worker_id) if self._settings.progressive_delivery_enabled else None

        async def progress_sink(event: dict[str, Any]) -> None:
            if buffer is not None:
                await buffer.emit("progress", event)
            else:
                await self._repository.append_progress(run.id, self._worker_id, run.attempt, event)

        async def invoke() -> dict[str, Any]:
            token = bind_delivery(buffer)
            try:
                result = await execute_capability(executor, dict(run.input_json), context, self._settings, progress_sink)
                if buffer is not None:
                    await buffer.flush()
                return result
            finally:
                reset_delivery(token)

        execution = asyncio.create_task(invoke())
        control: dict[str, str] = {}
        heartbeat = asyncio.create_task(self._heartbeat(run, execution, control))
        watcher = asyncio.create_task(self._watch_control(run, execution, control))
        try:
            await asyncio.wait({execution, watcher}, return_when=asyncio.FIRST_COMPLETED)
            if not execution.done():
                done, _ = await asyncio.wait({execution}, timeout=5)
                if not done:
                    raise asyncio.CancelledError
            result = await execution
            if not isinstance(result, dict):
                raise PlatformError("INVALID_CAPABILITY_RESULT", "业务能力必须返回标准化对象。", 500)
            if await self._repository.should_cancel_run(run.id, self._worker_id, run.attempt):
                await self._repository.cancel_claimed_run(run.id, self._worker_id, run.attempt)
                logger.info("run.cancelled")
                return
            if result.get("status") == "awaiting_input":
                waiting = await self._await_input(run, result)
                logger.info("run.waiting_input" if waiting else "run.cancelled")
                return
            outcome = await self._repository.complete_run(run.id, self._worker_id, run.attempt, result)
            logger.info("run.cancelled" if outcome == "cancelled" else "run.completed")
            if outcome != "cancelled" and getattr(self._settings, "suggestions_enabled", True):
                self._schedule_suggestions(run.id)
        except asyncio.CancelledError:
            current = asyncio.current_task()
            if current is not None and current.cancelling():
                control["reason"] = "worker_shutdown"
                raise
            if buffer is not None:
                await buffer.close()
            try:
                if await self._repository.should_cancel_run(run.id, self._worker_id, run.attempt):
                    await self._repository.cancel_claimed_run(run.id, self._worker_id, run.attempt)
            except PlatformError as error:
                if error.code != "WORKER_LEASE_LOST":
                    raise
            logger.info("run.execution_cancelled")
        except PlatformError as error:
            if error.code == "WORKER_LEASE_LOST":
                if buffer is not None:
                    await buffer.close()
                await self._finish_cancel_if_owned(run)
                return
            if buffer is not None:
                await buffer.close()
            logger.warning("run.execution_error", extra={"error_code": error.code}, exc_info=True)
            await self._fail_if_still_owner(run, error)
        except Exception:
            if buffer is not None:
                await buffer.close()
            logger.exception("run.execution_failed")
            await self._fail_if_still_owner(
                run,
                PlatformError("INTERNAL_ERROR", "任务执行失败，请联系系统管理员并提供任务编号。", 500),
            )
        finally:
            cleanup_started = time.monotonic()
            if not execution.done() and not execution.cancelling():
                execution.cancel()
            for task in (heartbeat, watcher):
                if not task.done() and not task.cancelling():
                    task.cancel()
            finished, pending = await asyncio.wait({heartbeat, watcher}, timeout=5)
            for task in finished:
                self._execution_drained(task)
            for task in pending:
                self._draining.add(task)
                task.add_done_callback(self._execution_drained)
                logger.warning("run.cancel.control_cleanup_pending")
            if buffer is not None:
                await buffer.close()
            if not execution.done():
                done, _ = await asyncio.wait({execution}, timeout=5)
                if not done:
                    self._draining.add(execution)
                    execution.add_done_callback(self._execution_drained)
                    logger.warning("run.cancel.cleanup_deferred", extra={"reason": control.get("reason", "execution_failed")})
            if execution.done():
                with suppress(asyncio.CancelledError, Exception):
                    execution.result()
            logger.info("run.cancel.execution_cleanup_completed" if execution.done() else "run.cancel.execution_cleanup_pending",
                        extra={"reason": control.get("reason", "normal_completion"),
                               "duration_ms": round((time.monotonic() - cleanup_started) * 1000, 2)})

    def _execution_drained(self, task: asyncio.Task[Any]) -> None:
        self._draining.discard(task)
        with suppress(asyncio.CancelledError, Exception):
            task.result()

    async def _finish_cancel_if_owned(self, run: Any) -> None:
        try:
            if await self._repository.execution_control(run.id, self._worker_id, run.attempt) == "cancelling":
                await self._repository.cancel_claimed_run(run.id, self._worker_id, run.attempt)
                logger.info("run.cancelled")
            else:
                logger.warning("run.lease_lost")
        except PlatformError as error:
            if error.code != "WORKER_LEASE_LOST":
                raise
            logger.warning("run.lease_lost")

    async def _watch_control(self, run: Any, execution: asyncio.Task[Any], control: dict[str, str]) -> None:
        while not execution.done():
            await asyncio.sleep(self._settings.worker_control_poll_interval_seconds)
            if execution.done() or control.get("reason"):
                return
            try:
                status = await self._repository.execution_control(run.id, self._worker_id, run.attempt)
            except Exception:
                status = "lease_lost"
                logger.warning("run.control.unavailable")
            if execution.done():
                return
            if status != "running":
                control.setdefault("reason", "user_cancel_requested" if status == "cancelling" else "lease_lost")
                logger.info("run.cancel.worker_detected", extra={"reason": control["reason"]})
                if not execution.cancelling():
                    logger.info("run.cancel.execution_cancel_called", extra={"reason": control["reason"]})
                    execution.cancel()
                return

    async def _await_input(self, run: Any, result: dict[str, Any]) -> bool:
        """执行器声明需要用户输入：把 run 置为 waiting_input，而不是完成。

        这是客服状态机能够多轮继续的前提；旧实现从不调用 await_input，
        导致 create_action_run 的前置条件永远无法满足。
        """
        interaction = result.get("interaction")
        if not isinstance(interaction, dict):
            raise PlatformError(
                "INVALID_CAPABILITY_RESULT", "awaiting_input 必须提供 interaction 对象。", 500
            )
        interaction_id = str(interaction.get("interaction_id") or "")
        question = str(interaction.get("question") or "")
        if not interaction_id or not question:
            raise PlatformError(
                "INVALID_CAPABILITY_RESULT",
                "awaiting_input 的 interaction 必须包含 interaction_id 与 question。",
                500,
            )
        pending_action = result.get("pending_action")
        if pending_action is not None and not isinstance(pending_action, dict):
            raise PlatformError(
                "INVALID_CAPABILITY_RESULT", "pending_action 必须是对象。", 500
            )
        return await self._repository.await_input(
            run.id,
            self._worker_id,
            run.attempt,
            interaction_id=interaction_id,
            question=question,
            source=str(interaction.get("source") or run.mode),
            pending_action=pending_action,
            interaction_details=interaction,
            blocks=result.get("blocks") or [],
            service_state={
                **(result.get("service") or {}),
                "flow_id": interaction.get("flow_id"),
                "step_id": interaction.get("step_id"),
                "slot": interaction.get("slot"),
                "options": interaction.get("options") or [],
                "blocks": result.get("blocks") or [],
            } if run.mode == "service" else None,
            case_context=result.get("_case_context"),
            decision_summary=result.get('decision_summary'),
        )

    async def _heartbeat(self, run: Any, execution: asyncio.Task[Any], control: dict[str, str] | None = None) -> None:
        interval = max(1.0, self._settings.worker_lease_seconds / 3)
        while not execution.done():
            await asyncio.sleep(interval)
            self._write_health("running", active_runs=1)
            if execution.done() or (control is not None and control.get("reason")):
                return
            if not await self._repository.extend_lease(run.id, self._worker_id, run.attempt):
                if control is not None:
                    status = await self._repository.execution_control(run.id, self._worker_id, run.attempt)
                    control.setdefault("reason", "user_cancel_requested" if status == "cancelling" else "lease_lost")
                if not execution.done() and not execution.cancelling():
                    execution.cancel()
                return

    async def _fail_if_still_owner(self, run: Any, error: PlatformError) -> None:
        try:
            if await self._repository.should_cancel_run(run.id, self._worker_id, run.attempt):
                await self._repository.cancel_claimed_run(run.id, self._worker_id, run.attempt)
                logger.info("run.cancelled")
                return
            outcome = await self._repository.fail_run(
                run.id,
                self._worker_id,
                run.attempt,
                error.code,
                error.message,
            )
            logger.warning("run.cancelled" if outcome == "cancelled" else "run.failed", extra={"error_code": error.code})
        except PlatformError as lease_error:
            if lease_error.code != "WORKER_LEASE_LOST":
                raise
            logger.warning("run.lease_lost")
