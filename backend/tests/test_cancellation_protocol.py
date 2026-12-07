import asyncio
from types import SimpleNamespace
from unittest.mock import AsyncMock

import pytest

from zhanggui.capabilities.registry import CapabilityRegistry
from zhanggui.core.config import Settings
from zhanggui.core.errors import PlatformError
from zhanggui.knowledge.capability import KnowledgeExecutor
from zhanggui.knowledge.repository import KnowledgeChunk
from zhanggui.orchestration.delivery import EventBuffer, TextDelivery, bind_delivery, reset_delivery
from zhanggui.orchestration.harness import publish_progress
from zhanggui.workers.runner import RunWorker
from zhanggui.unified.capability import UnifiedServiceExecutor


def fixture(execute, *, progressive=False):
    state = {"status": "running"}
    repository = SimpleNamespace(
        execution_control=AsyncMock(side_effect=lambda *args: state["status"]),
        should_cancel_run=AsyncMock(side_effect=lambda *args: state["status"] == "cancelling"),
        cancel_claimed_run=AsyncMock(), complete_run=AsyncMock(), fail_run=AsyncMock(),
        append_delivery_batch=AsyncMock(), extend_lease=AsyncMock(return_value=True),
    )
    registry = CapabilityRegistry()
    registry.register("knowledge.query", SimpleNamespace(execute=execute))
    settings = Settings(APP_ENV="local", AI_TRACING_ENABLED=False, PROGRESSIVE_DELIVERY_ENABLED=progressive,
                        APP_WORKER_CONTROL_POLL_INTERVAL_SECONDS=0.25)
    worker = RunWorker(repository, registry, settings)
    run = SimpleNamespace(id="synthetic-run", session_id="synthetic-session", owner_id="synthetic-owner", attempt=1,
                          capability_id="knowledge.query", mode="knowledge", input_json={})
    return state, repository, worker, run


@pytest.mark.asyncio
@pytest.mark.parametrize("reason", ["cancelling", "lease_lost"])
async def test_control_watcher_cancels_consumption_without_false_success(reason):
    started, closed = asyncio.Event(), asyncio.Event()

    async def execute(payload, context):
        started.set()
        try:
            await asyncio.Event().wait()
        finally:
            closed.set()

    state, repository, worker, run = fixture(execute)
    task = asyncio.create_task(worker._execute_run(run))
    await started.wait()
    state["status"] = reason
    await asyncio.wait_for(task, 2)
    assert closed.is_set() and not worker._draining
    assert repository.cancel_claimed_run.await_count == int(reason == "cancelling")
    repository.complete_run.assert_not_awaited()
    repository.fail_run.assert_not_awaited()


@pytest.mark.asyncio
async def test_flush_cancellation_fence_reconciles_cancelled_terminal():
    async def execute(payload, context):
        await publish_progress({"step": "合成步骤", "step_id": "synthetic", "status": "running"})
        return {"blocks": [{"type": "text", "text": "不可提交的答案"}]}

    state, repository, worker, run = fixture(execute, progressive=True)

    async def denied(*args):
        state["status"] = "cancelling"
        raise PlatformError("WORKER_LEASE_LOST", "任务取消", 409)

    repository.append_delivery_batch.side_effect = denied
    await asyncio.wait_for(worker._execute_run(run), 2)
    repository.cancel_claimed_run.assert_awaited_once()
    repository.complete_run.assert_not_awaited()
    repository.fail_run.assert_not_awaited()


@pytest.mark.asyncio
async def test_worker_shutdown_does_not_persist_user_cancel():
    started, closed = asyncio.Event(), asyncio.Event()

    async def execute(payload, context):
        started.set()
        try:
            await asyncio.Event().wait()
        finally:
            closed.set()

    _, repository, worker, run = fixture(execute)
    task = asyncio.create_task(worker._execute_run(run))
    await started.wait()
    task.cancel()
    with pytest.raises(asyncio.CancelledError):
        await asyncio.wait_for(task, 2)
    assert closed.is_set() and not worker._draining
    repository.cancel_claimed_run.assert_not_awaited()
    repository.complete_run.assert_not_awaited()
    repository.fail_run.assert_not_awaited()


