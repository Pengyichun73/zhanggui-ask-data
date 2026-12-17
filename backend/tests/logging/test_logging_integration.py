from contextlib import asynccontextmanager
from datetime import timedelta
from types import SimpleNamespace
from unittest.mock import AsyncMock, Mock

import httpx
import pytest
from langchain_core.language_models.fake_chat_models import GenericFakeChatModel
from langchain_core.messages import AIMessage, AIMessageChunk
from langchain_core.outputs import ChatGenerationChunk

from zhanggui.analytics.capability import AnalyticsExecutor
from zhanggui.analytics.providers import SiliconFlowEmbeddings, SiliconFlowReranker
from zhanggui.analytics.state import DataAgentContext
from zhanggui.capabilities.registry import CapabilityRegistry
from zhanggui.core.errors import PlatformError
from zhanggui.knowledge.capability import KnowledgeExecutor
from zhanggui.orchestration.harness import execute_capability
from zhanggui.storage.models import PlatformRunEvent, utc_now_naive
from zhanggui.storage.repository import PlatformRepository
from zhanggui.workers.runner import RunWorker, WorkerRunContext


class MemorySession:
    def __init__(self, results=()):
        self.scalar = AsyncMock(side_effect=list(results))
        self.added = []

    async def __aenter__(self):
        return self

    async def __aexit__(self, *args):
        return False

    def begin(self):
        return self

    def add(self, value):
        self.added.append(value)


def platform_run(**overrides):
    values = dict(
        id="run-1", session_id="session-1", owner_id="owner-1", attempt=1,
        capability_id="analytics.query", mode="analytics", status="running",
        input_json={"query": "synthetic-private-query"}, last_event_sequence=0,
        lease_owner="worker-1", lease_expires_at=utc_now_naive() + timedelta(seconds=60),
    )
    values.update(overrides)
    return SimpleNamespace(**values)


@pytest.mark.asyncio
async def test_progress_event_is_owned_ordered_and_contains_no_payload():
    run = platform_run()
    session = MemorySession(["session-1", object(), run, "session-1", object(), run])
    repository = PlatformRepository(lambda: session, 60)
    for status in ("running", "success"):
        await repository.append_progress("run-1", "worker-1", 1, {
            "step": "步骤", "step_id": "step", "status": status, "query": "private",
        })
    assert [event.sequence for event in session.added] == [1, 2]
    assert all(event.step_id == "step" and event.event_type == "progress" for event in session.added)
    assert session.added[1].payload_json == {"step": "步骤", "status": "success"}
    statement = session.scalar.call_args_list[2].args[0]
    assert "platform_runs.lease_owner" in str(statement) and "platform_runs.attempt" in str(statement)
    assert "worker-1" in statement.compile().params.values()


@pytest.mark.asyncio
@pytest.mark.parametrize("missing", [True, False])
async def test_lost_or_expired_lease_cannot_append_progress(missing):
    run = None if missing else platform_run(lease_expires_at=utc_now_naive() - timedelta(seconds=1))
    session = MemorySession(["session-1", object(), run])
    with pytest.raises(PlatformError) as caught:
        await PlatformRepository(lambda: session, 60).append_progress("run-1", "worker-1", 1, {
            "step": "步骤", "step_id": "step", "status": "success",
        })
    assert caught.value.code == "WORKER_LEASE_LOST"
    assert session.added == []


@pytest.mark.asyncio
async def test_cancelling_run_does_not_accept_new_progress():
    run = platform_run(status="cancelling")
    session = MemorySession(["session-1", object(), run])
    await PlatformRepository(lambda: session, 60).append_progress("run-1", "worker-1", 1, {
        "step": "步骤", "step_id": "step", "status": "success",
    })
    assert session.added == []


