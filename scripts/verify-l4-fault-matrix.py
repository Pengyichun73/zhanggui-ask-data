"""Verify cancellation receipt recovery and registered-capability worker restart with synthetic platform records."""

import argparse
import asyncio
from contextlib import asynccontextmanager, suppress
import json
import multiprocessing
from pathlib import Path
import socket
import time
import uuid

import httpx
import uvicorn
from sqlalchemy import delete, event, func, select, text

from zhanggui.analytics.deterministic import parse_query
from zhanggui.api.app import create_app
from zhanggui.api.dependencies import get_owner_id
from zhanggui.core.config import load_settings
from zhanggui.core.errors import PlatformError
from zhanggui.storage.models import PlatformMessage, PlatformRun, PlatformRunEvent, PlatformSession, utc_now_naive
from zhanggui.workers.runner import RunWorker


def readonly_only(connection, cursor, statement, parameters, context, executemany):
    keyword = statement.lstrip().split(None, 1)[0].upper() if statement.strip() else ""
    if keyword not in {"SELECT", "EXPLAIN"}:
        raise RuntimeError("L4 synthetic acceptance only allows SELECT and EXPLAIN on the warehouse")


@asynccontextmanager
async def forbidden_model_dependencies():
    raise AssertionError("deterministic restart probe attempted model/vector dependencies")
    yield


class DropCancelResponseTransport(httpx.AsyncBaseTransport):
    def __init__(self, app):
        self._inner = httpx.ASGITransport(app=app)
        self._drop_next_cancel = True

    async def handle_async_request(self, request):
        response = await self._inner.handle_async_request(request)
        if self._drop_next_cancel and request.method == "POST" and request.url.path.endswith("/cancel"):
            self._drop_next_cancel = False
            await response.aread()
            await response.aclose()
            raise httpx.ReadError("synthetic response loss after server response", request=request)
        return response

    async def aclose(self):
        await self._inner.aclose()


def child_worker(ready_event):
    asyncio.run(run_crash_worker(ready_event))


async def run_crash_worker(ready_event):
    settings = load_settings().model_copy(update={
        "app_auth_enabled": False,
        "analytics_deterministic_enabled": True,
        "worker_concurrency": 3,
        "worker_lease_seconds": 6,
        "worker_poll_interval_seconds": 0.1,
        "ai_tracing_enabled": False,
        "knowledge_ingest_enabled": False,
        "knowledge_ocr_enabled": False,
    })
    app = create_app(settings)
    for engine in app.state.analytics_engines.values():
        event.listen(engine.sync_engine, "before_cursor_execute", readonly_only)
    executor = app.state.capabilities.executor_for("analytics.query")
    executor._dependencies = forbidden_model_dependencies
    repository = app.state.repository
    original_complete = repository.complete_run

    async def hold_before_commit(run_id, worker_id, attempt, result):
        if attempt == 1:
            ready_event.set()
            await asyncio.Event().wait()
        return await original_complete(run_id, worker_id, attempt, result)

    repository.complete_run = hold_before_commit
    worker = RunWorker(repository, app.state.capabilities, settings)
    try:
        await worker.run_forever()
    finally:
        for engine in (app.state.engine, app.state.customer_engine, *app.state.analytics_engines.values()):
            if engine is not None:
                await engine.dispose()


async def wait_for_status(repository, owner, run_id, expected, timeout_seconds=40):
    deadline = time.monotonic() + timeout_seconds
    while time.monotonic() < deadline:
        run = await repository.get_run(owner, run_id)
        if run.status in expected:
            return run
        await asyncio.sleep(0.1)
    raise TimeoutError("Synthetic run did not reach the expected terminal state")


async def stop_worker(task):
    if task is None:
        return
    task.cancel()
    with suppress(asyncio.CancelledError):
        await task


