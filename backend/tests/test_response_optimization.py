import asyncio
import threading
from contextlib import asynccontextmanager
from types import SimpleNamespace
from unittest.mock import AsyncMock, patch

import pytest
from langgraph.checkpoint.memory import InMemorySaver

from zhanggui.analytics.indexing import _column_points, _metric_points
from zhanggui.analytics.repository import MetaCatalog
from zhanggui.analytics.es_repository import ValueIndex
from zhanggui.core.async_io import blocking_io
from zhanggui.capabilities.registry import CapabilityRegistry, RunMode
from zhanggui.core.config import Settings
from zhanggui.core.errors import PlatformError
from zhanggui.service.flow_executor import CustomerFlowExecutor
from zhanggui.storage.repository import PlatformRepository
from zhanggui.unified.contracts import request_hash
from zhanggui.workers.runner import RunWorker


class Session:
    def __init__(self, *values):
        self.scalar = AsyncMock(side_effect=values)

    async def __aenter__(self):
        return self

    async def __aexit__(self, *args):
        return False

    def begin(self):
        return self


@pytest.mark.asyncio
@pytest.mark.parametrize("mode", [RunMode.KNOWLEDGE, RunMode.ANALYTICS, RunMode.SERVICE])
async def test_all_modes_reject_changed_idempotent_query(mode):
    original = {"session_id": "session", "mode": mode.value, "query": "first"}
    prior = SimpleNamespace(session_id="session", input_json={"request_hash": request_hash("run.create", original)})
    repository = PlatformRepository(lambda: Session(SimpleNamespace(id="session"), prior), 60)
    with pytest.raises(PlatformError) as caught:
        await repository.create_run(owner_id="owner", session_id="session", mode=mode,
                                    capability_id=mode.value, input_value={"query": "different"}, idempotency_key="same")
    assert caught.value.code == "IDEMPOTENCY_CONFLICT"


@pytest.mark.asyncio
async def test_action_replay_rejects_different_action():
    prior = SimpleNamespace(session_id="session", input_json={"request_hash": request_hash(
        "action.submit", {"session_id": "session", "action_id": "first", "service_version": 2},
    )})
    repository = PlatformRepository(lambda: Session(SimpleNamespace(id="session"), prior), 60)
    with pytest.raises(PlatformError) as caught:
        await repository.create_action_run(owner_id="owner", session_id="session", action_id="other",
                                           service_version=2, idempotency_key="same")
    assert caught.value.code == "IDEMPOTENCY_CONFLICT"


@pytest.mark.asyncio
async def test_input_replay_rejects_changed_answer():
    original = {"session_id": "session", "interaction_id": "choice", "interaction_version": 1,
                "text": "first", "case_id": None, "expected_case_version": None}
    prior = SimpleNamespace(session_id="session", input_json={"request_hash": request_hash("input.submit", original)})
    repository = PlatformRepository(lambda: Session(SimpleNamespace(id="session"), prior), 60)
    with pytest.raises(PlatformError) as caught:
        await repository.create_input_run(owner_id="owner", session_id="session", interaction_id="choice",
                                          interaction_version=1, text="other", idempotency_key="same")
    assert caught.value.code == "IDEMPOTENCY_CONFLICT"


@pytest.mark.parametrize("build", [_column_points, _metric_points])
def test_indexing_rejects_json_text_instead_of_array(build):
    item = SimpleNamespace(id="example", name="地区", description="区域", alias='["地区","区域"]')
    with pytest.raises(PlatformError) as caught:
        build(item)
    assert caught.value.code == "METADATA_INVALID"


@pytest.mark.asyncio
async def test_metadata_cache_coalesces_concurrent_reads():
    @asynccontextmanager
    async def sessions():
        yield object()

    repository = SimpleNamespace(list_tables=AsyncMock(return_value=[]), list_columns=AsyncMock(return_value=[]),
                                 list_metrics=AsyncMock(return_value=[]))
    with patch("zhanggui.analytics.repository.MetaRepository", return_value=repository):
        catalog = MetaCatalog(sessions)
        snapshots = await asyncio.gather(*(catalog.get() for _ in range(4)))
    assert all(value is snapshots[0] for value in snapshots)
    repository.list_tables.assert_awaited_once()
    repository.list_columns.assert_awaited_once()
    repository.list_metrics.assert_awaited_once()


@pytest.mark.asyncio
@pytest.mark.parametrize("index,analytics", [(0, True), (1, False), (2, False)])
async def test_worker_reserves_non_analytics_consumers(index, analytics):
    repository = SimpleNamespace(cancel_stale_run=AsyncMock(return_value=None),
                                 claim_next_run=AsyncMock(side_effect=asyncio.CancelledError))
    worker = RunWorker(repository, CapabilityRegistry(), Settings(APP_WORKER_CONCURRENCY=3))
    with pytest.raises(asyncio.CancelledError):
        await worker._run_loop(index)
    assert repository.claim_next_run.call_args.kwargs["analytics"] is analytics