@pytest.mark.asyncio
async def test_text_delivery_cancel_does_not_flush_pending_suffix():
    sink = SimpleNamespace(emit=AsyncMock())
    token = bind_delivery(sink)
    try:
        with pytest.raises(asyncio.CancelledError):
            async with TextDelivery("knowledge:0", AsyncMock(), True) as delivery:
                await delivery.append("已发布首段")
                await delivery.append("未提交尾段")
                raise asyncio.CancelledError
        sink.emit.assert_awaited_once()
        assert sink.emit.await_args.args[1]["text"] == "已发布首段"
        assert delivery.task.done()
    finally:
        reset_delivery(token)


@pytest.mark.asyncio
async def test_buffer_close_discards_pending_and_rejects_late_producer():
    repository = SimpleNamespace(append_delivery_batch=AsyncMock())
    buffer = EventBuffer(repository, SimpleNamespace(id="run", attempt=1), "worker", window=1)
    await buffer.emit("content.delta", {"text": "尾段"})
    await buffer.close()
    with pytest.raises(asyncio.CancelledError):
        await buffer.emit("content.delta", {"text": "迟到片段"})
    assert buffer.queue.empty() and buffer.task.done()
    repository.append_delivery_batch.assert_not_awaited()


@pytest.mark.asyncio
async def test_immediate_first_text_still_requires_publication_guard():
    repository = SimpleNamespace(append_delivery_batch=AsyncMock())
    buffer = EventBuffer(repository, SimpleNamespace(id="run", attempt=1), "worker", window=0.001)
    guard = AsyncMock(side_effect=PlatformError("KNOWLEDGE_SCOPE_CHANGED", "合成撤回", 409))
    token = bind_delivery(buffer)
    try:
        with pytest.raises(PlatformError) as caught:
            async with TextDelivery("knowledge:0", guard, True) as delivery:
                await delivery.append("首段也不能绕过权限")
        assert caught.value.code == "KNOWLEDGE_SCOPE_CHANGED"
        repository.append_delivery_batch.assert_not_awaited()
    finally:
        reset_delivery(token)
        await buffer.close()


@pytest.mark.asyncio
async def test_knowledge_stream_cancel_closes_generator_without_regeneration():
    started, closed = asyncio.Event(), asyncio.Event()

    class Model:
        calls = 0

        async def astream(self, *args, **kwargs):
            self.calls += 1
            try:
                yield SimpleNamespace(content="真实测试分片")
                started.set()
                await asyncio.Event().wait()
            finally:
                closed.set()

    executor = KnowledgeExecutor(Settings(KNOWLEDGE_MODEL_STREAMING_ENABLED=True, KNOWLEDGE_TOKEN_DELIVERY_ENABLED=False,
                                         KNOWLEDGE_LLM_REASONING_EFFORT=None))
    executor._llm = Model()
    task = asyncio.create_task(executor.answer("合成问题", []))
    await asyncio.wait_for(started.wait(), 2)
    task.cancel()
    with pytest.raises(asyncio.CancelledError):
        await task
    assert closed.is_set() and executor._llm.calls == 1


@pytest.mark.asyncio
async def test_model_close_error_still_finalizes_persisted_cancel():
    started = asyncio.Event()

    async def execute(payload, context):
        started.set()
        try:
            await asyncio.Event().wait()
        finally:
            raise RuntimeError("synthetic provider close failed")

    state, repository, worker, run = fixture(execute)
    task = asyncio.create_task(worker._execute_run(run))
    await started.wait()
    state["status"] = "cancelling"
    await asyncio.wait_for(task, 2)
    repository.cancel_claimed_run.assert_awaited_once()
    repository.fail_run.assert_not_awaited()
    repository.complete_run.assert_not_awaited()


