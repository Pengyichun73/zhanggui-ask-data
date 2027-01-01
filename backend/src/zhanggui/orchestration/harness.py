import asyncio
import logging
import re
import time
import uuid
from collections.abc import Awaitable, Callable, Iterator, Sequence
from contextlib import ExitStack, contextmanager
from contextvars import ContextVar
from dataclasses import dataclass, field
from typing import Any

from langchain_core.callbacks import AsyncCallbackHandler
from langchain_core.messages.utils import count_tokens_approximately
from langchain_core.outputs import LLMResult
from langchain_core.runnables import RunnableConfig
from langsmith import Client, tracing_context

from zhanggui.core.config import Settings
from zhanggui.core.errors import PlatformError
from zhanggui.core.logging import log_context, safe_error_code
from zhanggui.orchestration.decision import FALLBACK_REASONS, decision_summary


logger = logging.getLogger(__name__)
ProgressSink = Callable[[dict[str, Any]], Awaitable[None]]
_execution: ContextVar["ExecutionState | None"] = ContextVar("zhanggui_execution", default=None)
_TRACE_NAME = re.compile(r"^[A-Za-z_][A-Za-z0-9_.:-]{0,95}$")


def _trace_metadata(metadata: dict[str, Any]) -> dict[str, Any]:
    return {
        key: value for key, value in metadata.items()
        if key in {"platform_run_id", "attempt", "prompt_version", "langgraph_node"}
        and isinstance(value, (str, int))
    }


def _sanitize_trace_runs(runs: Sequence[dict[str, Any]]) -> Sequence[dict[str, Any]]:
    sanitized = []
    for run in runs:
        safe = {key: value for key, value in run.items() if key in {
            "id", "run_type", "start_time", "end_time", "parent_run_id", "trace_id",
            "dotted_order", "session_id", "session_name", "first_token_time",
        }}
        if "name" in run:
            name = run["name"]
            safe["name"] = name if isinstance(name, str) and _TRACE_NAME.fullmatch(name) else "agent_step"
        if run.get("error"):
            safe["error"] = "execution_failed"
        safe["inputs"] = {}
        safe["outputs"] = {}
        extra = run.get("extra") or {}
        metadata = extra.get("metadata", {}) if isinstance(extra, dict) else {}
        safe["extra"] = {"metadata": _trace_metadata(metadata) if isinstance(metadata, dict) else {}}
        sanitized.append(safe)
    return sanitized


def _token_count(value: Any) -> int | None:
    return value if isinstance(value, int) and not isinstance(value, bool) and value >= 0 else None


@contextmanager
def _safe_tracing_scope(client: Any, project_name: str) -> Iterator[None]:
    stack = ExitStack()
    try:
        try:
            stack.enter_context(tracing_context(
                enabled=client is not None, client=client,
                project_name=project_name if client is not None else None,
            ))
        except Exception as error:
            logger.warning("ai.tracing.context_failed", extra={"exception_type": type(error).__name__})
            stack.enter_context(tracing_context(enabled=False))
        yield
    finally:
        try:
            stack.close()
        except Exception as error:
            logger.warning("ai.tracing.context_close_failed", extra={"exception_type": type(error).__name__})


