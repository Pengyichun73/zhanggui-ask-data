import asyncio
import re
import sys
from types import SimpleNamespace

import httpx
import pytest
from fastapi import FastAPI, Request
from starlette.responses import JSONResponse

from zhanggui.api.middleware import RequestLoggingMiddleware
from zhanggui.api.app import create_app


def build_http_app():
    app = FastAPI()
    app.add_middleware(RequestLoggingMiddleware)

    @app.post("/runs/{run_id}")
    async def complete(run_id: str, request: Request):
        await request.body()
        return {"ok": True}

    @app.get("/boom")
    async def boom():
        raise RuntimeError("synthetic-private-error")

    @app.get("/healthz")
    async def health():
        return {"status": "ready"}

    return app


@pytest.mark.asyncio
@pytest.mark.parametrize("incoming", [None, "valid-client-id", "bad request id", "x" * 65])
async def test_request_id_route_template_and_private_body(recorded_logs, incoming):
    headers = {"X-Request-ID": incoming} if incoming is not None else {}
    async with httpx.AsyncClient(transport=httpx.ASGITransport(app=build_http_app()), base_url="http://offline") as client:
        response = await client.post("/runs/run-1?token=synthetic-query-secret", content="synthetic-private-body", headers=headers)
    request_id = response.headers["x-request-id"]
    assert re.fullmatch(r"[A-Za-z0-9_-]{1,64}", request_id)
    assert (request_id == incoming) is (incoming == "valid-client-id")
    record = next(record for record in recorded_logs.records() if record["event"] == "http.request.finished")
    assert record["route"] == "/runs/{run_id}" and record["run_id"] == "run-1"
    assert record["request_id"] == request_id and record["status_code"] == 200
    assert "synthetic-query-secret" not in recorded_logs.text()
    assert "synthetic-private-body" not in recorded_logs.text()


@pytest.mark.asyncio
async def test_404_does_not_log_arbitrary_path(recorded_logs):
    async with httpx.AsyncClient(transport=httpx.ASGITransport(app=build_http_app()), base_url="http://offline") as client:
        response = await client.get("/synthetic-private-document")
    assert response.status_code == 404
    assert recorded_logs.records()[0]["route"] == "unmatched"
    assert "synthetic-private-document" not in recorded_logs.text()


@pytest.mark.asyncio
async def test_unhandled_error_has_request_id_and_correlated_safe_error(recorded_logs):
    async with httpx.AsyncClient(transport=httpx.ASGITransport(app=build_http_app(), raise_app_exceptions=False), base_url="http://offline") as client:
        response = await client.get("/boom")
    assert response.status_code == 500
    request_id = response.headers["x-request-id"]
    errors = [record for record in recorded_logs.records() if record["level"] == "error"]
    assert errors and errors[0]["request_id"] == request_id
    assert errors[0]["exception"]["type"] == "RuntimeError"
    assert "synthetic-private-error" not in recorded_logs.text()


@pytest.mark.asyncio
@pytest.mark.parametrize("failure", [False, True])
async def test_stream_failure_is_never_reported_as_finished(recorded_logs, failure):
    sent = []

    async def streaming_app(scope, receive, send):
        scope["route"] = SimpleNamespace(path="/events")
        await send({"type": "http.response.start", "status": 200, "headers": []})
        await send({"type": "http.response.body", "body": b"data: step\n\n", "more_body": True})
        if failure:
            raise RuntimeError("synthetic-stream-error")
        await send({"type": "http.response.body", "body": b"", "more_body": False})

    async def receive():
        return {"type": "http.disconnect"}

    async def send(message):
        sent.append(message)

    call = RequestLoggingMiddleware(streaming_app)({"type": "http", "method": "GET", "headers": []}, receive, send)
    if failure:
        with pytest.raises(RuntimeError):
            await call
    else:
        await call
    records = recorded_logs.records()
    expected = "http.request.interrupted" if failure else "http.request.finished"
    assert records[-1]["event"] == expected
    assert len([message for message in sent if message["type"] == "http.response.start"]) == 1


@pytest.mark.asyncio
async def test_cancellation_does_not_report_http_success(recorded_logs):
    async def cancelled(scope, receive, send):
        raise asyncio.CancelledError

    with pytest.raises(asyncio.CancelledError):
        await RequestLoggingMiddleware(cancelled)({"type": "http", "method": "GET", "headers": []}, None, None)
    events = [record["event"] for record in recorded_logs.records()]
    assert "http.request.cancelled" in events and "http.request.finished" not in events


@pytest.mark.asyncio
async def test_non_http_scope_is_passed_through(recorded_logs):
    scopes = []

    async def app(scope, receive, send):
        scopes.append(scope)

    scope = {"type": "lifespan"}
    await RequestLoggingMiddleware(app)(scope, None, None)
    assert scopes == [scope] and recorded_logs.records() == []


@pytest.mark.asyncio
async def test_health_success_is_filtered_at_info_level(recorded_logs):
    async with httpx.AsyncClient(transport=httpx.ASGITransport(app=build_http_app()), base_url="http://offline") as client:
        response = await client.get("/healthz")
    assert response.status_code == 200
    assert recorded_logs.records() == []


@pytest.mark.asyncio
async def test_real_app_error_keeps_cors_and_exposes_request_id(recorded_logs, logging_settings, monkeypatch):
    monkeypatch.setattr(sys, "stdout", recorded_logs.stream)
    app = create_app(logging_settings.model_copy(update={"cors_allow_origins": "https://offline.example"}))

    @app.get("/validation-boom")
    async def boom():
        raise RuntimeError("synthetic-private-error")

    async with httpx.AsyncClient(transport=httpx.ASGITransport(app=app, raise_app_exceptions=False), base_url="http://offline") as client:
        response = await client.get("/validation-boom", headers={"Origin": "https://offline.example"})
    assert response.status_code == 500 and response.headers["x-request-id"]
    assert response.headers["access-control-allow-origin"] == "https://offline.example"
    assert "x-request-id" in response.headers["access-control-expose-headers"].lower()
