from types import SimpleNamespace
from datetime import timedelta
from unittest.mock import AsyncMock

import pytest

from zhanggui.core.errors import PlatformError
from zhanggui.storage.repository import PlatformRepository
from zhanggui.storage.models import utc_now_naive


class FakeSession:
    def __init__(self, scalar_values):
        self.scalar = AsyncMock(side_effect=scalar_values)
        self.flush = AsyncMock()
        self.added = []

    async def __aenter__(self):
        return self

    async def __aexit__(self, *args):
        return False

    def begin(self):
        return self

    def add(self, value):
        self.added.append(value)


@pytest.mark.asyncio
async def test_waiting_state_options_and_event_are_atomic() -> None:
    record = SimpleNamespace(id="session", version=3, state_json={})
    run = SimpleNamespace(id="run", session_id="session", status="running", mode="service",
                          input_json={}, lease_owner="worker", lease_expires_at=None, last_event_sequence=0)
    session = FakeSession([record])
    repository = PlatformRepository(lambda: session, 60)
    repository._owned_run = AsyncMock(return_value=run)
    options = [{"action_id": "select_order:1", "label": "订单1", "value": "1"}]
    await repository.await_input("run", "worker", 1, interaction_id="interaction", question="请选择",
                                 source="service", pending_action={"options": options},
                                 service_state={"flow_id": "query_order_detail"})
    assert run.status == "waiting_input"
    assert run.lease_owner is None
    assert run.result_json["interaction"]["options"] == options
    assert run.result_json["interaction"]["service_version"] == 4
    assert record.state_json["service"]["version"] == 4
    events = [item for item in session.added if getattr(item, "event_type", None)]
    assert events[0].event_type == "run.waiting_input"
    assert events[0].payload_json["pending_action"]["options"] == options


@pytest.mark.asyncio
async def test_selected_option_and_pending_context_survive_continuation() -> None:
    record = SimpleNamespace(id="session", version=4, state_json={"pending_input": {}})
    pending = {"flow_id": "query_order_detail", "thread_id": "session", "options": [
        {"action_id": "select_order:1", "value": "1", "label": "订单1"}]}
    latest = SimpleNamespace(id="prior", status="waiting_input", mode="service", last_event_sequence=1,
                             input_json={"pending_action": pending})
    session = FakeSession([record, None, latest, None])
    repository = PlatformRepository(lambda: session, 60)
    run, created = await repository.create_action_run(owner_id="owner", session_id="session",
        action_id="select_order:1", service_version=4, idempotency_key="key")
    assert created
    assert run.input_json["answer"] == "1"
    assert run.input_json["pending_action"] == pending
    assert latest.status == "completed"
    assert record.state_json["pending_input"] is None


@pytest.mark.asyncio
async def test_stale_action_is_rejected_without_queuing() -> None:
    record = SimpleNamespace(id="session", version=5)
    session = FakeSession([record, None])
    with pytest.raises(PlatformError) as caught:
        await PlatformRepository(lambda: session, 60).create_action_run(owner_id="owner", session_id="session",
            action_id="select_order:1", service_version=4, idempotency_key="key")
    assert caught.value.code == "STALE_ACTION"
    assert session.added == []


@pytest.mark.asyncio
async def test_invalid_text_does_not_consume_order_choice() -> None:
    record = SimpleNamespace(id="session", version=4, state_json={"pending_input": {"id": "interaction"}})
    latest = SimpleNamespace(id="prior", status="waiting_input", mode="service", capability_id="customer_service.turn",
        input_json={"interaction_id": "interaction", "interaction_version": 1,
                    "pending_action": {"options": [{"action_id": "select_order:1", "value": "1"}]}},
        last_event_sequence=1)
    session = FakeSession([record, None, latest, None])
    with pytest.raises(PlatformError) as caught:
        await PlatformRepository(lambda: session, 60).create_input_run(owner_id="owner", session_id="session",
            interaction_id="interaction", interaction_version=1, text="我不确定", idempotency_key="key")
    assert caught.value.code == "INVALID_INPUT"
    assert latest.status == "waiting_input"
    assert record.version == 4
    assert session.added == []


@pytest.mark.asyncio
async def test_expired_lease_is_not_revived_after_lock_wait() -> None:
    run = SimpleNamespace(lease_expires_at=utc_now_naive() - timedelta(seconds=1))
    session = FakeSession([run])
    assert not await PlatformRepository(lambda: session, 60).extend_lease("run", "worker", 1)
    session.flush.assert_not_awaited()


@pytest.mark.asyncio
async def test_owned_run_locks_session_first_and_rechecks_expiry() -> None:
    run = SimpleNamespace(lease_expires_at=utc_now_naive() - timedelta(seconds=1))
    session = FakeSession(["session", SimpleNamespace(id="session"), run])
    with pytest.raises(PlatformError) as caught:
        await PlatformRepository(lambda: session, 60)._owned_run(session, "run", "worker", 1)
    assert caught.value.code == "WORKER_LEASE_LOST"
    assert "platform_sessions" in str(session.scalar.call_args_list[1].args[0])
    assert "FOR UPDATE" in str(session.scalar.call_args_list[1].args[0])
