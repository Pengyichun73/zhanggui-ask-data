import argparse
import asyncio
import json
import subprocess
import uuid
from pathlib import Path


async def inside(token, race_only=False):
    from datetime import datetime, timedelta

    from sqlalchemy import delete, select, update

    from zhanggui.capabilities.registry import RunMode
    from zhanggui.core.config import Settings
    from zhanggui.core.database import create_database_engine, create_session_factory
    from zhanggui.core.errors import PlatformError
    from zhanggui.storage.models import PlatformMessage, PlatformRun, PlatformRunEvent, PlatformSession, utc_now_naive
    from zhanggui.storage.repository import PlatformRepository
    from zhanggui.unified.models import CaseCommand, CaseEvent, ServiceCase
    from zhanggui.unified.repository import CaseRepository, finish_case

    uuid.UUID(token)
    owner = "cancel-verify-" + token
    engine = create_database_engine(Settings())
    sessions = create_session_factory(engine)
    repository = PlatformRepository(sessions, 60)
    worker_id = "synthetic-cancel-worker"
    checks = []

    def passed(name):
        checks.append(name)
        print(json.dumps({"check": name, "passed": True}), flush=True)

    async def make(mode="knowledge", status="running"):
        record = await repository.create_session(owner, RunMode(mode))
        payload = {"query": "合成取消验收，不调用真实业务", "artifact_ids": []}
        if mode == "auto":
            case = await CaseRepository(sessions).create(owner, record.id, str(uuid.uuid4()))
            payload.update(case_id=case["case_id"], expected_case_version=case["version"])
        capability = {"knowledge": "knowledge.query", "analytics": "analytics.query", "service": "customer_service.turn", "auto": "orchestration.auto"}[mode]
        run, _ = await repository.create_run(owner_id=owner, session_id=record.id, mode=RunMode(mode),
            capability_id=capability, input_value=payload, idempotency_key=str(uuid.uuid4()))
        async with sessions() as database, database.begin():
            await database.execute(update(PlatformRun).where(PlatformRun.id == run.id).values(
                status=status, attempt=1, lease_owner=worker_id,
                lease_expires_at=utc_now_naive() + timedelta(minutes=10)))
        return await repository.get_run(owner, run.id)

    async def events(run_id):
        async with sessions() as database:
            rows = (await database.scalars(select(PlatformRunEvent).where(PlatformRunEvent.run_id == run_id)
                                           .order_by(PlatformRunEvent.sequence))).all()
            return [(row.event_type, row.payload_json) for row in rows]

    async def assert_cancelled(run):
        latest = await repository.get_run(owner, run.id)
        assert latest.status == "cancelled" and latest.result_json is None
        assert latest.lease_owner is None and latest.lease_expires_at is None
        kinds = [kind for kind, _ in await events(run.id)]
        assert kinds.count("run.cancelled") == 1 and "blocks.reset" in kinds
        assert "run.completed" not in kinds and "run.failed" not in kinds
        detail = await repository.get_session_detail(owner, run.session_id)
        assert not detail.get("pending_input")
        if run.mode == "auto":
            case = await CaseRepository(sessions).get(owner, run.input_json["case_id"])
            assert case["status"] == "open"

    async def denied(operation):
        try:
            await operation
        except PlatformError as error:
            assert error.code == "WORKER_LEASE_LOST"
        else:
            raise AssertionError("Stale or cancelled writer was accepted")

    try:
        for cancel_first in [True, False]:
            run = await make()
            entered, release = asyncio.Event(), asyncio.Event()
            original_lock = repository._lock_session_for_run

            async def gated_lock(database, run_id):
                await original_lock(database, run_id)
                if asyncio.current_task().get_name() == "first-transaction":
                    entered.set()
                    await release.wait()

            repository._lock_session_for_run = gated_lock
            operations = [lambda: repository.cancel_run(owner, run.id),
                          lambda: repository.complete_run(run.id, worker_id, 1, {"blocks": [{"type": "text", "text": "合成完整结果"}]})]
            if not cancel_first:
                operations.reverse()
            first = asyncio.create_task(operations[0](), name="first-transaction")
            second = None
            try:
                await asyncio.wait_for(entered.wait(), 10)
                second = asyncio.create_task(operations[1]())
                await asyncio.sleep(0.05)
                assert not first.done() and not second.done()
                release.set()
                await asyncio.wait_for(asyncio.gather(first, second), 20)
            finally:
                release.set()
                for task in [first, second]:
                    if task is not None and not task.done():
                        task.cancel()
                        await asyncio.gather(task, return_exceptions=True)
                repository._lock_session_for_run = original_lock
            latest = await repository.get_run(owner, run.id)
            assert latest.status == ("cancelled" if cancel_first else "completed")
            passed("concurrent_" + ("cancel" if cancel_first else "completion") + "_transaction_wins")
        if race_only:
            return
        for mode in ["knowledge", "analytics", "service", "auto"]:
            for outcome in ["complete", "fail", "waiting"]:
                run = await make(mode)
                await repository.cancel_run(owner, run.id)
                if outcome == "complete":
                    assert await repository.complete_run(run.id, worker_id, 1, {"blocks": [{"type": "text", "text": "不可成功"}]}) == "cancelled"
                elif outcome == "fail":
                    assert await repository.fail_run(run.id, worker_id, 1, "SYNTHETIC", "不可覆盖取消") == "cancelled"
                else:
                    assert await repository.await_input(run.id, worker_id, 1, interaction_id="synthetic", question="不得等待", source=mode) is False
                await repository.cancel_run(owner, run.id)
                await assert_cancelled(run)
                passed(mode + "_cancel_wins_" + outcome)

            run = await make(mode)
            result = {"blocks": [{"type": "text", "text": "合成已完成结果"}]}
            if mode == "auto":
                result.update(outcomes=[{"goal": "order", "status": "succeeded", "evidence_ids": []}], case_status="answered")
            assert await repository.complete_run(run.id, worker_id, 1, result) == "completed"
            assert (await repository.cancel_run(owner, run.id)).status == "completed"
            assert all(kind != "run.cancelled" for kind, _ in await events(run.id))
            passed(mode + "_completion_wins")

        run = await make(status="queued")
        await repository.cancel_run(owner, run.id)
        await assert_cancelled(run)
        passed("queued_cancelled_without_execution")

        run = await make()
        block = {"block_id": "knowledge:0", "version": 1, "order": 0, "offset": 0,
                 "offset_unit": "codepoint", "text": "不得重放的合成正文"}
        await repository.append_delivery_batch(run.id, worker_id, 1, [("content.delta", block)])
        await repository.cancel_run(owner, run.id)
        await denied(repository.append_delivery_batch(run.id, worker_id, 1, [("content.delta", {**block, "version": 2})]))
        await repository.cancel_claimed_run(run.id, worker_id, 1)
        await assert_cancelled(run)
        _, replay = await repository.get_run_and_events(owner, run.id, 0)
        assert all(row.event_type != "content.delta" and "不得重放" not in json.dumps(row.payload_json, ensure_ascii=False) for row in replay)
        audit = await events(run.id)
        assert any(kind == "content.delta" for kind, _ in audit)
        assert [row.sequence for row in replay] == list(range(1, len(audit) + 1))
        passed("late_publish_rejected_replay_sanitized_audit_retained")

        for mode in ["knowledge", "analytics", "service", "auto"]:
            run = await make(mode)
            await repository.await_input(run.id, worker_id, 1, interaction_id="opaque", question="合成问题", source=mode,
                                         blocks=[{"type": "text", "text": "失效的等待正文"}])
            await repository.mark_input_abandoned(owner, run.session_id, "opaque", 1)
            await assert_cancelled(run)
            history = await repository.list_messages(owner, run.session_id, 20, None)
            assert all(item["role"] != "assistant" for item in history["items"])
            try:
                await repository.mark_input_abandoned(owner, run.session_id, "opaque", 1)
            except PlatformError as error:
                assert error.code == "STALE_INPUT"
            else:
                raise AssertionError("Abandoned interaction reused")
            passed(mode + "_abandon_fenced_and_history_filtered")

        run = await make()
        async with sessions() as database, database.begin():
            await database.execute(update(PlatformRun).where(PlatformRun.id == run.id).values(attempt=2))
        await denied(repository.complete_run(run.id, worker_id, 1, {"blocks": []}))
        await denied(repository.cancel_claimed_run(run.id, worker_id, 1))
        passed("old_attempt_cannot_complete_or_cancel")

        for recovery in ["claim", "reaper"]:
            run = await make("analytics")
            await repository.cancel_run(owner, run.id)
            async with sessions() as database, database.begin():
                await database.execute(update(PlatformRun).where(PlatformRun.id == run.id).values(
                    lease_expires_at=utc_now_naive() - timedelta(seconds=1),
                    created_at=datetime(1001, 1, 1), updated_at=datetime(1001, 1, 1)))
            if recovery == "claim":
                assert await repository.claim_next_run("recovery-worker", analytics=True) is None
            else:
                recovered = await repository.cancel_stale_run()
                assert recovered.id == run.id
            await assert_cancelled(run)
            assert (await repository.get_run(owner, run.id)).attempt == 1
            passed("expired_cancel_" + recovery + "_does_not_reexecute")

        run = await make("auto")
        await repository.cancel_run(owner, run.id)
        await repository.cancel_claimed_run(run.id, worker_id, 1)
        case_id = run.input_json["case_id"]
        before = await CaseRepository(sessions).get(owner, case_id)
        await repository.cancel_run(owner, run.id)
        assert (await CaseRepository(sessions).get(owner, case_id))["version"] == before["version"]
        await repository.create_run(owner_id=owner, session_id=run.session_id, mode=RunMode("auto"),
            capability_id="orchestration.auto", input_value={"query": "后续合成任务", "case_id": case_id,
                "expected_case_version": before["version"]}, idempotency_key=str(uuid.uuid4()))
        before = await CaseRepository(sessions).get(owner, case_id)
        async with sessions() as database, database.begin():
            await finish_case(database, run, "open")
        after = await CaseRepository(sessions).get(owner, case_id)
        assert after["version"] == before["version"], "Repeated finalization changed case version"
        passed("repeat_cancel_and_superseded_case_finalization_are_safe")
    finally:
        async with sessions() as database, database.begin():
            run_ids = select(PlatformRun.id).where(PlatformRun.owner_id == owner)
            session_ids = select(PlatformSession.id).where(PlatformSession.owner_id == owner)
            case_ids = select(ServiceCase.id).where(ServiceCase.owner_id == owner)
            for model, condition in [
                (CaseEvent, CaseEvent.case_id.in_(case_ids)), (CaseCommand, CaseCommand.owner_id == owner),
                (ServiceCase, ServiceCase.owner_id == owner), (PlatformRunEvent, PlatformRunEvent.run_id.in_(run_ids)),
                (PlatformMessage, PlatformMessage.session_id.in_(session_ids)), (PlatformRun, PlatformRun.owner_id == owner),
                (PlatformSession, PlatformSession.owner_id == owner),
            ]:
                await database.execute(delete(model).where(condition))
        await engine.dispose()
        print(json.dumps({"checks_passed": len(checks), "cleaned": True}), flush=True)


def main():
    parser = argparse.ArgumentParser(description="真实平台 MySQL 取消协议验收；仅创建并清理专属平台记录。")
    parser.add_argument("--execute", action="store_true")
    parser.add_argument("--inside", help=argparse.SUPPRESS)
    parser.add_argument("--race-only", action="store_true")
    args = parser.parse_args()
    if args.inside:
        asyncio.run(inside(args.inside, args.race_only))
        return
    if not args.execute:
        parser.error("需要显式 --execute，且先暂停本项目 Worker。")
    state = subprocess.check_output(["docker", "inspect", "zhanggui-offline-worker-1", "--format", "{{.State.Running}}"], text=True).strip()
    if state != "false":
        parser.error("请暂停本项目 Worker 后再执行故障注入。")
    subprocess.run(["docker", "exec", "-i", "zhanggui-offline-api-1", "python", "-", "--inside", str(uuid.uuid4()),
                    *(["--race-only"] if args.race_only else [])],
                   input=Path(__file__).read_bytes(), check=True, timeout=300)


if __name__ == "__main__":
    main()
