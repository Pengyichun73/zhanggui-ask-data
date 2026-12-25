import asyncio
from collections import Counter
from datetime import datetime, timedelta
import json
import os
import time
import uuid

from sqlalchemy import delete, event, func, select, update
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker, create_async_engine

from zhanggui.capabilities.registry import CapabilityRegistry, RunMode
from zhanggui.core.config import load_settings
from zhanggui.core.errors import PlatformError
from zhanggui.storage.models import Base, PlatformMessage, PlatformRun, PlatformRunEvent, PlatformSession
from zhanggui.storage.repository import PlatformRepository
from zhanggui.workers.runner import RunWorker
from zhanggui.orchestration.delivery import EventBuffer, publish_blocks
from zhanggui.unified.models import CaseCommand, CaseEvent, ServiceCase
from zhanggui.unified.repository import CaseRepository


async def main():
    engine = create_async_engine(os.environ["QUEUE_ACCEPTANCE_MYSQL_URL"], pool_size=12, max_overflow=4)
    if engine.url.database != "queue_acceptance" or not engine.url.host.startswith("zg-queue-acceptance-"):
        raise RuntimeError("Dedicated scratch database required")
    models = (PlatformSession, PlatformRun, PlatformMessage, PlatformRunEvent, ServiceCase, CaseEvent, CaseCommand)
    tables = [model.__table__ for model in models]
    async with engine.begin() as connection:
        await connection.run_sync(lambda database: Base.metadata.create_all(database, tables=tables))
    factory = async_sessionmaker(engine, expire_on_commit=False)
    repository = PlatformRepository(factory, 15, 3)
    report = {"schema_version": "queue-mysql-acceptance.v1", "layer": "isolated_real_mysql_8",
              "business_worker_untouched": True, "model_calls": 0, "checks": []}

    async def reset():
        async with factory() as database, database.begin():
            for model in (CaseCommand, CaseEvent, ServiceCase, PlatformMessage, PlatformRunEvent, PlatformRun, PlatformSession):
                await database.execute(delete(model))

    async def seed(capability="knowledge.query", created=None):
        mode = RunMode.ANALYTICS if capability == "analytics.query" else RunMode.KNOWLEDGE
        session = await repository.create_session("queue-test-owner", mode)
        run, _ = await repository.create_run(owner_id=session.owner_id, session_id=session.id, mode=mode,
                                             capability_id=capability, input_value={"query": "isolated queue acceptance"},
                                             idempotency_key=str(uuid.uuid4()))
        if created:
            async with factory() as database, database.begin():
                await database.execute(update(PlatformRun).where(PlatformRun.id == run.id).values(created_at=created))
        return run

    async def events(run_id):
        async with factory() as database:
            rows = (await database.scalars(select(PlatformRunEvent).where(PlatformRunEvent.run_id == run_id)
                                           .order_by(PlatformRunEvent.sequence))).all()
            return [{"type": row.event_type, "sequence": row.sequence, "payload": row.payload_json} for row in rows]

    async def finish(run, worker, text="complete"):
        return await repository.complete_run(run.id, worker, run.attempt, {"blocks": [{"id": "answer", "type": "text", "text": text}]})

    async def scenario(identifier, operation):
        selected = {value for value in os.environ.get("QUEUE_ACCEPTANCE_CASES", "").split(",") if value}
        if selected and identifier not in selected:
            return
        await reset()
        try:
            evidence = await asyncio.wait_for(operation(), timeout=35)
            report["checks"].append({"id": identifier, "status": "passed", "evidence": evidence})
        except Exception as error:
            report["checks"].append({"id": identifier, "status": "failed", "error": type(error).__name__,
                                     "detail": str(error)[:500] if isinstance(error, AssertionError) else "See scenario implementation and isolated logs"})
        print(json.dumps({"stage": "scenario_finished", "check": report["checks"][-1]}), flush=True)

    async def contention():
        seeded = [await seed() for _ in range(10)]
        claims = []

        async def consume(index):
            for iteration in range(100):
                run = await repository.claim_next_run("concurrent-" + str(index), analytics=False)
                if run is None:
                    if len(claims) >= 10:
                        return
                    await asyncio.sleep(0.01)
                    continue
                claims.append(run.id)
                await finish(run, "concurrent-" + str(index))

        await asyncio.gather(*(consume(index) for index in range(5)))
        async with factory() as database:
            rows = (await database.scalars(select(PlatformRun))).all()
        assert Counter(claims) == Counter(run.id for run in seeded), "Duplicate or missing claim"
        assert all(run.attempt == 1 and run.status == "completed" for run in rows), "Attempt or final state mismatch"
        return {"workers": 5, "tasks": len(rows), "claims": claims, "attempts": [run.attempt for run in rows]}

    async def fifo():
        timestamp = datetime.utcnow() - timedelta(seconds=2)
        runs = [await seed(created=timestamp + timedelta(seconds=index // 2)) for index in range(6)]
        expected = sorted(runs, key=lambda run: (timestamp + timedelta(seconds=runs.index(run) // 2), run.id))
        claimed = []
        for index in range(6):
            run = await repository.claim_next_run("fifo", analytics=False)
            assert run is not None
            claimed.append(run.id)
            await finish(run, "fifo")
        assert claimed == [run.id for run in expected], "FIFO order mismatch"
        return {"claimed": claimed, "expected": [run.id for run in expected], "ties_tested": True}

    async def lanes():
        await seed("analytics.query")
        await seed("analytics.query")
        await seed()
        await seed()
        claimed = [await repository.claim_next_run("analytics", analytics=True),
                   await repository.claim_next_run("general-1", analytics=False),
                   await repository.claim_next_run("general-2", analytics=False)]
        assert [run.capability_id for run in claimed] == ["analytics.query", "knowledge.query", "knowledge.query"]
        channels = [(await events(run.id))[-1]["payload"]["channel"] for run in claimed]
        assert channels == ["analytics", "general", "general"]
        return {"capabilities": [run.capability_id for run in claimed], "channels": channels}

    async def metrics():
        source = await seed(created=datetime.utcnow() - timedelta(seconds=1))
        before = await repository.get_run("queue-test-owner", source.id)
        scheduling = await repository.get_run_scheduling("queue-test-owner", [source.id])
        claimed = await repository.claim_next_run("metric", analytics=False)
        started = (await events(claimed.id))[-1]["payload"]
        assert before.status == "queued" and source.id in scheduling
        assert started["queue_wait_ms"] >= 500 and started["queue_wait_basis"] == "created_at_to_claim"
        return {"queued_scheduling": scheduling, "started": started}

    async def takeover():
        await seed()
        first = await repository.claim_next_run("old-worker", analytics=False)
        await repository.append_delivery_batch(first.id, "old-worker", first.attempt, [
            ("content.delta", {"block_id": "answer", "version": 1, "offset": 0, "order": 0, "text": "partial"})])
        async with factory() as database, database.begin():
            await database.execute(update(PlatformRun).where(PlatformRun.id == first.id)
                                   .values(lease_expires_at=datetime.utcnow() - timedelta(seconds=1)))
        second = await repository.claim_next_run("new-worker", analytics=False)
        assert second.id == first.id and second.attempt == 2 and second.lease_owner == "new-worker"
        assert second.result_json is None
        before_stale = await events(first.id)
        denied = []
        for operation in [lambda: repository.append_progress(first.id, "old-worker", 1, {"step": "stale", "status": "running", "step_id": "stale"}),
                          lambda: repository.complete_run(first.id, "old-worker", 1, {"blocks": []})]:
            try:
                await operation()
            except PlatformError as error:
                denied.append(error.code)
        assert denied == ["WORKER_LEASE_LOST", "WORKER_LEASE_LOST"]
        assert await events(first.id) == before_stale
        await finish(second, "new-worker", "full replacement")
        final = await repository.get_run("queue-test-owner", second.id)
        history = await events(first.id)
        reset_index = next(index for index, event in enumerate(history) if event["type"] == "blocks.reset")
        assert history[reset_index + 1]["type"] == "run.started" and final.status == "completed"
        assert final.result_json["blocks"][0]["text"] == "full replacement"
        return {"attempt": final.attempt, "old_worker_denied": denied, "events": history, "final_status": final.status}

    async def stale_cancel():
        source = await seed()
        claimed = await repository.claim_next_run("cancel-worker", analytics=False)
        await repository.cancel_run("queue-test-owner", source.id)
        async with factory() as database, database.begin():
            session = await database.get(PlatformSession, source.session_id)
            session.state_json = {"pending_input": {"id": "test", "target_run_id": source.id, "version": 1}}
            await database.execute(update(PlatformRun).where(PlatformRun.id == source.id)
                                   .values(lease_expires_at=datetime.utcnow() - timedelta(seconds=1)))
        await repository.cancel_stale_run()
        final = await repository.get_run("queue-test-owner", source.id)
        session = await repository.get_session("queue-test-owner", source.session_id)
        history = await events(source.id)
        assert final.status == "cancelled" and final.lease_owner is None and final.lease_expires_at is None
        assert session.state_json["pending_input"] is None
        assert [event["type"] for event in history][-2:] == ["blocks.reset", "run.cancelled"]
        return {"status": final.status, "attempt": claimed.attempt, "lease_cleared": True, "pending_cleared": True}

    class FastExecutor:
        async def execute(self, payload, context):
            return {"blocks": [{"id": "answer", "type": "text", "text": "synthetic executor"}]}

    def settings(concurrency=3):
        return load_settings().model_copy(update={"worker_concurrency": concurrency, "worker_lease_seconds": 15,
                                                   "worker_poll_interval_seconds": 0.01, "ai_tracing_enabled": False})

    async def worker_lanes(single=False):
        blocked = asyncio.Event()

        class SlowExecutor:
            async def execute(self, payload, context):
                await blocked.wait()
                return {"blocks": []}

        registry = CapabilityRegistry()
        registry.register("analytics.query", FastExecutor() if single else SlowExecutor())
        registry.register("knowledge.query", FastExecutor())
        analytics = [await seed("analytics.query") for _ in range(2)]
        knowledge = [await seed() for _ in range(2)]
        worker = RunWorker(repository, registry, settings(1 if single else 3))
        started = time.monotonic()
        running = asyncio.create_task(worker.run_forever())
        try:
            for iteration in range(150):
                targets = analytics + knowledge if single else knowledge
                snapshots = [await repository.get_run("queue-test-owner", run.id) for run in targets]
                if all(run.status == "completed" for run in snapshots):
                    break
                await asyncio.sleep(0.01)
            duration = time.monotonic() - started
            assert all(run.status == "completed" for run in snapshots), "Lane completion timeout"
            if not single:
                assert duration < 1, "General lane blocked over 1 second"
                assert not blocked.is_set()
            return {"concurrency": 1 if single else 3, "completion_seconds": duration,
                    "completed": len(snapshots), "analytics_blocked": not single,
                    "channels": [(await events(run.id))[1]["payload"]["channel"] for run in targets]}
        finally:
            running.cancel()
            await asyncio.gather(running, return_exceptions=True)

    async def heartbeat():
        class LongExecutor:
            async def execute(self, payload, context):
                await asyncio.sleep(11.3)
                return {"blocks": []}

        registry = CapabilityRegistry()
        registry.register("knowledge.query", LongExecutor())
        await seed()
        worker = RunWorker(repository, registry, settings())
        claimed = await repository.claim_next_run(worker._worker_id, analytics=False)
        execution = asyncio.create_task(worker._execute_run(claimed))
        leases = [claimed.lease_expires_at.isoformat()]
        competing = []
        try:
            while not execution.done():
                await asyncio.sleep(1)
                current = await repository.get_run("queue-test-owner", claimed.id)
                if current.lease_expires_at:
                    leases.append(current.lease_expires_at.isoformat())
                    competing.append(await repository.claim_next_run("competing-worker", analytics=False))
            await execution
            final = await repository.get_run("queue-test-owner", claimed.id)
            assert len(set(leases)) >= 3 and all(run is None for run in competing)
            assert final.status == "completed" and final.attempt == 1
            return {"distinct_lease_expiries": sorted(set(leases)), "competitor_claims": 0, "attempt": final.attempt, "status": final.status}
        finally:
            if not execution.done():
                execution.cancel()
            await asyncio.gather(execution, return_exceptions=True)

    async def idempotency_race():
        barrier = asyncio.Barrier(2)
        raced = 0
        integrity_errors = []

        class RaceSession(AsyncSession):
            async def scalar(self, statement, *arguments, **keywords):
                nonlocal raced
                value = await super().scalar(statement, *arguments, **keywords)
                if value is None and raced < 2 and "platform_runs.idempotency_key =" in str(statement):
                    raced += 1
                    await barrier.wait()
                return value

        def record_error(context):
            if getattr(context.original_exception, "args", (None,))[0] == 1062:
                integrity_errors.append(1062)

        event.listen(engine.sync_engine, "handle_error", record_error)
        racing = PlatformRepository(async_sessionmaker(engine, class_=RaceSession, expire_on_commit=False), 15, 3)
        sessions = [await repository.create_session("queue-test-owner", RunMode.KNOWLEDGE) for _ in range(2)]
        key = str(uuid.uuid4())

        async def submit(index):
            try:
                run, created = await racing.create_run(owner_id="queue-test-owner", session_id=sessions[index].id,
                    mode=RunMode.KNOWLEDGE, capability_id="knowledge.query", input_value={"query": "query-" + str(index)}, idempotency_key=key)
                return {"status": 200, "run_id": run.id, "created": created}
            except PlatformError as error:
                return {"status": error.status_code, "code": error.code}

        try:
            results = await asyncio.gather(submit(0), submit(1))
        finally:
            event.remove(engine.sync_engine, "handle_error", record_error)
        async with factory() as database:
            count = await database.scalar(select(func.count()).select_from(PlatformRun))
        assert sorted(result["status"] for result in results) == [200, 409]
        assert next(result for result in results if result["status"] == 409)["code"] == "IDEMPOTENCY_CONFLICT"
        assert count == 1 and integrity_errors == [1062], "Unique constraint race not exercised"
        return {"results": results, "database_integrity_errors": integrity_errors, "row_count": count,
                "synchronization": "barrier after both real SELECTs returned no prior idempotency row"}

    async def session_busy():
        session = await repository.create_session("queue-test-owner", RunMode.KNOWLEDGE)

        async def submit():
            try:
                run, _ = await repository.create_run(owner_id="queue-test-owner", session_id=session.id,
                    mode=RunMode.KNOWLEDGE, capability_id="knowledge.query", input_value={"query": "same session"}, idempotency_key=str(uuid.uuid4()))
                return {"status": 200, "run_id": run.id}
            except PlatformError as error:
                return {"status": error.status_code, "code": error.code}

        results = await asyncio.gather(submit(), submit())
        async with factory() as database:
            count = await database.scalar(select(func.count()).select_from(PlatformRun))
        assert sorted(result["status"] for result in results) == [200, 409] and count == 1
        assert next(result for result in results if result["status"] == 409)["code"] == "SESSION_BUSY"
        return {"results": results, "run_count": count, "real_row_locks": True}

    async def pending_block():
        source = await seed("knowledge.query")
        claimed = await repository.claim_next_run("waiting-worker", analytics=False)
        await repository.await_input(claimed.id, "waiting-worker", claimed.attempt,
                                    interaction_id="pending", question="choose", source="service", blocks=[])
        before = await repository.get_session("queue-test-owner", source.session_id)
        try:
            await repository.create_run(owner_id="queue-test-owner", session_id=source.session_id,
                mode=RunMode.SERVICE, capability_id="customer_service.turn", input_value={"query": "new request"}, idempotency_key=str(uuid.uuid4()))
        except PlatformError as error:
            assert error.code == "PENDING_SERVICE_INPUT" and error.status_code == 409
        else:
            raise AssertionError("Pending input did not block new service run")
        after = await repository.get_session("queue-test-owner", source.session_id)
        async with factory() as database:
            count = await database.scalar(select(func.count()).select_from(PlatformRun))
        assert count == 1 and before.state_json == after.state_json and before.version == after.version
        return {"run_count": count, "pending_unchanged": True, "session_version_unchanged": True}

    async def abandon_then_complete():
        source = await seed()
        claimed = await repository.claim_next_run("waiting-worker", analytics=False)
        await repository.await_input(claimed.id, "waiting-worker", claimed.attempt,
                                    interaction_id="pending", question="choose", source="service", blocks=[])
        await repository.mark_input_abandoned("queue-test-owner", source.session_id, "pending", 1)
        pending = (await repository.get_session("queue-test-owner", source.session_id)).state_json.get("pending_input")
        next_run, _ = await repository.create_run(owner_id="queue-test-owner", session_id=source.session_id,
            mode=RunMode.SERVICE, capability_id="customer_service.turn", input_value={"query": "new request"}, idempotency_key=str(uuid.uuid4()))
        next_claim = await repository.claim_next_run("new-worker", analytics=False)
        assert next_claim.id == next_run.id and pending is None
        await finish(next_claim, "new-worker")
        final = await repository.get_run("queue-test-owner", next_run.id)
        assert final.status == "completed"
        return {"pending_cleared": True, "new_run_completed": True, "run_id": final.id}

    async def case_lifecycle():
        cases = CaseRepository(factory)
        session = await repository.create_session("queue-test-owner", RunMode.AUTO)
        created = await cases.create("queue-test-owner", session.id, str(uuid.uuid4()))
        source, _ = await repository.create_run(owner_id="queue-test-owner", session_id=session.id, mode=RunMode.AUTO,
            capability_id="orchestration.auto", input_value={"query": "synthetic case answer", "case_id": created["case_id"],
            "expected_case_version": created["version"]}, idempotency_key=str(uuid.uuid4()))
        claimed = await repository.claim_next_run("case-worker", analytics=False)
        await repository.complete_run(source.id, "case-worker", claimed.attempt,
            {"blocks": [{"id": "answer", "type": "text", "text": "synthetic answer"}], "outcomes": [{"status": "succeeded"}]})
        answered = await cases.get("queue-test-owner", created["case_id"])
        confirmed = await cases.command("queue-test-owner", created["case_id"], "confirm", {
            "expected_case_version": answered["version"], "answer_run_id": source.id, "idempotency_key": str(uuid.uuid4())})
        closed = await cases.command("queue-test-owner", created["case_id"], "close", {
            "expected_case_version": confirmed["version"], "reason": "archived_resolved", "idempotency_key": str(uuid.uuid4())})
        final = await cases.get("queue-test-owner", created["case_id"])
        assert [created["status"], answered["status"], confirmed["status"], closed["status"]] == ["open", "answered", "resolved", "closed"]
        assert final["status"] == "closed" and final["session_id"] == session.id
        return {"states": [created, answered, confirmed, closed], "readback": final, "synthetic_answer_not_model_quality_evidence": True}

    async def cancellation_with_case(stale=False):
        queued = await seed()
        await repository.cancel_run("queue-test-owner", queued.id)
        assert (await repository.get_run("queue-test-owner", queued.id)).status == "cancelled"
        cases = CaseRepository(factory)
        session = await repository.create_session("queue-test-owner", RunMode.AUTO)
        case = await cases.create("queue-test-owner", session.id, str(uuid.uuid4()))
        source, _ = await repository.create_run(owner_id="queue-test-owner", session_id=session.id, mode=RunMode.AUTO,
            capability_id="orchestration.auto", input_value={"query": "wait", "case_id": case["case_id"],
            "expected_case_version": case["version"]}, idempotency_key=str(uuid.uuid4()))
        claimed = await repository.claim_next_run("waiting-worker", analytics=False)
        await repository.await_input(source.id, "waiting-worker", claimed.attempt, interaction_id="input", question="choose", source="auto")
        if stale:
            async with factory() as database, database.begin():
                await database.execute(update(PlatformRun).where(PlatformRun.id == source.id).values(status="cancelling",
                    lease_owner="expired-worker", lease_expires_at=datetime.utcnow() - timedelta(seconds=1)))
            await repository.cancel_stale_run()
        else:
            await repository.cancel_run("queue-test-owner", source.id)
        final = await repository.get_run("queue-test-owner", source.id)
        session = await repository.get_session("queue-test-owner", source.session_id)
        case = await cases.get("queue-test-owner", case["case_id"])
        history = await events(source.id)
        assert final.status == "cancelled" and session.state_json.get("pending_input") is None
        assert final.lease_owner is None and final.lease_expires_at is None and case["status"] == "open"
        assert [event["type"] for event in history][-2:] == ["blocks.reset", "run.cancelled"]
        return {"queued_cancelled": True, "waiting_cancelled": final.status == "cancelled", "case_status": case["status"],
                "pending_cleared": True, "lease_cleared": True, "events": history}

    async def running_cancel():
        began = asyncio.Event()
        released = asyncio.Event()

        class StreamingExecutor:
            async def execute(self, payload, context):
                from zhanggui.orchestration.delivery import TextDelivery
                from unittest.mock import AsyncMock
                try:
                    async with TextDelivery("answer", AsyncMock(), True) as delivery:
                        await delivery.append("first committed text")
                        began.set()
                        await asyncio.Event().wait()
                finally:
                    released.set()

        registry = CapabilityRegistry()
        registry.register("knowledge.query", StreamingExecutor())
        await seed()
        worker = RunWorker(repository, registry, settings())
        claimed = await repository.claim_next_run(worker._worker_id, analytics=False)
        execution = asyncio.create_task(worker._execute_run(claimed))
        try:
            await asyncio.wait_for(began.wait(), 3)
            started = time.monotonic()
            cancellation = await repository.cancel_run("queue-test-owner", claimed.id)
            assert cancellation.status == "cancelling"
            await asyncio.wait_for(execution, 3)
            elapsed = time.monotonic() - started
            final = await repository.get_run("queue-test-owner", claimed.id)
            history = await events(claimed.id)
            cancellation_index = next(index for index, item in enumerate(history) if item["type"] == "run.cancellation_requested")
            assert final.status == "cancelled" and released.is_set() and elapsed <= 1.2
            assert all(item["type"] not in {"content.delta", "content.completed", "block.upsert"} for item in history[cancellation_index + 1:])
            return {"immediate_status": cancellation.status, "terminal": final.status, "elapsed_seconds": elapsed,
                    "executor_released": released.is_set(), "events": history}
        finally:
            if not execution.done():
                execution.cancel()
            await asyncio.gather(execution, return_exceptions=True)

    async def shutdown():
        started = asyncio.Event()
        closed = asyncio.Event()

        class BlockingExecutor:
            async def execute(self, payload, context):
                started.set()
                try:
                    await asyncio.Event().wait()
                finally:
                    closed.set()

        registry = CapabilityRegistry()
        registry.register("knowledge.query", BlockingExecutor())
        await seed()
        worker = RunWorker(repository, registry, settings())
        first = await repository.claim_next_run(worker._worker_id, analytics=False)
        execution = asyncio.create_task(worker._execute_run(first))
        await asyncio.wait_for(started.wait(), 3)
        execution.cancel()
        await asyncio.gather(execution, return_exceptions=True)
        snapshot = await repository.get_run("queue-test-owner", first.id)
        history = await events(first.id)
        assert closed.is_set() and snapshot.status == "running"
        assert not any(item["type"] in {"run.cancellation_requested", "run.cancelled"} for item in history)
        async with factory() as database, database.begin():
            await database.execute(update(PlatformRun).where(PlatformRun.id == first.id).values(lease_expires_at=datetime.utcnow() - timedelta(seconds=1)))
        takeover = await repository.claim_next_run("replacement-worker", analytics=False)
        await finish(takeover, "replacement-worker")
        assert takeover.attempt == 2
        return {"shutdown_state": snapshot.status, "user_cancellation_not_recorded": True, "replacement_attempt": takeover.attempt,
                "replacement_completed": (await repository.get_run("queue-test-owner", first.id)).status == "completed"}

    async def delivery_batching():
        run = await seed()
        claimed = await repository.claim_next_run("delivery-worker", analytics=False)
        batches = []
        persistence_started = asyncio.Event()
        release = asyncio.Event()

        class RecordingRepository:
            async def append_delivery_batch(self, *arguments):
                batches.append(len(arguments[-1]))
                persistence_started.set()
                await release.wait()
                await repository.append_delivery_batch(*arguments)

        buffer = EventBuffer(RecordingRepository(), claimed, "delivery-worker")

        async def produce():
            for index in range(80):
                await buffer.emit("content.delta", {"block_id": "answer", "version": index + 1,
                                  "offset": index, "offset_unit": "codepoint", "text": "中"})
                if index == 0:
                    await persistence_started.wait()

        producer = asyncio.create_task(produce())
        try:
            await asyncio.wait_for(persistence_started.wait(), 2)
            await asyncio.sleep(0.05)
            assert buffer.window == 0.1 and buffer.queue.maxsize == 64
            assert buffer.queue.qsize() == 64 and not producer.done()
            release.set()
            await asyncio.wait_for(producer, 5)
            await asyncio.wait_for(buffer.flush(), 5)
            stored = await repository.get_run("queue-test-owner", run.id)
            history = await events(run.id)
            delivered = [item for item in history if item["type"] == "content.delta"]
            assert len(delivered) == 80 and sum(batches) == 80 and max(batches) <= 32
            assert stored.result_json["blocks"][0]["text"] == "中" * 80
            return {"events": len(delivered), "batch_sizes": batches, "window_seconds": buffer.window,
                    "queue_capacity": buffer.queue.maxsize, "producer_backpressure_observed": True}
        finally:
            release.set()
            producer.cancel()
            await asyncio.gather(producer, return_exceptions=True)
            await buffer.close()

    async def delivery_versions():
        run = await seed()
        claimed = await repository.claim_next_run("delivery-worker", analytics=False)

        async def append(kind, payload):
            await repository.append_delivery_batch(run.id, "delivery-worker", claimed.attempt, [(kind, payload)])

        first = {"block_id": "answer", "version": 1, "offset": 0, "offset_unit": "codepoint", "text": "中文😀"}
        await append("content.delta", first)
        await append("content.delta", first)
        await append("content.delta", {**first, "version": 2, "offset": 3, "text": "继续"})
        before = await repository.get_run("queue-test-owner", run.id)
        before_events = await events(run.id)
        errors = []
        for kind, payload in [("content.delta", {**first, "version": 3, "offset": 2}),
                              ("content.completed", {"block_id": "answer", "version": 3})]:
            try:
                await append(kind, payload)
                raise AssertionError("Invalid delivery unexpectedly persisted")
            except PlatformError as error:
                errors.append([error.status_code, error.code])
        after = await repository.get_run("queue-test-owner", run.id)
        assert errors == [[409, "DELIVERY_CONFLICT"], [500, "DELIVERY_INVALID"]]
        assert before.result_json == after.result_json and before_events == await events(run.id)
        assert after.result_json["blocks"][0]["text"] == "中文😀继续"
        return {"text": after.result_json["blocks"][0]["text"], "errors": errors,
                "rejected_transactions_rolled_back": True, "duplicate_version_ignored": True}

    async def delivery_budget():
        run = await seed()
        claimed = await repository.claim_next_run("delivery-worker", analytics=False)
        buffer = EventBuffer(repository, claimed, "delivery-worker", window=0.001)
        payload = {"block_id": "answer", "version": 1, "offset": 0, "text": "中文😀"}
        payload["text"] += "a" * (256 * 1024 - len(json.dumps(payload, ensure_ascii=False).encode("utf-8")))
        try:
            assert len(json.dumps(payload, ensure_ascii=False).encode("utf-8")) == 256 * 1024
            await buffer.emit("content.delta", payload, wait=True)
            try:
                await buffer.emit("content.delta", {**payload, "text": payload["text"] + "a"}, wait=True)
                raise AssertionError("Oversized delta accepted")
            except PlatformError as error:
                assert error.status_code == 422 and error.code == "DELIVERY_TOO_LARGE"
            large_block = {"id": "large", "type": "text", "text": "中" * 100000}
            before = await events(run.id)
            for kind in ("block.upsert", "content.completed"):
                await buffer.emit(kind, {"block_id": "large", "version": 1, "block": large_block}, wait=True)
            assert await events(run.id) == before
        finally:
            await buffer.close()
        await repository.complete_run(run.id, "delivery-worker", claimed.attempt, {"blocks": []})

        class LargeExecutor:
            async def execute(self, payload, context):
                async def guard():
                    return None
                await publish_blocks([large_block], guard)
                return {"blocks": [large_block]}

        registry = CapabilityRegistry()
        registry.register("knowledge.query", LargeExecutor())
        next_run = await seed()
        worker = RunWorker(repository, registry, settings().model_copy(update={"progressive_delivery_enabled": True}))
        await worker._execute_run(await repository.claim_next_run(worker._worker_id, analytics=False))
        final = await repository.get_run("queue-test-owner", next_run.id)
        assert final.status == "completed" and final.result_json["blocks"] == [large_block]
        return {"accepted_payload_bytes": 256 * 1024, "rejected_payload_bytes": 256 * 1024 + 1,
                "oversized_completed_and_upsert_deferred": True, "worker_final_snapshot_complete": True,
                "final_text_characters": len(final.result_json["blocks"][0]["text"])}

    try:
        await scenario("TC-EB-01", delivery_batching)
        await scenario("TC-EB-02", delivery_versions)
        await scenario("TC-EB-03", delivery_budget)
        await scenario("TC-QS-03", contention)
        await scenario("TC-QS-04", fifo)
        await scenario("TC-QS-01", lanes)
        await scenario("TC-QS-06", metrics)
        await scenario("TC-QS-02", worker_lanes)
        await scenario("TC-QS-05", lambda: worker_lanes(single=True))
        await scenario("TC-LR-01", heartbeat)
        await scenario("TC-LR-02+TC-LR-03", takeover)
        await scenario("TC-LR-04.partial", stale_cancel)
        await scenario("TC-IC-02.concurrent", idempotency_race)
        await scenario("TC-IC-03", session_busy)
        await scenario("TC-HI-02", pending_block)
        await scenario("TC-HI-04", abandon_then_complete)
        await scenario("TC-HI-05", case_lifecycle)
        await scenario("TC-IC-04", cancellation_with_case)
        await scenario("TC-LR-04", lambda: cancellation_with_case(stale=True))
        await scenario("TC-IC-05", running_cancel)
        await scenario("TC-IC-07", shutdown)
    finally:
        await engine.dispose()
    report["counts"] = {status: sum(check["status"] == status for check in report["checks"]) for status in ("passed", "failed")}
    report["status"] = "passed" if report["counts"]["failed"] == 0 and report["checks"] else "failed"
    print(json.dumps(report, ensure_ascii=False, default=str), flush=True)


asyncio.run(main())