async def verify_tcp_resume(app, repository, worker, owner, run_id):
    disconnected = asyncio.Event()

    async def observed_app(scope, receive, send):
        async def observed_receive():
            message = await receive()
            if scope.get("path") == f"/api/v1/runs/{run_id}/events" and message["type"] == "http.disconnect":
                disconnected.set()
            return message
        await app(scope, observed_receive, send)

    listener = socket.socket()
    listener.bind(("127.0.0.1", 0))
    listener.listen(128)
    listener.setblocking(False)
    server = uvicorn.Server(uvicorn.Config(observed_app, lifespan="off", access_log=False, log_level="error"))
    serving = asyncio.create_task(server.serve(sockets=[listener]))
    worker_task = None
    try:
        async with asyncio.timeout(10):
            while not server.started:
                if serving.done():
                    await serving
                    raise RuntimeError("Isolated TCP server stopped before readiness")
                await asyncio.sleep(0.01)
        base_url = f"http://127.0.0.1:{listener.getsockname()[1]}"
        async with httpx.AsyncClient(base_url=base_url, trust_env=False, timeout=40) as client:
            async with client.stream("GET", f"/api/v1/runs/{run_id}/events") as response:
                assert response.status_code == 200
                async for line in response.aiter_lines():
                    if line.startswith("data: "):
                        packet = json.loads(line[6:])
                        assert packet["type"] == "run.queued"
                        cursor = packet["sequence"]
                        break
                else:
                    raise AssertionError("No queued event received over TCP")
            await asyncio.wait_for(disconnected.wait(), 5)
            assert (await repository.get_run(owner, run_id)).status == "queued"
            worker_task = asyncio.create_task(worker.run_forever())
            completed = await wait_for_status(repository, owner, run_id, {"completed", "failed", "cancelled"})
            assert completed.status == "completed"
            await stop_worker(worker_task)
            worker_task = None
            response = await client.get(f"/api/v1/runs/{run_id}/events", headers={"Last-Event-ID": str(cursor)})
            assert response.status_code == 200
            resumed = [json.loads(line[6:]) for line in response.text.splitlines() if line.startswith("data: ")]
        async with app.state.session_factory() as session:
            persisted = list((await session.scalars(select(PlatformRunEvent).where(
                PlatformRunEvent.run_id == run_id, PlatformRunEvent.sequence > cursor,
            ).order_by(PlatformRunEvent.sequence))).all())
        assert [packet["sequence"] for packet in resumed] == [row.sequence for row in persisted]
        assert sum(packet["type"] == "run.completed" for packet in resumed) == 1
        return {
            "transport": "loopback TCP HTTP via uvicorn; client socket closed before Worker execution",
            "server_observed_http_disconnect": True,
            "task_not_cancelled_by_disconnect": True,
            "first_event_sequence": cursor,
            "resumed_sequences": [packet["sequence"] for packet in resumed],
            "matches_persisted_events": True,
            "terminal_event_recovered": True,
        }
    finally:
        await stop_worker(worker_task)
        server.should_exit = True
        try:
            await asyncio.wait_for(serving, 10)
        finally:
            listener.close()


