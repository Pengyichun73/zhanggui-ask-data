import asyncio
import logging
import socket
import uuid
from contextlib import suppress
from dataclasses import dataclass
from typing import Any

from zhanggui.capabilities.registry import CapabilityRegistry
from zhanggui.core.config import Settings
from zhanggui.core.errors import PlatformError
from zhanggui.core.logging import log_context
from zhanggui.orchestration.harness import execute_capability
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

    async def run_forever(self) -> None:
        async with asyncio.TaskGroup() as task_group:
            for worker_index in range(self._settings.worker_concurrency):
                task_group.create_task(self._run_loop(worker_index))

    async def _run_loop(self, worker_index: int) -> None:
        analytics = None if self._settings.worker_concurrency == 1 else worker_index == 0
        while True:
            run = await self._repository.claim_next_run(self._worker_id, analytics=analytics)
            if run is None:
                await asyncio.sleep(self._settings.worker_poll_interval_seconds)
                continue
            await self._execute_run(run)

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
                return await execute_capability(executor, dict(run.input_json), context, self._settings, progress_sink)
            finally:
                reset_delivery(token)

        execution = asyncio.create_task(invoke())
        heartbeat = asyncio.create_task(self._heartbeat(run, execution))
        try:
            result = await execution
            if buffer is not None:
                await buffer.flush()
            if not isinstance(result, dict):
                raise PlatformError("INVALID_CAPABILITY_RESULT", "业务能力必须返回标准化对象。", 500)
            if await self._repository.should_cancel_run(run.id, self._worker_id, run.attempt):
                await self._repository.cancel_claimed_run(run.id, self._worker_id, run.attempt)
                logger.info("run.cancelled")
                return
            if result.get("status") == "awaiting_input":
                await self._await_input(run, result)
                logger.info("run.waiting_input")
                return
            await self._repository.complete_run(run.id, self._worker_id, run.attempt, result)
            logger.info("run.completed")
        except asyncio.CancelledError:
            current = asyncio.current_task()
            if current is not None and current.cancelling():
                raise
            try:
                if await self._repository.should_cancel_run(run.id, self._worker_id, run.attempt):
                    await self._repository.cancel_claimed_run(run.id, self._worker_id, run.attempt)
            except PlatformError as error:
                if error.code != "WORKER_LEASE_LOST":
                    raise
            logger.info("run.execution_cancelled")
        except PlatformError as error:
            if error.code == "WORKER_LEASE_LOST":
                logger.warning("run.lease_lost")
                return
            logger.warning("run.execution_error", extra={"error_code": error.code}, exc_info=True)
            await self._fail_if_still_owner(run, error)
        except Exception:
            logger.exception("run.execution_failed")
            await self._fail_if_still_owner(
                run,
                PlatformError("INTERNAL_ERROR", "任务执行失败，请联系系统管理员并提供任务编号。", 500),
            )
        finally:
            if buffer is not None:
                await buffer.close()
            heartbeat.cancel()
            with suppress(asyncio.CancelledError):
                await heartbeat

    async def _await_input(self, run: Any, result: dict[str, Any]) -> None:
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
        await self._repository.await_input(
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
        )

    async def _heartbeat(self, run: Any, execution: asyncio.Task[Any]) -> None:
        interval = max(1.0, self._settings.worker_lease_seconds / 3)
        while not execution.done():
            await asyncio.sleep(interval)
            if execution.done():
                return
            if not await self._repository.extend_lease(run.id, self._worker_id, run.attempt):
                execution.cancel()
                return

    async def _fail_if_still_owner(self, run: Any, error: PlatformError) -> None:
        try:
            if await self._repository.should_cancel_run(run.id, self._worker_id, run.attempt):
                await self._repository.cancel_claimed_run(run.id, self._worker_id, run.attempt)
                logger.info("run.cancelled")
                return
            await self._repository.fail_run(
                run.id,
                self._worker_id,
                run.attempt,
                error.code,
                error.message,
            )
            logger.warning("run.failed", extra={"error_code": error.code})
        except PlatformError as lease_error:
            if lease_error.code != "WORKER_LEASE_LOST":
                raise
            logger.warning("run.lease_lost")
