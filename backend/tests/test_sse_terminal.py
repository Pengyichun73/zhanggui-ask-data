from types import SimpleNamespace

import httpx
import pytest

from zhanggui.api.app import create_app
from zhanggui.core.config import Settings
from zhanggui.core.errors import PlatformError
from unittest.mock import AsyncMock


@pytest.mark.asyncio
@pytest.mark.parametrize("status", ["completed", "waiting_input", "failed", "cancelled", "interrupted"])
async def test_sse_reads_events_after_observing_terminal_transaction(status):
    committed = False

    class Repository:
        async def get_run_and_events(self, owner_id, run_id, after_sequence):
            return await self.get_run(owner_id, run_id), await self.list_run_events(owner_id, run_id, after_sequence)

        async def get_run_scheduling(self, owner_id, run_ids):
            return {}

        async def get_run(self, owner_id, run_id):
            nonlocal committed
            committed = True
            return SimpleNamespace(status=status)

        async def list_run_events(self, owner_id, run_id, after_sequence):
            if not committed or after_sequence >= 3:
                return []
            return [SimpleNamespace(sequence=3, event_type="run." + status, step_id=None, payload_json={})]

    app = create_app(Settings(APP_ENV="local"))
    app.state.repository = Repository()
    async with httpx.AsyncClient(transport=httpx.ASGITransport(app=app), base_url="http://local") as client:
        response = await client.get("/api/v1/runs/retained-run/events", headers={"Last-Event-ID": "2"})
    assert response.status_code == 200
    assert "id: 3\n" in response.text
    assert "event: run." + status in response.text


@pytest.mark.asyncio
async def test_sse_resume_only_returns_events_after_last_event_id():
    class Repository:
        async def get_run_and_events(self, owner_id, run_id, after_sequence):
            return await self.get_run(owner_id, run_id), await self.list_run_events(owner_id, run_id, after_sequence)

        async def get_run_scheduling(self, owner_id, run_ids):
            return {}

        async def get_run(self, owner_id, run_id):
            return SimpleNamespace(status="completed")

        async def list_run_events(self, owner_id, run_id, after_sequence):
            return [
                SimpleNamespace(sequence=sequence, event_type="run.completed", step_id=None, payload_json={})
                for sequence in (1, 2, 3)
                if sequence > after_sequence
            ]

    app = create_app(Settings(APP_ENV="local"))
    app.state.repository = Repository()
    async with httpx.AsyncClient(transport=httpx.ASGITransport(app=app), base_url="http://local") as client:
        response = await client.get("/api/v1/runs/retained-run/events", headers={"Last-Event-ID": "1"})
        exhausted = await client.get("/api/v1/runs/retained-run/events", headers={"Last-Event-ID": "3"})
    assert response.status_code == 200
    assert response.headers["content-type"].startswith("text/event-stream")
    assert response.headers["x-accel-buffering"] == "no"
    assert "id: 1\n" not in response.text
    assert response.text.count("id: 2\n") == 1
    assert response.text.count("id: 3\n") == 1
    assert response.text.index("id: 2\n") < response.text.index("id: 3\n")
    assert exhausted.status_code == 200
    assert exhausted.text == ""


@pytest.mark.asyncio
async def test_sse_rejects_invalid_resume_cursor_before_streaming():
    app = create_app(Settings(APP_ENV="local"))
    app.state.repository = SimpleNamespace()
    async with httpx.AsyncClient(transport=httpx.ASGITransport(app=app), base_url="http://local") as client:
        response = await client.get("/api/v1/runs/retained-run/events", headers={"Last-Event-ID": "invalid"})
    assert response.status_code == 400
    assert response.json()["error"]["code"] == "INVALID_CURSOR"


@pytest.mark.asyncio
async def test_sse_rejects_other_owner_before_headers_are_sent():
    app = create_app(Settings(APP_ENV="local"))
    app.state.repository = SimpleNamespace(
        get_run=AsyncMock(side_effect=PlatformError("RESOURCE_NOT_FOUND", "未找到该任务。", 404)),
        list_run_events=AsyncMock(),
    )
    async with httpx.AsyncClient(transport=httpx.ASGITransport(app=app), base_url="http://local") as client:
        response = await client.get("/api/v1/runs/another-owner/events")
    assert response.status_code == 404
    assert response.json()["error"]["code"] == "RESOURCE_NOT_FOUND"
    app.state.repository.list_run_events.assert_not_awaited()
