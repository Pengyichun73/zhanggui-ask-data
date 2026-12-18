import asyncio
from contextlib import contextmanager
from types import SimpleNamespace
from unittest.mock import AsyncMock, Mock
import uuid

import pytest
from langchain_core.language_models.fake_chat_models import GenericFakeChatModel
from langchain_core.language_models.fake import FakeListLLM
from langchain_core.messages import AIMessage
from langchain_core.outputs import Generation, LLMResult
from langsmith.run_helpers import get_tracing_context

from zhanggui.core.errors import PlatformError
from zhanggui.core.logging import log_context
from zhanggui.orchestration import harness
from zhanggui.orchestration.harness import execute_capability, invocation_config, observation_span, publish_progress


def execution_context(run_id="run-1"):
    return SimpleNamespace(run_id=run_id, session_id="session-1", attempt=1, worker_id="worker-1")


def offline_model(count=1, usage=True):
    return GenericFakeChatModel(messages=iter([
        AIMessage(
            content="synthetic-private-answer",
            usage_metadata={"input_tokens": 7, "output_tokens": 3, "total_tokens": 10} if usage else None,
            response_metadata={"model_name": "offline-effective-model"},
        ) for index in range(count)
    ]))


async def execute_function(function, settings, sink=None, run_id="run-1"):
    with log_context(run_id=run_id, execution_id=str(uuid.uuid4())):
        return await execute_capability(
            SimpleNamespace(execute=function), {}, execution_context(run_id), settings,
            sink if sink is not None else AsyncMock(),
        )


@pytest.mark.asyncio
@pytest.mark.parametrize("usage", [True, False])
async def test_real_sdk_callbacks_record_usage_without_prompt_or_answer(recorded_logs, logging_settings, usage):
    model = offline_model(usage=usage)

    async def execute(payload, context):
        await model.ainvoke("synthetic-private-prompt", config=invocation_config(version="prompt-v1"))
        return {"blocks": []}

    await execute_function(execute, logging_settings)
    records = recorded_logs.records()
    completed = next(record for record in records if record["event"] == "ai.model.completed")
    summary = next(record for record in records if record["event"] == "ai.execution.summary")
    assert completed["response_model"] == "offline-effective-model"
    assert completed["prompt_version"] == "prompt-v1" and completed["duration_ms"] >= 0
    assert summary["model_calls"] == 1 and summary["outcome"] == "returned"
    assert summary["total_tokens"] == (10 if usage else None)
    assert summary["usage_calls"] == int(usage) and summary["missing_usage_calls"] == int(not usage)
    assert "synthetic-private" not in recorded_logs.text()
    assert "callbacks" not in invocation_config()


@pytest.mark.asyncio
async def test_streaming_first_token_records_ttft_and_non_streaming_stays_null(recorded_logs, logging_settings):
    streaming_model = GenericFakeChatModel(messages=iter([AIMessage(content="synthetic-private-answer")]))

    async def stream_execute(payload, context):
        async for _ in streaming_model.astream("synthetic-private-prompt", config=invocation_config()):
            pass
        return {}

    await execute_function(stream_execute, logging_settings)
    completed = next(record for record in recorded_logs.records() if record["event"] == "ai.model.completed")
    assert isinstance(completed["llm_ttft_ms"], (int, float)) and completed["llm_ttft_ms"] >= 0
    assert completed["llm_ttft_ms"] <= completed["llm_total_ms"]

    recorded_logs.stream.seek(0)
    recorded_logs.stream.truncate(0)
    non_streaming_model = GenericFakeChatModel(messages=iter([AIMessage(content="synthetic-private-answer")]))

    async def invoke_execute(payload, context):
        await non_streaming_model.ainvoke("synthetic-private-prompt", config=invocation_config())
        return {}

    await execute_function(invoke_execute, logging_settings)
    completed = next(record for record in recorded_logs.records() if record["event"] == "ai.model.completed")
    assert completed["llm_ttft_ms"] is None and completed["llm_total_ms"] >= 0


