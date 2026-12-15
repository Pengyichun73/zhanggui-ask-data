from datetime import datetime, timedelta
from types import SimpleNamespace

import pytest

from zhanggui.capabilities.registry import RunMode
from zhanggui.storage.repository import PlatformRepository, _claimed_execution_channel, _configured_execution_channel


class ClaimSession:
    def __init__(self, run):
        self.run = run
        self.calls = 0
        self.events = []

    async def __aenter__(self):
        return self

    async def __aexit__(self, *args):
        return False

    def begin(self):
        return self

    async def scalar(self, statement):
        self.calls += 1
        return self.run if self.calls in {1, 3} else None

    def add(self, value):
        self.events.append(value)

    async def flush(self):
        return None


@pytest.mark.parametrize(
    ("capability", "concurrency", "expected"),
    [("analytics.query", 1, "shared"), ("knowledge.query", 1, "shared"),
     ("analytics.query", 3, "analytics"), ("knowledge.query", 3, "general")],
)
def test_configured_queue_channel_matches_worker_topology(capability, concurrency, expected):
    assert _configured_execution_channel(capability, concurrency) == expected


@pytest.mark.parametrize(("lane", "expected"), [(None, "shared"), (True, "analytics"), (False, "general")])
def test_claimed_channel_reports_the_actual_worker_lane(lane, expected):
    assert _claimed_execution_channel(lane) == expected


@pytest.mark.asyncio
@pytest.mark.parametrize(
    ("attempt", "created_at", "expected_range", "expected_basis"),
    [
        (0, datetime.utcnow() - timedelta(seconds=2), (1000, 3000), "created_at_to_claim"),
        (1, datetime.utcnow() - timedelta(seconds=2), None, "unavailable"),
        (0, datetime.utcnow() + timedelta(hours=1), None, "unavailable"),
    ],
)
async def test_first_claim_records_only_valid_initial_queue_wait(attempt, created_at, expected_range, expected_basis):
    if expected_range is not None:
        created_at = datetime.utcnow() - timedelta(seconds=2)
    run = SimpleNamespace(
        id="run-1", session_id="session-1", owner_id="owner-1", mode=RunMode.KNOWLEDGE.value,
        capability_id="knowledge.query", created_at=created_at, attempt=attempt, status="queued" if attempt == 0 else "running",
        lease_expires_at=datetime.utcnow() - timedelta(seconds=1), last_event_sequence=0,
        lease_owner=None, input_json={}, result_json=None,
    )
    session = ClaimSession(run)
    repository = PlatformRepository(lambda: session, worker_lease_seconds=30, worker_concurrency=3)

    claimed = await repository.claim_next_run("worker-1", analytics=False)

    assert claimed is run
    started = next(event for event in session.events if event.event_type == "run.started")
    assert started.payload_json["channel"] == "general"
    wait_ms = started.payload_json["queue_wait_ms"]
    if expected_range is None:
        assert wait_ms is None
    else:
        assert expected_range[0] <= wait_ms <= expected_range[1]
    assert started.payload_json["queue_wait_basis"] == expected_basis
