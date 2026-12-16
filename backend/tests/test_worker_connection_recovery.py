import asyncio
from types import SimpleNamespace
from unittest.mock import AsyncMock

import pytest
from sqlalchemy.exc import OperationalError

from zhanggui.workers.runner import RunWorker


def connection_error(code):
    return OperationalError("SELECT queue", {}, Exception(code, "synthetic failure"))


@pytest.mark.asyncio
async def test_queue_recovers_without_changing_lane_and_resets_backoff(monkeypatch):
    run = object()
    repository = SimpleNamespace(claim_next_run=AsyncMock(side_effect=[
        connection_error(2013), connection_error(2003), run,
        connection_error(2006), asyncio.CancelledError(),
    ]))
    worker = RunWorker(repository, None, SimpleNamespace(worker_concurrency=3, worker_poll_interval_seconds=0.1))
    worker._execute_run = AsyncMock()
    sleep = AsyncMock()
    monkeypatch.setattr("zhanggui.workers.runner.asyncio.sleep", sleep)

    with pytest.raises(asyncio.CancelledError):
        await worker._run_loop(0)

    assert [call.args[0] for call in sleep.await_args_list] == [1, 2, 1]
    assert all(call.kwargs["analytics"] is True for call in repository.claim_next_run.await_args_list)
    worker._execute_run.assert_awaited_once_with(run)


@pytest.mark.asyncio
async def test_non_connection_database_errors_are_not_retried():
    repository = SimpleNamespace(claim_next_run=AsyncMock(side_effect=connection_error(1146)))
    worker = RunWorker(repository, None, SimpleNamespace(worker_concurrency=1))
    with pytest.raises(OperationalError):
        await worker._run_loop(0)
    assert repository.claim_next_run.await_count == 1


@pytest.mark.asyncio
async def test_queue_backoff_is_bounded_and_cancellable(monkeypatch):
    repository = SimpleNamespace(claim_next_run=AsyncMock(side_effect=[connection_error(2013)] * 9))
    worker = RunWorker(repository, None, SimpleNamespace(worker_concurrency=3))
    delays = []

    async def sleep(delay):
        delays.append(delay)
        if len(delays) == 8:
            raise asyncio.CancelledError()

    monkeypatch.setattr("zhanggui.workers.runner.asyncio.sleep", sleep)
    with pytest.raises(asyncio.CancelledError):
        await worker._run_loop(1)
    assert delays == [1, 2, 4, 8, 16, 30, 30, 30]
    assert all(call.kwargs["analytics"] is False for call in repository.claim_next_run.await_args_list)