def _usage(response: LLMResult) -> tuple[dict[str, int | None], str | None]:
    usage: dict[str, Any] = {}
    complete = bool(response.generations)
    response_model = None
    for generations in response.generations:
        if not generations:
            complete = False
            continue
        message = getattr(generations[0], "message", None)
        metadata = getattr(message, "response_metadata", {}) or {}
        if isinstance(metadata, dict):
            model = metadata.get("model_name") or metadata.get("model")
            if isinstance(model, str):
                response_model = model
        reported = getattr(message, "usage_metadata", None)
        reported = reported if isinstance(reported, dict) else {}
        values = {key: _token_count(reported.get(key)) for key in ("input_tokens", "output_tokens", "total_tokens")}
        if values["total_tokens"] is None and values["input_tokens"] is not None and values["output_tokens"] is not None:
            values["total_tokens"] = values["input_tokens"] + values["output_tokens"]
        if values["total_tokens"] is None:
            complete = False
        for key, count in values.items():
            if count is not None:
                usage[key] = usage.get(key, 0) + count
    if not complete:
        # 零散的多条上报不能拼成一次完整调用，优先采用提供方的整次汇总。
        usage = {}
    if not usage and isinstance(response.llm_output, dict):
        raw = response.llm_output.get("token_usage") or response.llm_output.get("usage") or {}
        if isinstance(raw, dict):
            usage = {
                "input_tokens": raw.get("prompt_tokens", raw.get("input_tokens")),
                "output_tokens": raw.get("completion_tokens", raw.get("output_tokens")),
                "total_tokens": raw.get("total_tokens"),
            }
        model = response.llm_output.get("model_name") or response.llm_output.get("model")
        if isinstance(model, str):
            response_model = model
    counts = {key: _token_count(usage.get(key)) for key in ("input_tokens", "output_tokens", "total_tokens")}
    if counts["total_tokens"] is None and counts["input_tokens"] is not None and counts["output_tokens"] is not None:
        counts["total_tokens"] = counts["input_tokens"] + counts["output_tokens"]
    return counts, response_model


@dataclass
class ExecutionState:
    settings: Settings
    context: Any
    progress_sink: ProgressSink
    model_calls: int = 0
    usage_calls: int = 0
    reserved_tokens: int = 0
    tokens: dict[str, int | None] = field(default_factory=lambda: {
        "input_tokens": None, "output_tokens": None, "total_tokens": None,
    })
    active_steps: dict[str, tuple[float, str]] = field(default_factory=dict)
    callback: Any = None
    knowledge_ttft_ms: float | None = None
    fallback_codes: list[str] = field(default_factory=list)


def record_knowledge_first_text(duration_ms: float) -> None:
    state = _execution.get()
    if state is not None and state.knowledge_ttft_ms is None:
        state.knowledge_ttft_ms = round(duration_ms, 2)


def record_knowledge_fallback(code: str) -> None:
    state = _execution.get()
    if state is not None and code in FALLBACK_REASONS and code not in state.fallback_codes:
        state.fallback_codes.append(code)


@dataclass
class _ModelCall:
    started: float
    fields: dict[str, Any]
    reservation: int
    ttft_ms: float | None = None


