import json
from types import SimpleNamespace
from unittest.mock import AsyncMock

import pytest

from zhanggui.core.errors import PlatformError
from zhanggui.orchestration.delivery import EventBuffer


@pytest.mark.asyncio
@pytest.mark.parametrize("event_type", ["content.delta", "block.upsert", "content.completed"])
@pytest.mark.parametrize("extra_bytes", [0, 1])
async def test_event_payload_exact_byte_budget(event_type, extra_bytes, caplog):
    repository = SimpleNamespace(append_delivery_batch=AsyncMock())
    buffer = EventBuffer(repository, SimpleNamespace(id="budget-run", attempt=1), "budget-worker", window=0.001)
    payload = {"text": "中文😀"}
    padding = 256 * 1024 - len(json.dumps(payload, ensure_ascii=False).encode("utf-8")) + extra_bytes
    payload["text"] += "a" * padding
    assert len(json.dumps(payload, ensure_ascii=False).encode("utf-8")) == 256 * 1024 + extra_bytes
    try:
        if extra_bytes and event_type == "content.delta":
            with pytest.raises(PlatformError) as caught:
                await buffer.emit(event_type, payload, wait=True)
            assert caught.value.code == "DELIVERY_TOO_LARGE"
            assert caught.value.status_code == 422
            repository.append_delivery_batch.assert_not_awaited()
        elif extra_bytes:
            with caplog.at_level("INFO", logger="zhanggui.orchestration.delivery"):
                await buffer.emit(event_type, payload, wait=True)
            repository.append_delivery_batch.assert_not_awaited()
            assert any(record.getMessage() == "run.delivery.deferred" for record in caplog.records)
        else:
            await buffer.emit(event_type, payload, wait=True)
            repository.append_delivery_batch.assert_awaited_once_with("budget-run", "budget-worker", 1, [(event_type, payload)])
    finally:
        await buffer.close()


@pytest.mark.asyncio
async def test_worker_retains_deferred_large_block_in_final_snapshot():
    from zhanggui.capabilities.registry import CapabilityRegistry
    from zhanggui.core.config import Settings
    from zhanggui.orchestration.delivery import publish_blocks
    from zhanggui.workers.runner import RunWorker

    block = {"id": "large-result", "type": "text", "text": "中" * 100000}
    result = {"blocks": [block]}
    guard = AsyncMock()

    class Executor:
        async def execute(self, payload, context):
            await publish_blocks([block], guard)
            return result

    repository = SimpleNamespace(append_delivery_batch=AsyncMock(), complete_run=AsyncMock(),
                                 should_cancel_run=AsyncMock(return_value=False), fail_run=AsyncMock())
    registry = CapabilityRegistry()
    registry.register("analytics.query", Executor())
    run = SimpleNamespace(id="large-run", session_id="session", owner_id="owner", attempt=1,
                          capability_id="analytics.query", input_json={}, mode="analytics")
    worker = RunWorker(repository, registry, Settings(PROGRESSIVE_DELIVERY_ENABLED=True))
    await worker._execute_run(run)
    repository.fail_run.assert_not_awaited()
    repository.append_delivery_batch.assert_not_awaited()
    repository.complete_run.assert_awaited_once()
    assert repository.complete_run.await_args.args[-1]["blocks"] == [block]
