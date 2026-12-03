from types import SimpleNamespace

import httpx
import pytest

from zhanggui.api.app import create_app
from zhanggui.core.config import Settings


@pytest.mark.asyncio
@pytest.mark.parametrize("status", ["completed", "waiting_input", "failed", "cancelled", "interrupted"])
async def test_sse_reads_events_after_observing_terminal_transaction(status):
    committed = False

    class Repository:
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