class ModelObservationCallback(AsyncCallbackHandler):
    raise_error = True

    def __init__(self, state: ExecutionState) -> None:
        self.state = state
        self.active: dict[uuid.UUID, _ModelCall] = {}

    async def on_chat_model_start(
        self, serialized: dict[str, Any], messages: list[Any], *, run_id: uuid.UUID,
        parent_run_id: uuid.UUID | None = None, metadata: dict[str, Any] | None = None, **kwargs: Any,
    ) -> None:
        self._start(run_id, parent_run_id, metadata, messages, kwargs)

    async def on_llm_start(
        self, serialized: dict[str, Any], prompts: list[str], *, run_id: uuid.UUID,
        parent_run_id: uuid.UUID | None = None, metadata: dict[str, Any] | None = None, **kwargs: Any,
    ) -> None:
        self._start(run_id, parent_run_id, metadata, [[prompt] for prompt in prompts], kwargs)

    def _start(
        self, run_id: uuid.UUID, parent_run_id: uuid.UUID | None, metadata: dict[str, Any] | None,
        batches: list[Any], kwargs: dict[str, Any],
    ) -> None:
        settings = self.state.settings
        if settings.ai_max_model_calls and self.state.model_calls >= settings.ai_max_model_calls:
            raise PlatformError("AI_MODEL_CALL_LIMIT", "本次任务已达到模型调用次数上限。", 422)
        # 只在当前执行内预留，不把估算计入已报告用量。未配置输出上限时只估算输入。
        reservation = 0
        if settings.ai_max_total_tokens:
            params = kwargs.get("invocation_params") or {}
            max_output = next((n for key in ("max_completion_tokens", "max_output_tokens", "max_tokens")
                               if (n := _token_count(params.get(key))) is not None), 0)
            reservation = max_output * len(batches)
            try:
                reservation += sum(count_tokens_approximately(batch) for batch in batches)
            except (TypeError, ValueError, NotImplementedError):
                logger.info("ai.model.estimate_unavailable")
            committed = (self.state.tokens["total_tokens"] or 0) + self.state.reserved_tokens
            if committed >= settings.ai_max_total_tokens or committed + reservation > settings.ai_max_total_tokens:
                raise PlatformError("AI_TOKEN_LIMIT", "本次任务剩余 Token 预算不足。", 422)
            self.state.reserved_tokens += reservation
        self.state.model_calls += 1
        fields = {
            "span_id": str(run_id), "parent_span_id": str(parent_run_id) if parent_run_id else None,
            "step_id": (metadata or {}).get("langgraph_node"),
            "prompt_version": (metadata or {}).get("prompt_version"),
            "model": settings.llm_model, "provider": settings.llm_provider,
        }
        self.active[run_id] = _ModelCall(time.monotonic(), fields, reservation)
        logger.info("ai.model.started", extra=fields)

    async def on_llm_end(self, response: LLMResult, *, run_id: uuid.UUID, **kwargs: Any) -> None:
        observation = self.active.pop(run_id, None)
        if observation is None:
            return
        started, fields = observation.started, observation.fields
        counts, response_model = _usage(response)
        reported = counts["total_tokens"] is not None
        if reported:
            self.state.reserved_tokens -= observation.reservation
            self.state.usage_calls += 1
        for key, count in counts.items():
            if count is not None:
                self.state.tokens[key] = (self.state.tokens[key] or 0) + count
        logger.info("ai.model.completed", extra={
            **fields, **counts, "response_model": response_model, "usage_reported": reported,
            "duration_ms": round((time.monotonic() - started) * 1000, 2),
            "llm_total_ms": round((time.monotonic() - started) * 1000, 2),
            "llm_ttft_ms": observation.ttft_ms,
        })

    async def on_llm_new_token(
        self, token: str, chunk: Any, *, run_id: uuid.UUID, **kwargs: Any,
    ) -> None:
        observation = self.active.get(run_id)
        if observation is not None and observation.ttft_ms is None:
            observation.ttft_ms = round((time.monotonic() - observation.started) * 1000, 2)

    async def on_llm_error(self, error: BaseException, *, run_id: uuid.UUID, **kwargs: Any) -> None:
        observation = self.active.pop(run_id, None)
        if observation is not None:
            started, fields = observation.started, observation.fields
            self.state.reserved_tokens -= observation.reservation
            logger.warning("ai.model.failed", extra={
                **fields, "exception_type": type(error).__name__, "error_code": safe_error_code(error),
                "duration_ms": round((time.monotonic() - started) * 1000, 2),
            })


def invocation_config(*, version: str | None = None) -> RunnableConfig:
    state = _execution.get()
    metadata: dict[str, Any] = {}
    if version is not None:
        metadata["prompt_version"] = version
    config: RunnableConfig = {"metadata": metadata}
    if state is not None:
        metadata.update({"platform_run_id": state.context.run_id, "attempt": state.context.attempt})
        config["callbacks"] = [state.callback]
    return config


@contextmanager
def observation_span(event: str, **fields: Any) -> Iterator[dict[str, Any]]:
    started = time.monotonic()
    with log_context(span_id=str(uuid.uuid4())):
        logger.info(f"{event}.started", extra=fields)
        try:
            yield fields
        except BaseException as error:
            logger.warning(f"{event}.failed", extra={
                **fields, "exception_type": type(error).__name__, "error_code": safe_error_code(error),
                "duration_ms": round((time.monotonic() - started) * 1000, 2),
            })
            raise
        else:
            logger.info(f"{event}.completed", extra={
                **fields, "duration_ms": round((time.monotonic() - started) * 1000, 2),
            })


