import logging
import math
import re
import sys
import traceback
from collections.abc import Iterator
from contextlib import contextmanager
from typing import Any

import structlog

from zhanggui.core.config import Settings


OBSERVATION_FIELDS = frozenset({
    "event", "timestamp", "level", "logger", "service", "environment", "request_id",
    "run_id", "session_id", "attempt", "worker_id", "execution_id", "span_id",
    "parent_span_id", "capability_id", "step_id", "step", "status", "status_code",
    "method", "route", "duration_ms", "error_code", "exception", "exception_type",
    "model", "response_model", "provider", "prompt_version", "model_calls",
    "input_tokens", "output_tokens", "total_tokens", "usage_reported", "usage_calls",
    "missing_usage_calls", "item_count", "candidate_count", "selected_count",
    "context_chars", "result_rows", "truncated", "fallback", "reason", "revision_id",
    "batch_size", "retry_count", "outcome",
    "column_count", "metric_count", "value_count",
    "queue_wait_ms", "authorization_ms", "metadata_ms", "embedding_ms", "milvus_ms", "elasticsearch_ms",
    "rerank_ms", "llm_ttft_ms", "llm_total_ms", "sql_validation_ms", "sql_execution_ms", "persistence_ms",
    "sse_delivery_ms", "frontend_render_ms", "total_ms", "knowledge_preparation_ms",
})
_SENSITIVE = re.compile(
    r"(?i)(bearer\s+\S+|basic\s+\S+|(?:sk|sf)-[a-z0-9_-]{12,}"
    r"|[a-z][a-z0-9+.-]*://[^\s/@]+:[^\s/@]+@"
    r"|(?:api[_-]?key|token|password|secret|authorization)\s*[=:]\s*[^\s&,;]+)"
)
_CODE = re.compile(r"^[A-Z][A-Z0-9_]{0,95}$")
_EVENT_NAME = re.compile(r"^[a-z][a-z0-9_.]{0,127}$")


def safe_error_code(error: BaseException) -> str | None:
    code = getattr(error, "code", None)
    return code if isinstance(code, str) and _CODE.fullmatch(code) else None


def _exception_details(exc_info: Any, *, depth: int = 0) -> dict[str, Any] | None:
    if exc_info is True:
        exc_info = sys.exc_info()
    if isinstance(exc_info, BaseException):
        error = exc_info
        frames = error.__traceback__
    elif isinstance(exc_info, tuple) and len(exc_info) == 3:
        error, frames = exc_info[1], exc_info[2]
    else:
        return None
    if error is None:
        return None
    details: dict[str, Any] = {
        "type": type(error).__name__,
        "frames": [
            {"file": frame.filename, "line": frame.lineno, "function": frame.name}
            for frame in traceback.extract_tb(frames)[-16:]
        ],
    }
    if code := safe_error_code(error):
        details["code"] = code
    causes: list[dict[str, Any]] = []
    cause = error.__cause__ or error.__context__
    seen = {id(error)}
    while cause is not None and id(cause) not in seen and len(causes) < 8:
        seen.add(id(cause))
        causes.append({
            "type": type(cause).__name__,
            "frames": [
                {"file": frame.filename, "line": frame.lineno, "function": frame.name}
                for frame in traceback.extract_tb(cause.__traceback__)[-8:]
            ],
        })
        cause = cause.__cause__ or cause.__context__
    if causes:
        details["causes"] = causes
    if isinstance(error, BaseExceptionGroup):
        children = error.exceptions
        if depth < 3:
            details["children"] = [_exception_details(child, depth=depth + 1) for child in children[:4]]
            if len(children) > 4:
                details["omitted_children"] = len(children) - 4
        else:
            details["omitted_children"] = len(children)
    return details


def sanitize_event(event: dict[str, Any]) -> dict[str, Any]:
    result: dict[str, Any] = {}
    for key, value in event.items():
        if key not in OBSERVATION_FIELDS:
            continue
        if isinstance(value, str):
            result[key] = _SENSITIVE.sub("[REDACTED]", value)[:1024]
        elif value is None or isinstance(value, (bool, int, float)):
            result[key] = None if isinstance(value, float) and not math.isfinite(value) else value
    name = result.get("event")
    if not isinstance(name, str) or not _EVENT_NAME.fullmatch(name):
        result["event"] = "application.message" if str(result.get("logger", "")).startswith("zhanggui") else "dependency.message"
    return result


def _sanitize(wrapped_logger: Any, method_name: str, event: dict[str, Any]) -> dict[str, Any]:
    exception = _exception_details(event.get("exc_info"))
    result = sanitize_event(event)
    if exception is not None:
        result["exception"] = exception
    return result


@contextmanager
def log_context(**values: Any) -> Iterator[None]:
    with structlog.contextvars.bound_contextvars(**values):
        yield


def configure_logging(settings: Settings, service: str) -> None:
    def add_process(wrapped_logger: Any, method_name: str, event: dict[str, Any]) -> dict[str, Any]:
        event["service"] = service
        event["environment"] = settings.environment
        return event

    shared = [
        structlog.contextvars.merge_contextvars,
        structlog.stdlib.add_log_level,
        structlog.stdlib.add_logger_name,
        structlog.processors.TimeStamper(fmt="iso", utc=True),
        add_process,
    ]
    renderer = (
        structlog.processors.JSONRenderer(ensure_ascii=False)
        if settings.log_format == "json"
        else structlog.dev.ConsoleRenderer(colors=False)
    )
    formatter = structlog.stdlib.ProcessorFormatter(
        foreign_pre_chain=[structlog.stdlib.ExtraAdder(allow=OBSERVATION_FIELDS), *shared],
        processors=[
            structlog.stdlib.ProcessorFormatter.remove_processors_meta,
            _sanitize,
            renderer,
        ],
    )
    handler = logging.StreamHandler(sys.stdout)
    handler.setFormatter(formatter)
    logging.basicConfig(level=settings.log_level, handlers=[handler], force=True)
    structlog.configure(
        processors=[
            structlog.stdlib.filter_by_level,
            *shared,
            structlog.stdlib.PositionalArgumentsFormatter(),
            structlog.stdlib.ProcessorFormatter.wrap_for_formatter,
        ],
        logger_factory=structlog.stdlib.LoggerFactory(),
        wrapper_class=structlog.stdlib.BoundLogger,
        cache_logger_on_first_use=False,
    )
    for name in ("uvicorn", "uvicorn.error"):
        logger = logging.getLogger(name)
        logger.handlers.clear()
        logger.propagate = True
    logging.getLogger("uvicorn.access").disabled = True
    for name in ("httpx", "httpcore", "openai", "pymilvus", "langsmith"):
        logging.getLogger(name).setLevel(logging.WARNING)