@pytest.mark.asyncio
async def test_model_call_limit_prevents_second_provider_invocation(recorded_logs, logging_settings):
    model = offline_model(count=2)
    settings = logging_settings.model_copy(update={"ai_max_model_calls": 1})

    async def execute(payload, context):
        await model.ainvoke("first", config=invocation_config())
        await model.ainvoke("second", config=invocation_config())
        return {}

    with pytest.raises(PlatformError) as caught:
        await execute_function(execute, settings)
    assert caught.value.code == "AI_MODEL_CALL_LIMIT"
    assert len([record for record in recorded_logs.records() if record["event"] == "ai.model.completed"]) == 1
    assert next(model.messages).content == "synthetic-private-answer"


@pytest.mark.asyncio
async def test_reported_token_budget_stops_next_model_call(recorded_logs, logging_settings):
    model = offline_model(count=2)

    async def execute(payload, context):
        await model.ainvoke("first", config=invocation_config())
        await model.ainvoke("second", config=invocation_config())
        return {}

    with pytest.raises(PlatformError) as caught:
        await execute_function(execute, logging_settings.model_copy(update={"ai_max_total_tokens": 10}))
    assert caught.value.code == "AI_TOKEN_LIMIT"
    assert next(model.messages).content == "synthetic-private-answer"


@pytest.mark.asyncio
async def test_unknown_usage_does_not_invent_zero_or_exhaust_budget(recorded_logs, logging_settings):
    model = offline_model(count=2, usage=False)

    async def execute(payload, context):
        for index in range(2):
            await model.ainvoke("input", config=invocation_config())
        return {}

    await execute_function(execute, logging_settings.model_copy(update={"ai_max_total_tokens": 1}))
    summary = [record for record in recorded_logs.records() if record["event"] == "ai.execution.summary"][0]
    assert summary["total_tokens"] is None and summary["missing_usage_calls"] == 2


@pytest.mark.asyncio
async def test_deadline_cancels_executor_and_clears_context(recorded_logs, logging_settings):
    stopped = asyncio.Event()

    async def execute(payload, context):
        try:
            await asyncio.Event().wait()
        finally:
            stopped.set()

    with pytest.raises(PlatformError) as caught:
        await execute_function(execute, logging_settings.model_copy(update={"ai_run_timeout_seconds": 0.01}))
    assert caught.value.code == "AI_RUN_TIMEOUT" and stopped.is_set()
    assert "callbacks" not in invocation_config()
    assert recorded_logs.records()[-1]["outcome"] == "failed"


@pytest.mark.asyncio
async def test_provider_timeout_is_not_misclassified_as_run_deadline(recorded_logs, logging_settings):
    original = TimeoutError("synthetic-provider-timeout")

    async def execute(payload, context):
        raise original

    with pytest.raises(TimeoutError) as caught:
        await execute_function(execute, logging_settings)
    assert caught.value is original


@pytest.mark.asyncio
async def test_parent_cancellation_is_not_converted_to_failure(recorded_logs, logging_settings):
    started = asyncio.Event()

    async def execute(payload, context):
        started.set()
        await asyncio.Event().wait()

    task = asyncio.create_task(execute_function(execute, logging_settings))
    await started.wait()
    task.cancel()
    with pytest.raises(asyncio.CancelledError):
        await task
    assert recorded_logs.records()[-1]["outcome"] == "cancelled"
    assert "callbacks" not in invocation_config()