@pytest.mark.asyncio
@pytest.mark.parametrize("fails", [False, True])
async def test_real_analytics_graph_worker_and_progress_bridge(recorded_logs, logging_settings, fails):
    model = GenericFakeChatModel(messages=iter([
        AIMessage(content=content, usage_metadata={"input_tokens": 4, "output_tokens": 1, "total_tokens": 5})
        for content in ['["字段"]', "SELECT amount FROM orders", "SELECT SUM(orders.amount) FROM orders"]
    ]))
    if fails:
        async def fail_model(*args, **kwargs):
            raise RuntimeError("synthetic-private-provider-error")
        model = SimpleNamespace(ainvoke=fail_model)
    context = DataAgentContext(
        llm=model,
        embeddings=SimpleNamespace(embed=AsyncMock(return_value=[[1.0]])), reranker=None,
        vectors=SimpleNamespace(search=lambda kind, vector, limit: [{"business_id": "column-1"}] if kind == "column" else []),
        values=SimpleNamespace(search=AsyncMock(return_value=[])),
        meta=SimpleNamespace(
            get_column=AsyncMock(return_value=SimpleNamespace(
                table_id="table-1", name="amount", type="DECIMAL", role="metric", description="金额", alias=[], examples=[],
            )),
            get_table=AsyncMock(return_value=SimpleNamespace(name="orders", role="fact", description="订单")),
            list_key_columns=AsyncMock(return_value=[]),
        ),
        warehouse=SimpleNamespace(
            today=AsyncMock(return_value={"date": "2026-12-03"}), dialect_info=AsyncMock(return_value={"dialect": "mysql"}),
            explain=AsyncMock(), execute_readonly=AsyncMock(return_value=([{"amount": 1}], False)),
        ),
    )

    @asynccontextmanager
    async def dependencies():
        yield context

    executor = AnalyticsExecutor(logging_settings, {"meta": object(), "dw": object()})
    executor._dependencies = dependencies
    run = platform_run()
    session = MemorySession()
    progress_repository = PlatformRepository(lambda: session, 60)
    progress_repository._owned_run = AsyncMock(return_value=run)
    repository = SimpleNamespace(
        append_progress=progress_repository.append_progress,
        should_cancel_run=AsyncMock(return_value=False), complete_run=AsyncMock(), fail_run=AsyncMock(),
    )
    registry = CapabilityRegistry()
    registry.register("analytics.query", executor)
    await RunWorker(repository, registry, logging_settings)._execute_run(run)
    records = recorded_logs.records()
    events = [event for event in session.added if isinstance(event, PlatformRunEvent)]
    assert events and [event.sequence for event in events] == list(range(1, len(events) + 1))
    assert "synthetic-private" not in recorded_logs.text() and "SELECT amount" not in recorded_logs.text()
    if fails:
        repository.complete_run.assert_not_awaited()
        repository.fail_run.assert_awaited_once()
        assert [event.payload_json["status"] for event in events if event.step_id == "extract_keywords"] == ["running", "error"]
        assert not any(record["event"] == "run.completed" for record in records)
    else:
        repository.complete_run.assert_awaited_once()
        repository.fail_run.assert_not_awaited()
        summary = next(record for record in records if record["event"] == "ai.execution.summary")
        assert summary["model_calls"] == 3 and summary["total_tokens"] == 15
        assert {event.step_id for event in events} >= {"extract_keywords", "generate_sql", "validate_sql", "execute_sql"}
        assert all(record.get("run_id") == "run-1" for record in records if record["event"].startswith("ai."))


class UsageStreamingChatModel(GenericFakeChatModel):
    def _stream(self, messages, stop=None, run_manager=None, **kwargs):
        message = self._generate(messages, stop, run_manager, **kwargs).generations[0].message
        yield ChatGenerationChunk(message=AIMessageChunk(content=message.content))
        yield ChatGenerationChunk(message=AIMessageChunk(content="", usage_metadata=message.usage_metadata, chunk_position="last"))


