import asyncio
from types import SimpleNamespace
from unittest.mock import AsyncMock

import pytest

from zhanggui.analytics.fast_path import identify_query
from zhanggui.analytics.metric_policy import load_metric_policy
from zhanggui.analytics.repository import ColumnMeta, MetricMeta
from zhanggui.core.errors import PlatformError
from zhanggui.orchestration.delivery import EventBuffer, apply_delivery
from zhanggui.orchestration.harness import publish_progress
from zhanggui.capabilities.registry import CapabilityRegistry
from zhanggui.core.config import Settings
from zhanggui.workers.runner import RunWorker


def metadata():
    metrics = [MetricMeta(identifier, identifier, definition.label, list(definition.relevant_columns))
               for identifier, definition in load_metric_policy().definitions.items()]
    return SimpleNamespace(list_metrics=AsyncMock(return_value=metrics), list_columns=AsyncMock(return_value=[
        ColumnMeta("dim_region.region_name", "region_name", "VARCHAR", "dimension", "地区", "dim_region"),
    ]))


@pytest.mark.asyncio
@pytest.mark.parametrize("query", [
    "按地区统计全部历史订单金额合计和订单记录数，保留没有匹配地区的订单，不假设币种。",
    "请保留没有匹配地区的订单，按地区查询订单记录数和订单金额合计，不假设币种。",
    "按地区统计去年订单记录数和订单金额合计，不假设币种，保留没有匹配地区的订单。",
])
async def test_fast_path_preserves_complete_supplementary_phrases(query):
    plan = await identify_query(metadata(), query)
    assert plan["confident"] is True
    assert set(plan["metric_ids"]) == {"GMV", "ORDER_COUNT"}
    assert set(plan["table_ids"]) == {"fact_order", "dim_region"} | ({"dim_date"} if "去年" in query else set())
    assert plan["keywords"][0] == query


@pytest.mark.asyncio
@pytest.mark.parametrize("query", [
    "按地区统计已支付订单金额合计", "按地区统计订单金额合计同比", "按地区统计2024年和2025年订单记录数",
    "按地区统计订单记录数，不含华东", "按地区统计利润", "按地区统计订单记录数;DROP TABLE fact_order",
    "统计订单记录数，保留没有匹配地区的订单", "按地区统计订单金额合计，保留没有匹配地区的已支付订单",
])
async def test_fast_path_unknown_semantics_fall_back(query):
    assert (await identify_query(metadata(), query))["confident"] is False


@pytest.mark.asyncio
async def test_fast_path_requires_current_dimension_metadata():
    repository = metadata()
    repository.list_columns.return_value = []
    assert (await identify_query(repository, "按地区统计订单记录数"))["confident"] is False


def block_event(identifier="eligibility", version=1, text="只读资格结论"):
    return "block.upsert", {"block_id": identifier, "version": version, "order": 1,
                            "block": {"type": "text", "text": text}}


def test_delivery_replay_reset_invalidation_and_unicode_offsets():
    event = block_event()
    initial = apply_delivery(None, [event], 1)
    assert apply_delivery(initial, [event], 1) == initial
    invalidated = apply_delivery(initial, [("block.invalidated", {"block_id": "eligibility", "version": 2})], 1)
    assert invalidated["blocks"] == []
    assert apply_delivery(initial, [("blocks.reset", {})], 2)["blocks"] == []
    delta = {"block_id": "answer", "version": 1, "offset": 0, "text": "中文😀", "order": 0}
    result = apply_delivery(None, [("content.delta", delta)], 1)
    result = apply_delivery(result, [("content.delta", {**delta, "version": 2, "offset": 3, "text": "继续"})], 1)
    assert result["blocks"][0]["text"] == "中文😀继续"
    with pytest.raises(PlatformError, match="增量"):
        apply_delivery(result, [("content.delta", {**delta, "version": 3, "offset": 0})], 1)


@pytest.mark.asyncio
async def test_buffer_flush_is_ordered_bounded_and_awaits_commit():
    repository = SimpleNamespace(append_delivery_batch=AsyncMock())
    guard = AsyncMock()
    buffer = EventBuffer(repository, SimpleNamespace(id="run", attempt=2), "worker", window=0.001)
    try:
        for index in range(65):
            kind, payload = block_event(identifier=str(index))
            await buffer.emit(kind, payload, guard=guard)
        await buffer.flush()
        batches = [call.args[3] for call in repository.append_delivery_batch.await_args_list]
        assert all(1 <= len(batch) <= 32 for batch in batches)
        assert [payload["block_id"] for batch in batches for _, payload in batch] == [str(index) for index in range(65)]
        assert guard.await_count == len(batches)
    finally:
        await buffer.close()


@pytest.mark.asyncio
async def test_guard_failure_prevents_persistence_and_does_not_hang():
    repository = SimpleNamespace(append_delivery_batch=AsyncMock())
    guard = AsyncMock(side_effect=PlatformError("CUSTOMER_SCOPE_REQUIRED", "授权已撤销", 403))
    buffer = EventBuffer(repository, SimpleNamespace(id="run", attempt=1), "worker", window=0.001)
    try:
        kind, payload = block_event()
        with pytest.raises(PlatformError) as caught:
            await asyncio.wait_for(buffer.emit(kind, payload, guard=guard, wait=True), 1)
        assert caught.value.code == "CUSTOMER_SCOPE_REQUIRED"
        with pytest.raises(PlatformError):
            await asyncio.wait_for(buffer.flush(), 1)
        repository.append_delivery_batch.assert_not_awaited()
    finally:
        await buffer.close()


@pytest.mark.asyncio
async def test_persistence_failure_is_not_reported_as_success():
    repository = SimpleNamespace(append_delivery_batch=AsyncMock(side_effect=RuntimeError("commit failed")))
    buffer = EventBuffer(repository, SimpleNamespace(id="run", attempt=1), "worker", window=0.001)
    try:
        kind, payload = block_event()
        with pytest.raises(RuntimeError, match="commit failed"):
            await asyncio.wait_for(buffer.emit(kind, payload, wait=True), 1)
    finally:
        await buffer.close()


@pytest.mark.asyncio
async def test_worker_flushes_buffered_progress_before_completion():
    persisted = []

    async def store(run_id, worker_id, attempt, events):
        persisted.extend(events)

    async def complete(*args):
        assert [payload["status"] for kind, payload in persisted if kind == "progress"] == ["running", "success"]

    class Executor:
        async def execute(self, payload, context):
            await publish_progress({"step": "只读查询", "step_id": "readonly", "status": "running"})
            await publish_progress({"step": "只读查询", "step_id": "readonly", "status": "success"})
            return {"blocks": [{"type": "text", "text": "合成结果"}]}

    repository = SimpleNamespace(append_delivery_batch=AsyncMock(side_effect=store), complete_run=AsyncMock(side_effect=complete),
                                 should_cancel_run=AsyncMock(return_value=False), fail_run=AsyncMock())
    registry = CapabilityRegistry()
    registry.register("analytics.query", Executor())
    run = SimpleNamespace(id="run", session_id="session", owner_id="owner", attempt=1,
                          capability_id="analytics.query", input_json={}, mode="analytics")
    await RunWorker(repository, registry, Settings(PROGRESSIVE_DELIVERY_ENABLED=True))._execute_run(run)
    repository.complete_run.assert_awaited_once()
    repository.fail_run.assert_not_awaited()