async def publish_progress(payload: dict[str, Any]) -> None:
    state = _execution.get()
    if state is None:
        return
    step = str(payload.get("step") or "执行中")[:96]
    step_id = str(payload.get("step_id") or step)[:96]
    status = payload.get("status")
    if not isinstance(status, str) or status not in {"running", "success", "error"}:
        return
    duration_ms = None
    if status == "running" and not payload.get("awaiting_input"):
        state.active_steps.setdefault(step_id, (time.monotonic(), step))
    elif previous := state.active_steps.pop(step_id, None):
        if not payload.get("awaiting_input"):
            step = previous[1]
        duration_ms = round((time.monotonic() - previous[0]) * 1000, 2)
    event = {"step": step, "step_id": step_id, "status": status}
    if duration_ms is not None:
        event["duration_ms"] = duration_ms
    logger.log(logging.WARNING if status == "error" else logging.INFO, "ai.step.progress", extra={
        **event, "duration_ms": duration_ms,
        **({"sql_validation_ms": duration_ms} if step_id == "validate_sql" and duration_ms is not None else {}),
    })
    try:
        await state.progress_sink(event)
    except PlatformError as error:
        if error.code == "WORKER_LEASE_LOST":
            raise
        logger.warning("ai.progress.unavailable", extra={"error_code": error.code})
    except Exception as error:
        logger.warning("ai.progress.unavailable", extra={"exception_type": type(error).__name__})


async def execute_capability(
    executor: Any, payload: dict[str, Any], context: Any, settings: Settings, progress_sink: ProgressSink,
) -> dict[str, Any]:
    state = ExecutionState(settings, context, progress_sink)
    state.callback = ModelObservationCallback(state)
    token = _execution.set(state)
    started = time.monotonic()
    outcome = "failed"
    client = None
    if settings.ai_tracing_enabled:
        try:
            client = Client(
                hide_inputs=True, hide_outputs=True, hide_metadata=_trace_metadata,
                omit_traced_runtime_info=True,
                process_buffered_run_ops=_sanitize_trace_runs, run_ops_buffer_size=1,
            )
        except Exception as error:
            logger.warning("ai.tracing.unavailable", extra={"exception_type": type(error).__name__})
    logger.info("ai.execution.started")
    deadline = asyncio.timeout(settings.ai_run_timeout_seconds or None)
    try:
        with _safe_tracing_scope(client, settings.ai_trace_project):
            async with deadline:
                result = await executor.execute(payload, context)
        if not isinstance(result, dict):
            raise PlatformError("INVALID_CAPABILITY_RESULT", "业务能力必须返回标准化对象。", 500)
        outcome = "awaiting_input" if result.get("status") == "awaiting_input" else "returned"
        metrics = {'execution_ms': round((time.monotonic() - started) * 1000, 2),
            'knowledge_ttft_ms': state.knowledge_ttft_ms, 'model_calls': state.model_calls,
            'usage_reported_calls': state.usage_calls, 'usage_complete': state.usage_calls == state.model_calls,
            **state.tokens, 'monetary_cost': None}
        return {**result, 'decision_summary': decision_summary(getattr(context, 'mode', None), result,
            metrics=metrics, fallback_codes=state.fallback_codes)}
    except TimeoutError as error:
        if deadline.expired():
            raise PlatformError("AI_RUN_TIMEOUT", "本次任务执行超时，已停止执行。", 504) from error
        raise
    except asyncio.CancelledError:
        outcome = "cancelled"
        raise
    finally:
        logger.info("ai.execution.summary", extra={
            "outcome": outcome, "model_calls": state.model_calls, **state.tokens,
            "usage_calls": state.usage_calls, "missing_usage_calls": state.model_calls - state.usage_calls,
            "duration_ms": round((time.monotonic() - started) * 1000, 2),
            "total_ms": round((time.monotonic() - started) * 1000, 2),
        })
        _execution.reset(token)
        if client is not None:
            try:
                await asyncio.to_thread(client.close, timeout=1.0)
            except Exception as error:
                logger.warning("ai.tracing.close_failed", extra={"exception_type": type(error).__name__})