@pytest.mark.asyncio
async def test_cancellation_propagates_to_all_parallel_branches():
    started = [asyncio.Event() for _ in range(3)]
    closed = [asyncio.Event() for _ in range(3)]

    async def branch(index):
        started[index].set()
        try:
            await asyncio.Event().wait()
        finally:
            closed[index].set()

    async def execute(payload, context):
        async with asyncio.TaskGroup() as group:
            for index in range(3):
                group.create_task(branch(index))

    state, repository, worker, run = fixture(execute)
    task = asyncio.create_task(worker._execute_run(run))
    await asyncio.gather(*(event.wait() for event in started))
    state["status"] = "cancelling"
    await asyncio.wait_for(task, 2)
    assert all(event.is_set() for event in closed)
    repository.cancel_claimed_run.assert_awaited_once()
    repository.complete_run.assert_not_awaited()


@pytest.mark.asyncio
async def test_closed_buffer_rejects_result_from_surviving_thread():
    import threading

    entered, release = threading.Event(), threading.Event()
    repository = SimpleNamespace(append_delivery_batch=AsyncMock())
    buffer = EventBuffer(repository, SimpleNamespace(id="run", attempt=1), "worker")

    def blocking_call():
        entered.set()
        if not release.wait(2):
            raise TimeoutError("synthetic thread was not released")
        return "late result"

    async def producer():
        result = await asyncio.to_thread(blocking_call)
        await buffer.emit("content.delta", {"text": result})

    task = asyncio.create_task(producer())
    try:
        assert await asyncio.to_thread(entered.wait, 1)
        await buffer.close()
        release.set()
        with pytest.raises(asyncio.CancelledError):
            await asyncio.wait_for(task, 2)
        repository.append_delivery_batch.assert_not_awaited()
    finally:
        release.set()
        await buffer.close()
        await asyncio.gather(task, return_exceptions=True)


@pytest.mark.asyncio
async def test_document_withdrawn_during_answer_blocks_final_publication():
    catalog = [{"document_id": "document", "revision_id": "revision", "title": "TEST-1 用户手册"}]
    executor = KnowledgeExecutor(Settings())
    executor.catalog = AsyncMock(side_effect=[catalog, []])
    executor.retrieve = AsyncMock(return_value=[KnowledgeChunk(
        chunk_id="chunk", content="合成片段", title="手册", parent_title="", item_name="设备", score=0.9,
        document_id="document", revision_id="revision",
    )])
    executor.answer = AsyncMock(return_value="尚未批准的答案")
    with pytest.raises(PlatformError) as caught:
        await executor.execute({"query": "TEST-1 如何使用"}, None)
    assert caught.value.code == "KNOWLEDGE_SCOPE_CHANGED"
    executor.answer.assert_awaited_once()


@pytest.mark.asyncio
@pytest.mark.parametrize("change", ["grant", "line", "scope"])
async def test_unified_publication_guard_rechecks_business_scope(change, monkeypatch):
    from contextlib import asynccontextmanager

    order = SimpleNamespace(items=[{"order_detail_id": "line", "sku_id": "sku"}])

    @asynccontextmanager
    async def sessions():
        yield SimpleNamespace()

    repository = SimpleNamespace(get_order=AsyncMock(return_value=order))
    monkeypatch.setattr("zhanggui.unified.capability.CustomerRepository", lambda session: repository)
    service = UnifiedServiceExecutor(Settings(), None, sessions)
    service.scopes.grants = AsyncMock(return_value=[{"customer_id": "customer", "demo": True}])
    service.knowledge_scope = AsyncMock(return_value={"revision": "expected"})
    if change == "grant":
        service.scopes.grants.return_value = []
    elif change == "line":
        order.items[0]["sku_id"] = "different"
    else:
        service.knowledge_scope.return_value = {"revision": "changed"}
    with pytest.raises(PlatformError) as caught:
        await service.check_publication(
            {"owner_id": "owner", "customer_id": "customer"}, SimpleNamespace(order_id="order"),
            {"order_detail_id": "line", "sku_id": "sku"}, scope={"revision": "expected"},
        )
    assert caught.value.code == ("CUSTOMER_SCOPE_REQUIRED" if change == "grant" else "KNOWLEDGE_SCOPE_CHANGED")