@pytest.mark.asyncio
async def test_standalone_service_requires_explicit_customer_grant():
    @asynccontextmanager
    async def sessions():
        yield object()

    scopes = SimpleNamespace(grants=AsyncMock(return_value=[]))
    executor = CustomerFlowExecutor(Settings(), sessions, sessions, checkpointer=InMemorySaver())
    with patch("zhanggui.service.flow_executor.ScopeRepository", return_value=scopes), patch(
        "zhanggui.service.flow_executor.CustomerRepository",
    ) as customer:
        with pytest.raises(PlatformError) as caught:
            await executor.execute({"query": "查询订单详情"}, SimpleNamespace(session_id="session", owner_id="owner"))
    assert caught.value.code == "CUSTOMER_SCOPE_REQUIRED"
    customer.assert_not_called()


@pytest.mark.asyncio
async def test_standalone_service_collects_customer_without_default_fallback():
    @asynccontextmanager
    async def sessions():
        yield object()

    scopes = SimpleNamespace(grants=AsyncMock(return_value=[{"customer_id": "1001"}, {"customer_id": "1003"}]))
    executor = CustomerFlowExecutor(Settings(), sessions, sessions, checkpointer=InMemorySaver())
    with patch("zhanggui.service.flow_executor.ScopeRepository", return_value=scopes):
        result = await executor.execute({"query": "查询订单详情"}, SimpleNamespace(session_id="session", owner_id="owner"))
    assert result["status"] == "awaiting_input"
    assert result["pending_action"]["kind"] == "select_customer"
    assert {option["value"] for option in result["interaction"]["options"]} == {"1001", "1003"}


@pytest.mark.asyncio
async def test_metadata_failure_is_not_cached_and_expired_snapshot_is_reloaded():
    @asynccontextmanager
    async def sessions():
        yield object()

    repository = SimpleNamespace(list_tables=AsyncMock(side_effect=[RuntimeError("offline"), [], []]),
                                 list_columns=AsyncMock(return_value=[]), list_metrics=AsyncMock(return_value=[]))
    with patch("zhanggui.analytics.repository.MetaRepository", return_value=repository):
        catalog = MetaCatalog(sessions, ttl_seconds=0)
        with pytest.raises(RuntimeError):
            await catalog.get()
        first = await catalog.get()
        second = await catalog.get()
    assert first is not second
    assert repository.list_tables.await_count == 3


@pytest.mark.asyncio
async def test_metrics_cold_read_does_not_load_unrelated_schema():
    @asynccontextmanager
    async def sessions():
        yield object()

    repository = SimpleNamespace(list_tables=AsyncMock(), list_columns=AsyncMock(), list_metrics=AsyncMock(return_value=[]))
    with patch("zhanggui.analytics.repository.MetaRepository", return_value=repository):
        await MetaCatalog(sessions).get("metrics")
    repository.list_metrics.assert_awaited_once()
    repository.list_tables.assert_not_awaited()
    repository.list_columns.assert_not_awaited()


@pytest.mark.asyncio
@pytest.mark.parametrize("lane", [True, False])
async def test_queue_lane_is_applied_to_database_claim(lane):
    session = Session(None)
    repository = PlatformRepository(lambda: session, 60)
    assert await repository.claim_next_run("worker", analytics=lane) is None
    statement = session.scalar.call_args.args[0]
    assert "analytics.query" in statement.compile().params.values()
    sql = str(statement)
    assert ("platform_runs.capability_id =" if lane else "platform_runs.capability_id !=") in sql


@pytest.mark.asyncio
async def test_blocking_rpc_finishes_before_cancellation_releases_client():
    started, release = threading.Event(), threading.Event()

    def call():
        started.set()
        release.wait(2)

    task = asyncio.create_task(blocking_io(call))
    assert await asyncio.to_thread(started.wait, 1)
    task.cancel()
    await asyncio.sleep(0)
    assert not task.done()
    release.set()
    with pytest.raises(asyncio.CancelledError):
        await task


@pytest.mark.asyncio
async def test_es_bulk_errors_are_not_reported_as_success():
    index = ValueIndex(Settings())
    index._client = SimpleNamespace(
        indices=SimpleNamespace(exists=AsyncMock(return_value=True), refresh=AsyncMock()),
        delete_by_query=AsyncMock(), bulk=AsyncMock(return_value={"errors": True}), count=AsyncMock(),
    )
    with pytest.raises(PlatformError) as caught:
        await index.replace([{"id": "region.华东", "column_id": "region", "value": "华东"}])
    assert caught.value.code == "VALUE_INDEX_WRITE_FAILED"
    index._client.count.assert_not_awaited()
