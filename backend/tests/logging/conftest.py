import io
import json
import logging
import sys

import httpx
import pytest
import requests
import structlog

from zhanggui.core.config import Settings
from zhanggui.core.logging import configure_logging


class LogCapture:
    def __init__(self, stream: io.StringIO) -> None:
        self.stream = stream

    def records(self) -> list[dict]:
        return [json.loads(line) for line in self.stream.getvalue().splitlines() if line.strip()]

    def text(self) -> str:
        return self.stream.getvalue()


@pytest.fixture(autouse=True)
def offline_logging_tests(monkeypatch):
    monkeypatch.setenv("LANGSMITH_TRACING", "false")
    monkeypatch.setenv("LANGCHAIN_TRACING_V2", "false")
    monkeypatch.setenv("AI_TRACING_ENABLED", "false")
    async_send = httpx.AsyncClient.send
    sync_send = httpx.Client.send

    async def guarded_async_send(client, *args, **kwargs):
        if not isinstance(client._transport, (httpx.ASGITransport, httpx.MockTransport)):
            raise AssertionError("日志专项测试禁止真实 HTTP 请求")
        return await async_send(client, *args, **kwargs)

    def guarded_sync_send(client, *args, **kwargs):
        if not isinstance(client._transport, httpx.MockTransport):
            raise AssertionError("日志专项测试禁止真实 HTTP 请求")
        return sync_send(client, *args, **kwargs)

    def forbidden_request(*args, **kwargs):
        raise AssertionError("日志专项测试禁止真实 requests 请求")

    monkeypatch.setattr(httpx.AsyncClient, "send", guarded_async_send)
    monkeypatch.setattr(httpx.Client, "send", guarded_sync_send)
    monkeypatch.setattr(requests.Session, "request", forbidden_request)


@pytest.fixture
def logging_settings():
    return Settings(
        APP_ENV="local", LOG_LEVEL="INFO", LOG_FORMAT="json", AI_TRACING_ENABLED=False,
        PLATFORM_DATABASE_URL=None, ANALYTICS_META_DATABASE_URL=None,
        ANALYTICS_DW_DATABASE_URL=None, CUSTOMER_DATABASE_URL=None,
        SILICONFLOW_API_KEY="synthetic-provider-key", LLM_MODEL="offline-model",
        LLM_API_KEY=None, LLM_BASE_URL=None,
        ANALYTICS_FAST_PATH_ENABLED=False, PROGRESSIVE_DELIVERY_ENABLED=False,
        AI_MAX_MODEL_CALLS=12, AI_MAX_TOTAL_TOKENS=0, AI_RUN_TIMEOUT_SECONDS=0,
    )


@pytest.fixture
def recorded_logs(monkeypatch, logging_settings):
    root = logging.getLogger()
    previous_handlers, previous_level = list(root.handlers), root.level
    previous_structlog = structlog.get_config()
    previous_context = structlog.contextvars.get_contextvars()
    names = ("uvicorn", "uvicorn.error", "uvicorn.access", "httpx", "httpcore", "openai", "pymilvus", "langsmith")
    previous_loggers = {
        name: (list(logging.getLogger(name).handlers), logging.getLogger(name).level,
               logging.getLogger(name).propagate, logging.getLogger(name).disabled)
        for name in names
    }
    stream = io.StringIO()
    monkeypatch.setattr(sys, "stdout", stream)
    structlog.contextvars.clear_contextvars()
    configure_logging(logging_settings, "logging-test")
    try:
        yield LogCapture(stream)
    finally:
        for handler in root.handlers:
            handler.close()
        root.handlers = previous_handlers
        root.setLevel(previous_level)
        structlog.configure(**previous_structlog)
        structlog.contextvars.clear_contextvars()
        structlog.contextvars.bind_contextvars(**previous_context)
        for name, (handlers, level, propagate, disabled) in previous_loggers.items():
            logger = logging.getLogger(name)
            logger.handlers = handlers
            logger.setLevel(level)
            logger.propagate, logger.disabled = propagate, disabled