@pytest.mark.asyncio
@pytest.mark.parametrize("streaming", [False, True])
@pytest.mark.parametrize("reports_usage", [False, True])
async def test_knowledge_executor_uses_shared_model_observation(recorded_logs, logging_settings, monkeypatch, streaming, reports_usage):
    from zhanggui.knowledge.repository import KnowledgeChunk
    chunk = KnowledgeChunk(
        content="synthetic-private-document " * 3, score=0.9, title="合成资料", chunk_id="chunk-1",
        item_name="item", parent_title="", document_id="", revision_id="", evidence_excerpt="", page_start=1, page_end=1,
    )
    store = SimpleNamespace(has_collection=Mock(return_value=True), search=Mock(return_value=[chunk]), close=Mock())
    monkeypatch.setattr("zhanggui.knowledge.capability.KnowledgeVectorStore", Mock(return_value=store))
    model = UsageStreamingChatModel(messages=iter([AIMessage(
        content="synthetic-private-answer [1]", usage_metadata={"input_tokens": 7, "output_tokens": 3, "total_tokens": 10} if reports_usage else None,
    )]))
    monkeypatch.setattr("zhanggui.knowledge.capability._build_llm", Mock(return_value=model))
    executor = KnowledgeExecutor(logging_settings.model_copy(update={"knowledge_model_streaming_enabled": streaming,
        "knowledge_governance_read_enabled": False}))
    executor._embed = AsyncMock(return_value=[1.0])
    context = WorkerRunContext("run-1", "session-1", "owner-1", 1, "worker-1")
    result = await execute_capability(executor, {"query": "synthetic-private-query"}, context, logging_settings, AsyncMock())
    assert result["blocks"][0]["text"] == "synthetic-private-answer [1]"
    summary = next(record for record in recorded_logs.records() if record["event"] == "ai.execution.summary")
    assert summary["model_calls"] == 1
    assert summary["total_tokens"] == (10 if reports_usage else None)
    assert "synthetic-private" not in recorded_logs.text()


@pytest.mark.asyncio
@pytest.mark.parametrize("operation", ["embedding", "rerank"])
@pytest.mark.parametrize("response_kind", ["valid", "http_error", "invalid_body", "timeout"])
async def test_paid_inference_is_offline_and_observed(recorded_logs, logging_settings, monkeypatch, operation, response_kind):
    original_client = httpx.AsyncClient

    def handler(request):
        assert request.headers["authorization"] == "Bearer synthetic-provider-key"
        if response_kind == "timeout":
            raise httpx.ConnectTimeout("synthetic-private-timeout", request=request)
        if response_kind == "http_error":
            return httpx.Response(503, json={"error": "synthetic-private-error"})
        if response_kind == "invalid_body":
            return httpx.Response(200, json={"private": "synthetic-private-response"})
        if operation == "embedding":
            return httpx.Response(200, json={"data": [
                {"index": 0, "embedding": [1.0, 0.0]}, {"index": 1, "embedding": [0.0, 1.0]},
            ]})
        return httpx.Response(200, json={"results": [
            {"index": 0, "relevance_score": 0.9}, {"index": 1, "relevance_score": 0.5},
        ]})

    def offline_client(*args, **kwargs):
        return original_client(*args, transport=httpx.MockTransport(handler), **kwargs)

    monkeypatch.setattr("zhanggui.analytics.providers.httpx.AsyncClient", offline_client)
    settings = logging_settings.model_copy(update={
        "embedding_dimensions": 2, "embedding_batch_size": 2,
        "embedding_base_url": "https://offline.invalid/v1", "rerank_base_url": "https://offline.invalid/v1",
    })
    if operation == "embedding":
        call = SiliconFlowEmbeddings(settings).embed(["synthetic-private-one", "synthetic-private-two"])
    else:
        call = SiliconFlowReranker(settings).rerank("synthetic-private-query", ["synthetic-private-one", "synthetic-private-two"], 2)
    if response_kind == "valid":
        assert len(await call) == 2
    else:
        with pytest.raises(PlatformError):
            await call
    events = [record for record in recorded_logs.records() if record["event"].startswith("ai." + operation)]
    assert [event["event"] for event in events] == ["ai." + operation + ".started", "ai." + operation + (".completed" if response_kind == "valid" else ".failed")]
    if response_kind == "timeout":
        assert "status_code" not in events[-1]
    else:
        assert events[-1]["status_code"] == (503 if response_kind == "http_error" else 200)
    assert "synthetic-private" not in recorded_logs.text() and "synthetic-provider-key" not in recorded_logs.text()