@pytest.mark.asyncio
@pytest.mark.parametrize("result,expected", [({}, "returned"), ({"status": "awaiting_input"}, "awaiting_input"), ([], "failed")])
async def test_result_contract_and_summary_outcome(recorded_logs, logging_settings, result, expected):
    execute = AsyncMock(return_value=result)
    if expected == "failed":
        with pytest.raises(PlatformError) as caught:
            await execute_function(execute, logging_settings)
        assert caught.value.code == "INVALID_CAPABILITY_RESULT"
    else:
        returned = await execute_function(execute, logging_settings)
        assert {key: value for key, value in returned.items() if key != "decision_summary"} == result
        assert "decision_summary" in returned
    assert recorded_logs.records()[-1]["outcome"] == expected


@pytest.mark.asyncio
async def test_concurrent_runs_have_independent_budgets_and_metadata(recorded_logs, logging_settings):
    async def execute(payload, context):
        await offline_model().ainvoke("input", config=invocation_config())
        await asyncio.sleep(0)
        return {}

    await asyncio.gather(*[
        execute_function(execute, logging_settings.model_copy(update={"ai_max_model_calls": 1}), run_id=run_id)
        for run_id in ("run-a", "run-b")
    ])
    summaries = [record for record in recorded_logs.records() if record["event"] == "ai.execution.summary"]
    assert {record["run_id"] for record in summaries} == {"run-a", "run-b"}
    assert all(record["model_calls"] == 1 and record["total_tokens"] == 10 for record in summaries)


@pytest.mark.asyncio
@pytest.mark.parametrize("failure,propagates", [
    (RuntimeError("synthetic-private"), False),
    (PlatformError("DEPENDENCY_UNAVAILABLE", "unavailable", 503), False),
    (PlatformError("WORKER_LEASE_LOST", "lost", 409), True),
])
async def test_progress_failure_policy_and_lease_loss(recorded_logs, logging_settings, failure, propagates):
    sink = AsyncMock(side_effect=failure)

    async def execute(payload, context):
        await publish_progress({"step": "步骤", "step_id": "step", "status": "running", "query": "private"})
        return {}

    if propagates:
        with pytest.raises(PlatformError) as caught:
            await execute_function(execute, logging_settings, sink)
        assert caught.value.code == "WORKER_LEASE_LOST"
    else:
        returned = await execute_function(execute, logging_settings, sink)
        assert returned["decision_summary"]
        assert set(returned) == {"decision_summary"}
    assert set(sink.call_args.args[0]) == {"step", "step_id", "status"}
    assert "synthetic-private" not in recorded_logs.text()


@pytest.mark.asyncio
async def test_default_tracing_overrides_ambient_enabled_flag(recorded_logs, logging_settings, monkeypatch):
    monkeypatch.setenv("LANGSMITH_TRACING", "true")
    client_factory = Mock(side_effect=AssertionError("must not construct cloud client"))
    monkeypatch.setattr(harness, "Client", client_factory)

    async def execute(payload, context):
        assert get_tracing_context()["enabled"] is False
        return {}

    await execute_function(execute, logging_settings)
    client_factory.assert_not_called()


@pytest.mark.asyncio
async def test_optional_trace_initialization_failure_does_not_break_business(recorded_logs, logging_settings, monkeypatch):
    monkeypatch.setattr(harness, "Client", Mock(side_effect=RuntimeError("synthetic-private-key")))
    execute = AsyncMock(return_value={"blocks": []})
    returned = await execute_function(execute, logging_settings.model_copy(update={"ai_tracing_enabled": True}))
    assert returned["blocks"] == [] and "decision_summary" in returned
    assert "synthetic-private-key" not in recorded_logs.text()


@pytest.mark.asyncio
async def test_optional_trace_context_failure_falls_back_to_local_execution(recorded_logs, logging_settings, monkeypatch):
    client = SimpleNamespace(close=Mock())
    monkeypatch.setattr(harness, "Client", Mock(return_value=client))

    @contextmanager
    def broken_context(**kwargs):
        if kwargs["enabled"]:
            raise ValueError("synthetic-trace-address-conflict")
        yield

    monkeypatch.setattr(harness, "tracing_context", broken_context)
    execute = AsyncMock(return_value={})
    returned = await execute_function(execute, logging_settings.model_copy(update={"ai_tracing_enabled": True}))
    assert returned["decision_summary"] and set(returned) == {"decision_summary"}
    execute.assert_awaited_once()
    client.close.assert_called_once()


