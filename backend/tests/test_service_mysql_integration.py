import os
import uuid
from datetime import datetime, timedelta

import httpx
import pytest
from sqlalchemy import delete, event, select, update

from zhanggui.api.app import create_app
from zhanggui.api.dependencies import get_owner_id
from zhanggui.core.config import load_settings
from zhanggui.storage.models import (
    PlatformMessage, PlatformRun, PlatformRunEvent, PlatformSession,
    ServiceCheckpoint, ServiceCheckpointWrite,
)
from zhanggui.workers.runner import RunWorker


@pytest.mark.asyncio
@pytest.mark.skipif(os.getenv("RUN_SERVICE_MYSQL_INTEGRATION") != "1", reason="requires explicit local MySQL opt-in")
async def test_service_endpoints_sse_and_readonly_database() -> None:
    app = create_app(load_settings())
    owner = f"flow-integration-{uuid.uuid4()}"
    app.dependency_overrides[get_owner_id] = lambda: owner
    repository = app.state.repository
    factory = app.state.session_factory
    worker = RunWorker(repository, app.state.capabilities, app.state.settings)
    session_id = None
    run_ids = []
    customer_statements = []

    def only_select(connection, cursor, statement, parameters, context, executemany):
        customer_statements.append(statement.lstrip().split(None, 1)[0].upper())
        assert customer_statements[-1] == "SELECT", "customer domain must be read-only"

    event.listen(app.state.customer_engine.sync_engine, "before_cursor_execute", only_select)

    async def execute_run(reference):
        run_id = reference["run_id"]
        run_ids.append(run_id)
        async with factory() as database, database.begin():
            await database.execute(update(PlatformRun).where(PlatformRun.id == run_id).values(
                status="running", attempt=1, lease_owner=worker._worker_id,
                lease_expires_at=datetime.utcnow() + timedelta(seconds=60)))
        run = await repository.get_run(owner, run_id)
        await worker._execute_run(run)
        return run_id

    try:
        async with httpx.AsyncClient(transport=httpx.ASGITransport(app=app), base_url="http://local") as client:
            response = await client.post("/api/v1/sessions", json={"mode": "service"})
            assert response.status_code == 200
            session_id = response.json()["session_id"]
            response = await client.post(f"/api/v1/sessions/{session_id}/runs", json={
                "mode": "service", "query": "查一下我的订单", "artifact_ids": [], "idempotency_key": str(uuid.uuid4())})
            assert response.status_code == 200
            first = await execute_run(response.json())
            snapshot = (await client.get(f"/api/v1/runs/{first}")).json()
            assert snapshot["status"] == "waiting_input"
            interaction = snapshot["result"]["interaction"]
            assert interaction["options"]
            response = await client.get(f"/api/v1/runs/{first}/events")
            assert "event: run.waiting_input" in response.text
            choice = {"action_id": interaction["options"][0]["action_id"],
                      "service_version": interaction["service_version"], "idempotency_key": str(uuid.uuid4())}
            response = await client.post(f"/api/v1/sessions/{session_id}/actions", json=choice)
            assert response.status_code == 200
            second = await execute_run(response.json())
            final = (await client.get(f"/api/v1/runs/{second}")).json()
            assert final["status"] == "completed"
            assert final["result"]["service"]["slots"]["order_id"] == interaction["options"][0]["value"]
            assert final["result"]["blocks"]
            assert final["result"]["service"]["version"] > interaction["service_version"]
            assert "event: run.completed" in (await client.get(f"/api/v1/runs/{second}/events")).text
            choice["idempotency_key"] = str(uuid.uuid4())
            assert (await client.post(f"/api/v1/sessions/{session_id}/actions", json=choice)).status_code == 409
            response = await client.post(f"/api/v1/sessions/{session_id}/runs", json={
                "mode": "service", "query": "取消订单", "artifact_ids": [], "idempotency_key": str(uuid.uuid4())})
            assert response.status_code == 200
            blocked = await execute_run(response.json())
            failure = (await client.get(f"/api/v1/runs/{blocked}")).json()
            assert failure["status"] == "failed"
            assert failure["error"]["code"] == "ACTION_NOT_IMPLEMENTED"
            assert customer_statements and set(customer_statements) == {"SELECT"}
    finally:
        if session_id is not None:
            async with factory() as database, database.begin():
                owned_runs = select(PlatformRun.id).where(PlatformRun.session_id == session_id, PlatformRun.owner_id == owner)
                await database.execute(delete(PlatformMessage).where(PlatformMessage.session_id == session_id))
                await database.execute(delete(PlatformRunEvent).where(PlatformRunEvent.run_id.in_(owned_runs)))
                await database.execute(delete(ServiceCheckpointWrite).where(ServiceCheckpointWrite.thread_id == session_id))
                await database.execute(delete(ServiceCheckpoint).where(ServiceCheckpoint.thread_id == session_id))
                await database.execute(delete(PlatformRun).where(PlatformRun.session_id == session_id, PlatformRun.owner_id == owner))
                await database.execute(delete(PlatformSession).where(PlatformSession.id == session_id, PlatformSession.owner_id == owner))
        await app.state.engine.dispose()
        await app.state.customer_engine.dispose()
        for engine in app.state.analytics_engines.values():
            await engine.dispose()
