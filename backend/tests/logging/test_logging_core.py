import asyncio
import json
import logging
import re
import sys

import pytest
import structlog

from zhanggui.core.errors import PlatformError
from zhanggui.core.logging import configure_logging, log_context, sanitize_event, _exception_details


logger = logging.getLogger("zhanggui.validation")


@pytest.mark.parametrize("library", ["stdlib", "structlog"])
def test_json_log_keeps_context_and_utc_timestamp(recorded_logs, library):
    with log_context(run_id="run-1", attempt=2):
        if library == "stdlib":
            logger.info("validation.started", extra={"item_count": 3})
        else:
            structlog.get_logger("zhanggui.validation").info("validation.started", item_count=3)
    records = recorded_logs.records()
    assert len(records) == 1
    record = records[0]
    assert record["run_id"] == "run-1" and record["attempt"] == 2
    assert record["service"] == "logging-test" and record["environment"] == "local"
    assert record["logger"] == "zhanggui.validation" and record["level"] == "info"
    assert record["item_count"] == 3
    assert re.fullmatch(r"\d{4}-\d{2}-\d{2}T.*Z", record["timestamp"])


@pytest.mark.parametrize("secret", [
    "Bearer synthetic-private-token", "Basic c3ludGhldGljOm9ubHk=",
    "sk" + "-" + "synthetic_key" * 4, "sf" + "-" + "synthetic_key" * 4,
    "https://" + "synthetic:" + "not-a-real-password" + "@example.invalid/path", "api_key=synthetic-secret",
    "password=synthetic-secret", "token=synthetic-secret",
])
def test_secret_patterns_and_payload_fields_are_removed(recorded_logs, secret):
    logger.info("validation.redaction", extra={"reason": secret, "payload": "private-business-body", "api_key": "private-key"})
    record = recorded_logs.records()[0]
    assert "[REDACTED]" in record["reason"]
    assert secret not in recorded_logs.text()
    assert "private-business-body" not in recorded_logs.text()
    assert "private-key" not in recorded_logs.text()
    assert "payload" not in record and "api_key" not in record


def test_exception_chain_keeps_locations_without_messages_or_locals(recorded_logs):
    try:
        try:
            private_business_body = "synthetic-private-document"
            raise ValueError(private_business_body)
        except ValueError as cause:
            raise PlatformError("SYNTHETIC_FAILURE", "synthetic-private-message", 500) from cause
    except PlatformError:
        logger.exception("validation.failed")
    record = recorded_logs.records()[0]
    assert record["exception"]["type"] == "PlatformError"
    assert record["exception"]["code"] == "SYNTHETIC_FAILURE"
    assert record["exception"]["causes"][0]["type"] == "ValueError"
    assert record["exception"]["frames"][-1]["line"] > 0
    assert "synthetic-private" not in recorded_logs.text()
    assert "private_business_body" not in recorded_logs.text()


@pytest.mark.asyncio
async def test_concurrent_tasks_inherit_and_restore_context(recorded_logs):
    async def child(label):
        with log_context(run_id=label):
            await asyncio.sleep(0)
            await asyncio.create_task(log_child())
            raise RuntimeError("synthetic")

    async def log_child():
        logger.info("validation.child")

    with log_context(run_id="parent"):
        results = await asyncio.gather(child("first"), child("second"), return_exceptions=True)
        logger.info("validation.parent")
    logger.info("validation.outside")
    records = recorded_logs.records()
    assert all(isinstance(result, RuntimeError) for result in results)
    assert {record["run_id"] for record in records if record["event"] == "validation.child"} == {"first", "second"}
    assert next(record for record in records if record["event"] == "validation.parent")["run_id"] == "parent"
    assert "run_id" not in records[-1]


def test_reconfiguration_does_not_duplicate_output(recorded_logs, logging_settings, monkeypatch):
    monkeypatch.setattr(sys, "stdout", recorded_logs.stream)
    configure_logging(logging_settings, "logging-test")
    configure_logging(logging_settings, "logging-test")
    logger.info("validation.once")
    logger.debug("validation.hidden")
    assert [record["event"] for record in recorded_logs.records()] == ["validation.once"]
    assert logging.getLogger("uvicorn.access").disabled


@pytest.mark.parametrize("value", [float("nan"), float("inf"), -float("inf")])
def test_nonfinite_metrics_are_json_null(recorded_logs, value):
    logger.info("validation.numeric", extra={"duration_ms": value})
    assert recorded_logs.records()[0]["duration_ms"] is None
    assert "NaN" not in recorded_logs.text() and "Infinity" not in recorded_logs.text()


def test_unstructured_message_and_unknown_fields_do_not_leak(recorded_logs):
    logger.warning("private business %s\nforged line", "synthetic-document", extra={"query": "private-query"})
    assert recorded_logs.records()[0]["event"] == "application.message"
    assert "synthetic-document" not in recorded_logs.text() and "private-query" not in recorded_logs.text()
    assert len(recorded_logs.text().splitlines()) == 1


def test_console_mode_still_redacts(recorded_logs, logging_settings, monkeypatch):
    monkeypatch.setattr(sys, "stdout", recorded_logs.stream)
    configure_logging(logging_settings.model_copy(update={"log_format": "console"}), "logging-test")
    logger.info("validation.console", extra={"reason": "token=synthetic-secret"})
    assert "validation.console" in recorded_logs.text()
    assert "synthetic-secret" not in recorded_logs.text()


def test_metadata_whitelist_is_not_a_serialization_escape_hatch():
    result = sanitize_event({"event": "validation.safe", "reason": {"prompt": "private"}, "payload": "private"})
    assert result == {"event": "validation.safe"}


@pytest.mark.parametrize("value", [None, False, "unexpected", (None, None, None)])
def test_invalid_or_empty_exception_metadata_is_ignored(value):
    assert _exception_details(value) is None


def test_exception_object_without_traceback_does_not_expose_its_message():
    result = _exception_details(ValueError("synthetic-private-error"))
    assert result == {"type": "ValueError", "frames": []}


def test_worker_exception_group_preserves_child_failure_types(recorded_logs):
    try:
        raise ExceptionGroup("synthetic-private-group", [ValueError("synthetic-private-value"), OSError("synthetic-private-io")])
    except ExceptionGroup:
        logger.exception("validation.worker_group_failed")
    exception = recorded_logs.records()[0]["exception"]
    assert {child["type"] for child in exception["children"]} == {"ValueError", "OSError"}
    assert "synthetic-private" not in recorded_logs.text()


def test_exception_group_diagnostics_bound_depth_and_width():
    group = ExceptionGroup("private", [ValueError("private") for index in range(8)])
    for index in range(5):
        group = ExceptionGroup("private", [group])
    result = _exception_details(group)
    for index in range(3):
        result = result["children"][0]
    assert result["omitted_children"] == 1 and "children" not in result
    wide = _exception_details(ExceptionGroup("private", [ValueError("private") for index in range(8)]))
    assert len(wide["children"]) == 4 and wide["omitted_children"] == 4
