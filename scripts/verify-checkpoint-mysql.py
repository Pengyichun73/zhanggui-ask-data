import argparse
import asyncio
import json
import subprocess
import uuid
from pathlib import Path


async def inside(phase, token):
    if phase not in {"prepare", "verify", "interrupt", "resume", "cleanup"}:
        raise ValueError("Unknown checkpoint verification phase")
    from datetime import timedelta
    from types import SimpleNamespace
    from typing import TypedDict

    from langgraph.checkpoint.base import empty_checkpoint
    from langgraph.graph import END, START, StateGraph
    from langgraph.types import Command, interrupt
    from sqlalchemy import delete, event, update

    from zhanggui.core.config import Settings
    from zhanggui.core.database import create_database_engine, create_session_factory
    from zhanggui.core.errors import PlatformError
    from zhanggui.service.checkpoints import SqlCheckpointSaver
    from zhanggui.storage.repository import PlatformRepository
    from zhanggui.storage.models import PlatformMessage, PlatformRun, PlatformRunEvent, PlatformSession, ServiceCheckpoint, ServiceCheckpointWrite, utc_now_naive

    uuid.UUID(token)
    prefix = "checkpoint-verify-" + token
    owner = prefix
    session_id = str(uuid.uuid5(uuid.UUID(token), "session"))
    run_id = str(uuid.uuid5(uuid.UUID(token), "run"))
    threads = [prefix, prefix + ":thread", prefix + ":Thread", prefix + ":thread ", prefix + ":graph"]
    engine = create_database_engine(Settings())
    sessions = create_session_factory(engine)
    context = SimpleNamespace(run_id=run_id, worker_id="checkpoint-verify-worker", attempt=1)
    checks = []

    def config(thread=prefix, namespace="", checkpoint_id=None):
        result = {"thread_id": thread, "checkpoint_ns": namespace}
        if checkpoint_id is not None:
            result["checkpoint_id"] = checkpoint_id
        return {"configurable": result}

    def checkpoint(identifier, value):
        result = empty_checkpoint()
        result["id"] = identifier
        result["channel_values"] = {"value": value}
        result["channel_versions"] = {"value": 1}
        return result

    async def set_run(**changes):
        async with sessions() as session, session.begin():
            await session.execute(update(PlatformRun).where(PlatformRun.id == run_id, PlatformRun.owner_id == owner).values(**changes))

    async def count_writes(saved):
        restored = await SqlCheckpointSaver(sessions).aget_tuple(saved)
        return restored.pending_writes

    try:
        if phase == "prepare":
            async with sessions() as session, session.begin():
                session.add(PlatformSession(id=session_id, owner_id=owner, title="Checkpoint verification", mode="service"))
                await session.flush()
                session.add(PlatformRun(id=run_id, session_id=session_id, owner_id=owner, mode="service",
                    capability_id="customer_service.turn", status="running", input_json={}, idempotency_key=prefix,
                    attempt=1, lease_owner=context.worker_id, lease_expires_at=utc_now_naive() + timedelta(hours=1)))
            checks.append("isolated_fixture_created")
        elif phase == "verify":
            writer = SqlCheckpointSaver(sessions, context)
            saved = await writer.aput(config(), checkpoint("001", "initial"), {"topic": "retain"}, {})
            writes = [("field-" + str(index), index) for index in range(65)]
            await writer.aput_writes(saved, [*writes, ("__error__", "old")], "batch", "z")
            await writer.aput_writes(saved, [(name, "duplicate") for name, _ in writes] + [("__error__", "new")], "batch", "z")
            restored = await count_writes(saved)
            assert len(restored) == 66
            assert {name: value for _, name, value in restored} == dict(writes, __error__="new")
            checks.append("multi_batch_positive_preserved_negative_updated")

            for thread, namespace in [(threads[1], "Graph"), (threads[1], "graph"), (threads[2], "Graph"), (threads[3], "Graph")]:
                current = await writer.aput(config(thread, namespace), checkpoint("001", [thread, namespace]), {}, {})
                await writer.aput_writes(current, [("value", "upper")], "Task")
                await writer.aput_writes(current, [("value", "lower")], "task")
            for thread, namespace in [(threads[1], "Graph"), (threads[1], "graph"), (threads[2], "Graph"), (threads[3], "Graph")]:
                restored_row = await writer.aget_tuple(config(thread, namespace))
                assert restored_row.checkpoint["channel_values"]["value"] == [thread, namespace]
                assert restored_row.pending_writes == [("Task", "value", "upper"), ("task", "value", "lower")]
            checks.append("namespace_thread_task_case_and_trailing_space_isolated")

            long_namespace = "子图:" * 300
            early = config(prefix, long_namespace, "001")
            await writer.aput_writes(early, [("__resume__", {"answer": "中文😀"})], "early")
            await writer.aput(config(prefix, long_namespace), checkpoint("001", "later"), {}, {})
            assert (await writer.aget_tuple(early)).pending_writes == [("early", "__resume__", {"answer": "中文😀"})]
            await writer.aput(config(), checkpoint("002", "latest"), {"topic": "other"}, {})
            assert [row.checkpoint["id"] async for row in writer.alist(config(), limit=1)] == ["002"]
            assert [row.checkpoint["id"] async for row in writer.alist(config(), filter={"topic": "retain"}, limit=1)] == ["001"]
            checks.append("early_writes_unicode_metadata_filter_and_limit")

            for operation in ["writes", "delete"]:
                calls = 0

                def fail_second(connection, cursor, statement, parameters, execution, executemany):
                    nonlocal calls
                    relevant = statement.lstrip().upper().startswith("INSERT INTO SERVICE_CHECKPOINT_WRITES") if operation == "writes" else statement.lstrip().upper().startswith("DELETE FROM SERVICE_CHECKPOINT")
                    if relevant:
                        calls += 1
                        if calls == 2:
                            raise RuntimeError("checkpoint verification injected failure")

                event.listen(engine.sync_engine, "before_cursor_execute", fail_second)
                try:
                    try:
                        if operation == "writes":
                            await writer.aput_writes(saved, [("__error__", "partial"), ("value", "rollback")], "rollback")
                        else:
                            await writer.adelete_thread(prefix)
                    except RuntimeError as error:
                        assert str(error) == "checkpoint verification injected failure"
                    else:
                        raise AssertionError("Fault injection did not execute")
                finally:
                    event.remove(engine.sync_engine, "before_cursor_execute", fail_second)
                assert await count_writes(saved) == restored
                assert (await writer.aget_tuple(config())).checkpoint["id"] == "002"
                checks.append(operation + "_transaction_rollback")

            for changes in [
                {"attempt": 2}, {"lease_owner": "other-worker"}, {"status": "cancelling"},
                {"lease_expires_at": utc_now_naive() - timedelta(seconds=1)},
            ]:
                await set_run(**changes)
                try:
                    await writer.aput_writes(saved, [("value", "denied")], "stale")
                except PlatformError as error:
                    assert error.code == "WORKER_LEASE_LOST"
                else:
                    raise AssertionError("Invalid lease allowed mutation")
                await set_run(attempt=1, lease_owner=context.worker_id, status="running", lease_expires_at=utc_now_naive() + timedelta(hours=1))
            assert await count_writes(saved) == restored
            checks.append("attempt_owner_cancellation_expiry_fenced")
            await writer.adelete_thread(threads[1])
            assert await writer.aget_tuple(config(threads[1], "Graph")) is None
            assert await writer.aget_tuple(config(threads[2], "Graph")) is not None
            checks.append("delete_thread_isolation")
            repository = PlatformRepository(sessions, 60)
            block = {"block_id": "eligibility", "version": 1, "order": 1, "block": {"type": "text", "text": "合成只读结果"}}
            await repository.append_delivery_batch(run_id, context.worker_id, 1, [("block.upsert", block)])
            published = await repository.get_run(owner, run_id)
            assert published.result_json["blocks"][0]["text"] == "合成只读结果"
            before_sequence = published.last_event_sequence
            try:
                await repository.append_delivery_batch(run_id, context.worker_id, 1, [
                    ("block.upsert", {**block, "version": 2}), ("invalid.event", {}),
                ])
            except PlatformError as error:
                assert error.code == "DELIVERY_INVALID"
            else:
                raise AssertionError("Invalid event allowed persistence")
            published = await repository.get_run(owner, run_id)
            assert published.last_event_sequence == before_sequence
            assert published.result_json["delivery"]["versions"]["eligibility"] == 1
            await set_run(attempt=2)
            try:
                await repository.append_delivery_batch(run_id, context.worker_id, 1, [("block.upsert", block)])
            except PlatformError as error:
                assert error.code == "WORKER_LEASE_LOST"
            else:
                raise AssertionError("Stale attempt allowed delivery")
            await set_run(attempt=1)
            await repository.fail_run(run_id, context.worker_id, 1, "SYNTHETIC_FAILURE", "合成失败")
            assert (await repository.get_run(owner, run_id)).result_json is None
            await set_run(status="running", error_json=None, lease_owner=context.worker_id,
                          lease_expires_at=utc_now_naive() + timedelta(hours=1))
            await repository.append_delivery_batch(run_id, context.worker_id, 1, [("block.upsert", block)])
            await set_run(status="cancelling")
            await repository.cancel_claimed_run(run_id, context.worker_id, 1)
            cancelled = await repository.get_run(owner, run_id)
            assert cancelled.status == "cancelled" and cancelled.result_json is None
            await set_run(status="running", lease_owner=context.worker_id, lease_expires_at=utc_now_naive() + timedelta(hours=1))
            checks.append("delivery_snapshot_event_atomicity_stale_attempt_failure_cancel_reset")
        elif phase in {"interrupt", "resume"}:
            if phase == "resume":
                context.worker_id, context.attempt = "checkpoint-verify-new-worker", 2
                await set_run(lease_owner=context.worker_id, attempt=2)

            class State(TypedDict, total=False):
                answer: str

            async def ask(state):
                return {"answer": interrupt({"question": "请输入订单号"})}

            builder = StateGraph(State)
            builder.add_node("ask", ask)
            builder.add_edge(START, "ask")
            builder.add_edge("ask", END)
            graph = builder.compile(checkpointer=SqlCheckpointSaver(sessions, context))
            result = await graph.ainvoke(Command(resume="synthetic-order") if phase == "resume" else {}, config(threads[4]))
            if phase == "interrupt":
                assert result["__interrupt__"][0].value == {"question": "请输入订单号"}
            else:
                assert result["answer"] == "synthetic-order"
                assert not (await graph.aget_state(config(threads[4]))).interrupts
            checks.append("real_mysql_new_process_" + phase)
        elif phase == "cleanup":
            async with sessions() as session, session.begin():
                for model in [ServiceCheckpointWrite, ServiceCheckpoint]:
                    await session.execute(delete(model).where(model.thread_id.in_(threads)))
                await session.execute(delete(PlatformRunEvent).where(PlatformRunEvent.run_id == run_id))
                await session.execute(delete(PlatformMessage).where(PlatformMessage.session_id == session_id))
                await session.execute(delete(PlatformRun).where(PlatformRun.id == run_id, PlatformRun.owner_id == owner))
                await session.execute(delete(PlatformSession).where(PlatformSession.id == session_id, PlatformSession.owner_id == owner))
            checks.append("isolated_fixture_cleaned")
        print(json.dumps({"phase": phase, "passed": checks}))
    finally:
        await engine.dispose()


