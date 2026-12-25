from types import SimpleNamespace
import asyncio
from unittest.mock import AsyncMock

import pytest

from zhanggui.capabilities.registry import CapabilityRegistry
from zhanggui.core.config import Settings
from zhanggui.workers.runner import RunWorker


@pytest.mark.asyncio
@pytest.mark.parametrize("invalid_result", [
    None,
    ["not-an-object"],
    {"status": "awaiting_input"},
    {"status": "awaiting_input", "interaction": {"question": "请选择"}},
    {"status": "awaiting_input", "interaction": {"interaction_id": "input"}},
    {"status": "awaiting_input", "interaction": {"interaction_id": "input", "question": "请选择"}, "pending_action": []},
])
async def test_worker_rejects_invalid_result_and_can_execute_next_run(invalid_result):
    executor = SimpleNamespace(execute=AsyncMock(side_effect=[invalid_result, {"blocks": []}]))
    registry = CapabilityRegistry()
    registry.register("customer_service.turn", executor)
    repository = SimpleNamespace(should_cancel_run=AsyncMock(return_value=False), fail_run=AsyncMock(),
                                 complete_run=AsyncMock(), await_input=AsyncMock())
    worker = RunWorker(repository, registry, Settings())
    run = SimpleNamespace(id="invalid-run", session_id="session", owner_id="owner", attempt=1,
                          capability_id="customer_service.turn", mode="service", input_json={})
    await worker._execute_run(run)
    repository.fail_run.assert_awaited_once()
    assert repository.fail_run.await_args.args[-2] == "INVALID_CAPABILITY_RESULT"
    repository.complete_run.assert_not_awaited()
    repository.await_input.assert_not_awaited()
    run.id = "next-valid-run"
    await worker._execute_run(run)
    repository.complete_run.assert_awaited_once()
    assert repository.complete_run.await_args.args[0] == "next-valid-run"
    assert repository.fail_run.await_count == 1


@pytest.mark.asyncio
@pytest.mark.parametrize("waiting", [True, False])
async def test_worker_waits_atomically_without_completing(waiting: bool) -> None:
    result = {"blocks": [{"type": "text", "text": "订单"}]}
    if waiting:
        result.update({
            "status": "awaiting_input",
            "interaction": {"interaction_id": "interaction", "question": "选择订单", "options": []},
            "pending_action": {"flow_id": "query_order_detail"},
        })
    registry = CapabilityRegistry()
    registry.register("customer_service.turn", SimpleNamespace(execute=AsyncMock(return_value=result)))
    repository = SimpleNamespace(
        should_cancel_run=AsyncMock(return_value=False),
        await_input=AsyncMock(), complete_run=AsyncMock(), fail_run=AsyncMock(),
        store_service_state=AsyncMock(),
    )
    run = SimpleNamespace(id="run", session_id="session", owner_id="owner", attempt=1,
                          capability_id="customer_service.turn", mode="service", input_json={})
    await RunWorker(repository, registry, Settings())._execute_run(run)
    assert repository.await_input.await_count == int(waiting)
    assert repository.complete_run.await_count == int(not waiting)
    repository.store_service_state.assert_not_awaited()
    repository.fail_run.assert_not_awaited()
    if waiting:
        assert repository.await_input.call_args.kwargs["blocks"] == result["blocks"]


@pytest.mark.asyncio
async def test_unavailable_capability_is_still_explicit() -> None:
    repository = SimpleNamespace(should_cancel_run=AsyncMock(return_value=False), fail_run=AsyncMock())
    run = SimpleNamespace(id="run", attempt=1, capability_id="orchestration.auto")
    await RunWorker(repository, CapabilityRegistry(), Settings())._execute_run(run)
    assert repository.fail_run.call_args.args[-2] == "CAPABILITY_UNAVAILABLE"


@pytest.mark.asyncio
async def test_heartbeat_cancellation_does_not_exit_consumer() -> None:
    async def execute(payload, context):
        await asyncio.Event().wait()

    registry = CapabilityRegistry()
    registry.register("customer_service.turn", SimpleNamespace(execute=execute))
    repository = SimpleNamespace(should_cancel_run=AsyncMock(return_value=True), cancel_claimed_run=AsyncMock())
    worker = RunWorker(repository, registry, Settings())

    async def heartbeat(run, execution, control=None):
        await asyncio.sleep(0)
        execution.cancel()

    worker._heartbeat = heartbeat
    run = SimpleNamespace(id="run", session_id="session", owner_id="owner", attempt=1,
                          capability_id="customer_service.turn", mode="service", input_json={})
    await worker._execute_run(run)
    repository.cancel_claimed_run.assert_awaited_once()