@pytest.mark.asyncio
async def test_trace_close_failure_does_not_replace_result(recorded_logs, logging_settings, monkeypatch):
    client = SimpleNamespace(close=Mock(side_effect=RuntimeError("synthetic-close-error")))
    monkeypatch.setattr(harness, "Client", Mock(return_value=client))
    returned = await execute_function(AsyncMock(return_value={}), logging_settings.model_copy(update={"ai_tracing_enabled": True}))
    assert returned["decision_summary"] and set(returned) == {"decision_summary"}
    client.close.assert_called_once_with(timeout=1.0)
    assert "synthetic-close-error" not in recorded_logs.text()


def test_cloud_run_filter_keeps_identity_without_private_fields():
    raw = {
        "id": "run", "trace_id": "trace", "dotted_order": "order", "name": "generated user query",
        "run_type": "llm", "inputs": {"prompt": "synthetic-private"}, "outputs": {"text": "synthetic-private"},
        "error": "synthetic-private-error", "serialized": {"key": "synthetic-private"},
        "attachments": {"file": "synthetic-private"}, "events": [{"body": "synthetic-private"}],
        "extra": {"metadata": {"platform_run_id": "run", "attempt": 1, "api_key": "synthetic-private"}},
    }
    filtered = harness._sanitize_trace_runs([raw])[0]
    assert filtered["id"] == "run" and filtered["trace_id"] == "trace"
    assert filtered["inputs"] == filtered["outputs"] == {}
    assert filtered["error"] == "execution_failed" and filtered["name"] == "agent_step"
    assert filtered["extra"]["metadata"] == {"platform_run_id": "run", "attempt": 1}
    assert "synthetic-private" not in str(filtered)


@pytest.mark.parametrize("usage,expected", [
    ({"prompt_tokens": 4, "completion_tokens": 2, "total_tokens": 6}, 6),
    ({"input_tokens": 4, "output_tokens": 2}, 6),
    ({"total_tokens": -1}, None), ({"total_tokens": True}, None), ({}, None),
])
def test_provider_usage_variants_do_not_invent_numbers(usage, expected):
    response = LLMResult(generations=[[Generation(text="synthetic-private")]], llm_output={"token_usage": usage})
    counts, model = harness._usage(response)
    assert counts["total_tokens"] == expected


@pytest.mark.asyncio
@pytest.mark.parametrize("status", [[], {}, None, "unexpected"])
async def test_malformed_progress_is_ignored(recorded_logs, logging_settings, status):
    sink = AsyncMock()

    async def execute(payload, context):
        await publish_progress({"step": "步骤", "status": status})
        return {}

    returned = await execute_function(execute, logging_settings, sink)
    assert returned["decision_summary"] and set(returned) == {"decision_summary"}
    sink.assert_not_awaited()


@pytest.mark.asyncio
async def test_optional_trace_exit_failure_does_not_replace_business_result(recorded_logs, logging_settings, monkeypatch):
    client = SimpleNamespace(close=Mock())
    monkeypatch.setattr(harness, "Client", Mock(return_value=client))

    @contextmanager
    def broken_exit(**kwargs):
        yield
        raise RuntimeError("synthetic-trace-exit-error")

    monkeypatch.setattr(harness, "tracing_context", broken_exit)
    returned = await execute_function(AsyncMock(return_value={}), logging_settings.model_copy(update={"ai_tracing_enabled": True}))
    assert returned["decision_summary"] and set(returned) == {"decision_summary"}