def main():
    parser = argparse.ArgumentParser(description="验证真实平台 MySQL checkpoint，仅创建并清理专属验收数据，不修改业务表。")
    parser.add_argument("--execute", action="store_true", help="显式授权真实数据库验收")
    parser.add_argument("--container", default="zhanggui-offline-api-1")
    parser.add_argument("--worker-container", default="zhanggui-offline-worker-1")
    parser.add_argument("--inside", nargs=2, metavar=("PHASE", "TOKEN"), help=argparse.SUPPRESS)
    arguments = parser.parse_args()
    if arguments.inside:
        asyncio.run(inside(*arguments.inside))
        return
    if not arguments.execute:
        parser.error("必须传入 --execute；需要已运行的本项目 API 容器与平台数据库。")
    worker = subprocess.run(["docker", "inspect", arguments.worker_container, "--format", "{{.State.Running}}"],
                            check=True, capture_output=True, text=True, timeout=15)
    if worker.stdout.strip() != "false":
        parser.error("请先暂停本项目 Worker，防止过期租约故障注入被队列消费者认领；验收结束后恢复原状态。")
    token = str(uuid.uuid4())
    source = Path(__file__).read_bytes()
    try:
        for phase in ["prepare", "verify", "interrupt", "resume"]:
            subprocess.run(["docker", "exec", "-i", arguments.container, "python", "-", "--inside", phase, token], input=source, check=True, timeout=120)
    finally:
        subprocess.run(["docker", "exec", "-i", arguments.container, "python", "-", "--inside", "cleanup", token], input=source, check=True, timeout=60)


if __name__ == "__main__":
    main()
