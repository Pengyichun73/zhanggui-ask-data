from copy import deepcopy
from types import SimpleNamespace
from unittest.mock import Mock

import pytest

from zhanggui.capabilities.registry import RunMode
from zhanggui.core.errors import PlatformError
from zhanggui.storage.repository import PlatformRepository


class BoundarySession:
    def __init__(self, record, active=None):
        self.values = iter([record, None, active])
        self.add = Mock()

    async def __aenter__(self):
        return self

    async def __aexit__(self, *arguments):
        return False

    def begin(self):
        return self

    async def scalar(self, statement):
        return next(self.values)

    def get_bind(self):
        return SimpleNamespace(dialect=SimpleNamespace(name="isolated"))


@pytest.mark.asyncio
@pytest.mark.parametrize("state,version,mode,capability,payload,active,code", [
    ({"catalog_thread": True}, 2, RunMode.AUTO, "orchestration.auto", {}, None, "CATALOG_THREAD_CONFLICT"),
    ({}, 2, RunMode.AUTO, "orchestration.auto", {"catalog_context": {}}, None, "CATALOG_THREAD_CONFLICT"),
    ({"case_id": "case"}, 2, RunMode.KNOWLEDGE, "knowledge.query", {}, None, "CASE_MODE_CONFLICT"),
    ({"case_id": "case"}, 2, RunMode.AUTO, "orchestration.auto", {}, None, "CASE_MODE_CONFLICT"),
    ({"pending_input": {"source": "service", "interaction_id": "pending"}}, 2, RunMode.SERVICE, "customer_service.turn", {}, None, "PENDING_SERVICE_INPUT"),
    ({}, 1, RunMode.AUTO, "orchestration.auto", {}, "active-run", "SESSION_BUSY"),
])
async def test_rejected_run_does_not_write_or_mutate_session(state, version, mode, capability, payload, active, code):
    original = deepcopy(state)
    record = SimpleNamespace(state_json=state, version=version)
    database = BoundarySession(record, active)
    repository = PlatformRepository(lambda: database, 60)
    with pytest.raises(PlatformError) as caught:
        await repository.create_run(owner_id="isolated-owner", session_id="isolated-session", mode=mode,
                                    capability_id=capability, input_value={"query": "边界验收", **payload},
                                    idempotency_key="isolated-key")
    assert caught.value.code == code
    assert caught.value.status_code == 409
    database.add.assert_not_called()
    assert record.state_json == original
    assert record.version == version


@pytest.mark.asyncio
@pytest.mark.parametrize("operation", ["submit", "abandon", "http_abandon"])
@pytest.mark.parametrize("interaction_id,interaction_version,task_status", [
    ("old-interaction", 2, "waiting_input"),
    ("current-interaction", 1, "waiting_input"),
    ("current-interaction", 2, "completed"),
])
async def test_stale_input_does_not_consume_current_pending_state(operation, interaction_id, interaction_version, task_status):
    state = {"pending_input": {"id": "current-interaction", "version": 2}}
    record = SimpleNamespace(state_json=deepcopy(state), version=3)
    latest = SimpleNamespace(status=task_status, capability_id="knowledge.query",
                             input_json={"interaction_id": "current-interaction", "interaction_version": 2})
    database = BoundarySession(record)
    database.values = iter([record, None, latest] if operation == "submit" else [record, None if operation == "http_abandon" and task_status == "completed" else latest])
    repository = PlatformRepository(lambda: database, 60)
    with pytest.raises(PlatformError) as caught:
        if operation == "submit":
            await repository.create_input_run(owner_id="owner", session_id="session", interaction_id=interaction_id,
                                              interaction_version=interaction_version, text="补充信息", idempotency_key="new-key")
        elif operation == "abandon":
            await repository.abandon_pending_input("owner", "session", interaction_id, interaction_version)
        else:
            await repository.mark_input_abandoned("owner", "session", interaction_id, interaction_version)
    assert caught.value.code == "STALE_INPUT"
    assert caught.value.status_code == 409
    database.add.assert_not_called()
    assert record.state_json == state
    assert record.version == 3
    assert latest.status == task_status