async def run_acceptance():
    owner = "l4-fault-verify-" + uuid.uuid4().hex
    settings = load_settings().model_copy(update={
        "app_auth_enabled": False,
        "analytics_deterministic_enabled": True,
        "worker_concurrency": 3,
        "worker_lease_seconds": 6,
        "worker_poll_interval_seconds": 0.1,
        "ai_tracing_enabled": False,
        "knowledge_ingest_enabled": False,
        "knowledge_ocr_enabled": False,
    })
    app = create_app(settings)
    app.dependency_overrides[get_owner_id] = lambda: owner
    for engine in app.state.analytics_engines.values():
        event.listen(engine.sync_engine, "before_cursor_execute", readonly_only)
    executor = app.state.capabilities.executor_for("analytics.query")
    executor._dependencies = forbidden_model_dependencies
    repository = app.state.repository
    sessions = app.state.session_factory
    report = {
        "version": "l4-fault-matrix.v1",
        "transport": "isolated ASGI API + persistent MySQL + registered AnalyticsExecutor/RunWorker",
        "model_calls": 0,
        "trade_database_writes": 0,
        "stream_disconnect_resume": None,
        "cancellation_receipt_loss": None,
        "registered_capability_restart": None,
        "cleanup_complete": False,
    }
    session_ids = []
    run_ids = []
    worker_task = None
    child = None
    try:
        async with app.state.engine.connect() as connection:
            active = await connection.scalar(select(PlatformRun.id).where(
                PlatformRun.status.in_(("queued", "running", "cancelling")),
            ).limit(1))
            if active is not None:
                raise RuntimeError("Platform queue is not empty; refusing to inject worker faults")

        async with httpx.AsyncClient(transport=httpx.ASGITransport(app=app), base_url="http://l4-fault-audit") as client:
            response = await client.post("/api/v1/sessions", json={"mode": "analytics"})
            assert response.status_code == 200
            session_id = response.json()["session_id"]
            session_ids.append(session_id)
            key = uuid.uuid4().hex
            create_body = {
                "query": "订单数",
                "mode": "analytics",
                "artifact_ids": [],
                "idempotency_key": key,
            }
            response = await client.post(f"/api/v1/sessions/{session_id}/runs", json=create_body)
            assert response.status_code == 200
            run_id = response.json()["run_id"]
            run_ids.append(run_id)

        worker = RunWorker(repository, app.state.capabilities, settings)
        report["stream_disconnect_resume"] = await verify_tcp_resume(app, repository, worker, owner, run_id)
        async with httpx.AsyncClient(transport=httpx.ASGITransport(app=app), base_url="http://l4-fault-audit") as client:
            response = await client.post("/api/v1/sessions", json={"mode": "analytics"})
            assert response.status_code == 200
            cancel_session_id = response.json()["session_id"]
            session_ids.append(cancel_session_id)
            key = uuid.uuid4().hex
            create_body = {
                "query": "订单数",
                "mode": "analytics",
                "artifact_ids": [],
                "idempotency_key": key,
            }
            response = await client.post(f"/api/v1/sessions/{cancel_session_id}/runs", json=create_body)
            assert response.status_code == 200
            cancel_run_id = response.json()["run_id"]
            run_ids.append(cancel_run_id)

        response_lost = False
        async with httpx.AsyncClient(
            transport=DropCancelResponseTransport(app),
            base_url="http://l4-fault-audit",
        ) as client:
            try:
                await client.post(f"/api/v1/runs/{cancel_run_id}/cancel")
            except httpx.ReadError:
                response_lost = True
        assert response_lost

        async with httpx.AsyncClient(transport=httpx.ASGITransport(app=app), base_url="http://l4-fault-audit") as client:
            snapshot = (await client.get(f"/api/v1/runs/{cancel_run_id}")).json()
            assert snapshot["status"] == "cancelled" and snapshot["result"] is None
            duplicate = await client.post(f"/api/v1/sessions/{cancel_session_id}/runs", json=create_body)
            assert duplicate.status_code == 200 and duplicate.json()["run_id"] == cancel_run_id
            repeated_cancel = await client.post(f"/api/v1/runs/{cancel_run_id}/cancel")
            assert repeated_cancel.status_code == 200 and repeated_cancel.json()["status"] == "cancelled"
            stream = await client.get(f"/api/v1/runs/{cancel_run_id}/events")
            packets = [json.loads(line[6:]) for line in stream.text.splitlines() if line.startswith("data: ")]
            assert stream.status_code == 200
            cancel_events = [packet for packet in packets if packet["type"] == "run.cancelled"]
            assert len(cancel_events) == 1
            async with sessions() as session:
                cancel_session_run_count = await session.scalar(select(func.count()).select_from(PlatformRun).where(
                    PlatformRun.owner_id == owner,
                    PlatformRun.session_id == cancel_session_id,
                ))
            assert cancel_session_run_count == 1
        report["cancellation_receipt_loss"] = {
            "server_cancel_committed_before_response_drop": True,
            "state_recovered_by_read": "cancelled",
            "same_idempotency_key_returns_same_run": True,
            "repeated_cancel_is_idempotent": True,
            "single_cancel_terminal_event": True,
            "idempotent_session_run_count": 1,
        }

        async with httpx.AsyncClient(transport=httpx.ASGITransport(app=app), base_url="http://l4-fault-audit") as client:
            response = await client.post("/api/v1/sessions", json={"mode": "analytics"})
            assert response.status_code == 200
            restart_session = response.json()["session_id"]
            session_ids.append(restart_session)
            response = await client.post(f"/api/v1/sessions/{restart_session}/runs", json={
                "query": "订单数", "mode": "analytics", "artifact_ids": [], "idempotency_key": uuid.uuid4().hex,
            })
            assert response.status_code == 200
            restart_run_id = response.json()["run_id"]
            run_ids.append(restart_run_id)

        multiprocessing_context = multiprocessing.get_context("spawn")
        ready_event = multiprocessing_context.Event()
        child = multiprocessing_context.Process(target=child_worker, args=(ready_event,), daemon=True)
        child.start()
        ready = await asyncio.to_thread(ready_event.wait, 20)
        assert ready, "first worker did not reach its pre-commit barrier"
        before_kill = await repository.get_run(owner, restart_run_id)
        assert before_kill.status == "running" and before_kill.attempt == 1
        killed_pid = child.pid
        child.kill()
        await asyncio.to_thread(child.join, 15)
        assert not child.is_alive() and child.exitcode not in (None, 0)

        deadline = time.monotonic() + 15
        while time.monotonic() < deadline:
            current = await repository.get_run(owner, restart_run_id)
            if current.lease_expires_at is not None and current.lease_expires_at <= utc_now_naive():
                break
            await asyncio.sleep(0.1)
        else:
            raise TimeoutError("Killed worker lease did not expire")

        worker = RunWorker(repository, app.state.capabilities, settings)
        worker_task = asyncio.create_task(worker.run_forever())
        terminal = await wait_for_status(repository, owner, restart_run_id, {"completed", "failed", "cancelled"})
        await stop_worker(worker_task)
        worker_task = None
        assert terminal.status == "completed" and terminal.attempt == 2
        blocks = (terminal.result_json or {}).get("blocks") or []
        table = next((block for block in blocks if block.get("type") == "table"), None)
        assert table is not None and len(table.get("rows") or []) == 1
        async with app.state.analytics_engines["dw"].connect() as connection:
            reference_count = int((await connection.execute(text("SELECT COUNT(*) FROM fact_order"))).scalar_one())
        assert table["rows"][0].get("ORDER_COUNT") == str(reference_count)
        async with sessions() as session:
            events = list((await session.scalars(select(PlatformRunEvent).where(
                PlatformRunEvent.run_id == restart_run_id,
            ).order_by(PlatformRunEvent.sequence))).all())
        starts = [event.payload_json.get("attempt") for event in events if event.event_type == "run.started"]
        completed = [event for event in events if event.event_type == "run.completed"]
        assert starts == [1, 2] and len(completed) == 1
        report["registered_capability_restart"] = {
            "capability": "analytics.query",
            "first_attempt_killed_before_result_commit": True,
            "successor_attempts": starts,
            "terminal_status": terminal.status,
            "approved_reference_result_match": True,
            "single_terminal_completion_event": True,
            "worker_process_exit_code_nonzero": True,
            "child_pid": killed_pid,
            "model_vector_dependency_calls": 0,
        }
        report["all_passed"] = True
    finally:
        try:
            await stop_worker(worker_task)
        except Exception as error:
            report["worker_shutdown_error"] = type(error).__name__
        if child is not None and child.is_alive():
            child.kill()
            await asyncio.to_thread(child.join, 10)
        async with sessions() as session, session.begin():
            run_select = select(PlatformRun.id).where(PlatformRun.owner_id == owner)
            session_select = select(PlatformSession.id).where(PlatformSession.owner_id == owner)
            await session.execute(delete(PlatformRunEvent).where(PlatformRunEvent.run_id.in_(run_select)))
            await session.execute(delete(PlatformMessage).where(PlatformMessage.session_id.in_(session_select)))
            await session.execute(delete(PlatformRun).where(PlatformRun.owner_id == owner))
            await session.execute(delete(PlatformSession).where(PlatformSession.owner_id == owner))
        for engine in (app.state.engine, app.state.customer_engine, *app.state.analytics_engines.values()):
            if engine is not None:
                await engine.dispose()
        report["cleanup_complete"] = True
        print(json.dumps(report, ensure_ascii=False), flush=True)
    assert report.get("all_passed") and report["cleanup_complete"]
    return report


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--execute", action="store_true", help="create and clean synthetic platform records")
    parser.add_argument("--output", type=Path, default=Path(".deploy/l4-fault-matrix-20261216/report.json"))
    args = parser.parse_args()
    if not args.execute:
        parser.error("requires --execute")
    report = asyncio.run(run_acceptance())
    args.output.parent.mkdir(parents=True, exist_ok=True)
    args.output.write_text(json.dumps(report, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")


if __name__ == "__main__":
    main()