@pytest.mark.asyncio
async def test_zero_model_limit_disables_count_guard(recorded_logs, logging_settings):
    model = offline_model(count=2)

    async def execute(payload, context):
        for index in range(2):
            await model.ainvoke("input", config=invocation_config())
        return {}

    await execute_function(execute, logging_settings.model_copy(update={"ai_max_model_calls": 0}))
    summary = next(record for record in recorded_logs.records() if record["event"] == "ai.execution.summary")
    assert summary["model_calls"] == 2 and summary["total_tokens"] == 20


@pytest.mark.asyncio
async def test_real_sdk_model_failure_is_observed_without_error_text(recorded_logs, logging_settings):
    class FailingChatModel(GenericFakeChatModel):
        def _generate(self, messages, stop=None, run_manager=None, **kwargs):
            raise RuntimeError("synthetic-private-provider-error")

    model = FailingChatModel(messages=iter([]))

    async def execute(payload, context):
        await model.ainvoke("synthetic-private-input", config=invocation_config())
        return {}

    with pytest.raises(RuntimeError):
        await execute_function(execute, logging_settings)
    failure = next(record for record in recorded_logs.records() if record["event"] == "ai.model.failed")
    assert failure["exception_type"] == "RuntimeError" and failure["duration_ms"] >= 0
    assert recorded_logs.records()[-1]["missing_usage_calls"] == 1
    assert "synthetic-private" not in recorded_logs.text()


@pytest.mark.asyncio
async def test_non_chat_sdk_callback_is_supported(recorded_logs, logging_settings):
    model = FakeListLLM(responses=["synthetic-private-answer"])

    async def execute(payload, context):
        await model.ainvoke("synthetic-private-input", config=invocation_config())
        return {}

    await execute_function(execute, logging_settings)
    summary = next(record for record in recorded_logs.records() if record["event"] == "ai.execution.summary")
    assert summary["model_calls"] == 1 and summary["total_tokens"] is None
    assert "synthetic-private" not in recorded_logs.text()


@pytest.mark.asyncio
async def test_progress_duration_and_outside_context_noop(recorded_logs, logging_settings):
    sink = AsyncMock()
    await publish_progress({"step": "步骤", "status": "running"})

    async def execute(payload, context):
        await publish_progress({"step": "步骤", "step_id": "step", "status": "running"})
        await publish_progress({"step": "步骤", "step_id": "step", "status": "success"})
        return {}

    await execute_function(execute, logging_settings, sink)
    assert sink.await_count == 2
    progress = [record for record in recorded_logs.records() if record["event"] == "ai.step.progress"]
    assert progress[0]["duration_ms"] is None and progress[1]["duration_ms"] >= 0


def test_observation_span_restores_parent_after_failure(recorded_logs):
    import logging

    with log_context(span_id="parent"):
        with pytest.raises(RuntimeError):
            with observation_span("validation.operation", item_count=2):
                raise RuntimeError("synthetic-private-error")
        logging.getLogger("zhanggui.validation").info("validation.parent")
    records = recorded_logs.records()
    assert records[0]["span_id"] == records[1]["span_id"] != "parent"
    assert records[-1]["span_id"] == "parent"
    assert not any(record["event"] == "validation.operation.completed" for record in records)


@pytest.mark.asyncio
async def test_trace_exit_failure_preserves_original_business_error(recorded_logs, logging_settings, monkeypatch):
    client = SimpleNamespace(close=Mock())
    monkeypatch.setattr(harness, "Client", Mock(return_value=client))

    @contextmanager
    def broken_exit(**kwargs):
        yield
        raise RuntimeError("synthetic-close-error")

    monkeypatch.setattr(harness, "tracing_context", broken_exit)
    original = PlatformError("SYNTHETIC_BUSINESS_ERROR", "synthetic-private", 422)
    with pytest.raises(PlatformError) as caught:
        await execute_function(AsyncMock(side_effect=original), logging_settings.model_copy(update={"ai_tracing_enabled": True}))
    assert caught.value is original
