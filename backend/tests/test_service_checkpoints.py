import asyncio
import base64
import copy
import importlib
import json
import operator
import subprocess
import sys
from contextlib import asynccontextmanager
from datetime import timedelta
from pathlib import Path
from types import SimpleNamespace
from typing import TypedDict
from unittest.mock import patch

import pytest
from langchain_core.messages import AIMessage
from langgraph.checkpoint.base import empty_checkpoint
from langgraph.graph import END, START, StateGraph
from langgraph.types import Command, interrupt
from sqlalchemy.dialects.mysql import dialect
from sqlalchemy.sql.elements import BindParameter, BinaryExpression, BooleanClauseList
from sqlalchemy.sql.dml import Delete, Insert

from zhanggui.core.errors import PlatformError
from zhanggui.storage import models


class MemoryDatabase:
    def __init__(self):
        self.tables = {}
        self.sessions = []
        self.lock = asyncio.Lock()
        self.run = models.PlatformRun(
            id="run-1", session_id="session-1", owner_id="owner-1", mode="service",
            capability_id="customer_service.turn", status="running", input_json={},
            idempotency_key="key-1", attempt=1, lease_owner="worker-1",
            lease_expires_at=models.utc_now_naive() + timedelta(minutes=5),
        )

    def factory(self):
        session = MemorySession(self)
        self.sessions.append(session)
        return session


def evaluate(expression, row):
    if isinstance(expression, BooleanClauseList):
        values = [evaluate(clause, row) for clause in expression.clauses]
        return any(values) if expression.operator is operator.or_ else all(values)
    if isinstance(expression, BinaryExpression):
        left = evaluate(expression.left, row)
        right = evaluate(expression.right, row)
        if expression.operator.__name__ == "in_op":
            return left in right
        return expression.operator(left, right)
    if isinstance(expression, BindParameter):
        return expression.value
    return getattr(row, expression.key)


class MemorySession:
    def __init__(self, database):
        self.database = database
        self.closed = False
        self.transaction = False
        self.fenced = False

    async def __aenter__(self):
        assert not self.closed
        return self

    async def __aexit__(self, *args):
        self.closed = True

    @asynccontextmanager
    async def begin(self):
        async with self.database.lock:
            self.transaction = True
            snapshot = copy.deepcopy(self.database.tables)
            try:
                yield
            except BaseException:
                self.database.tables = snapshot
                raise
            finally:
                self.transaction = False

    async def scalars(self, statement):
        statement.compile(dialect=dialect())
        entity = statement.column_descriptions[0]["entity"]
        if entity is models.PlatformRun:
            assert self.transaction
            assert statement._for_update_arg is not None
            rows = [self.database.run] if self.database.run else []
            self.fenced = True
        else:
            rows = list(self.database.tables.get(entity.__tablename__, {}).values())
        rows = [row for row in rows if all(evaluate(clause, row) for clause in statement._where_criteria)]
        for ordering in reversed(statement._order_by_clauses):
            descending = getattr(getattr(ordering, "modifier", None), "__name__", "") == "desc_op"
            column = getattr(ordering, "element", ordering)
            rows.sort(key=lambda row: getattr(row, column.key), reverse=descending)
        if statement._limit_clause is not None:
            rows = rows[:statement._limit_clause.value]
        return SimpleNamespace(all=lambda: rows, first=lambda: rows[0] if rows else None)

    async def scalar(self, statement):
        return (await self.scalars(statement)).first()

    async def execute(self, statement):
        assert self.transaction and self.fenced
        if isinstance(statement, Insert):
            parameters = statement.compile(dialect=dialect()).params
            entity = next(mapper.class_ for mapper in models.Base.registry.mappers if mapper.local_table.name == statement.table.name)
            table = self.database.tables.setdefault(entity.__tablename__, {})
            batches = statement._multi_values[0] if statement._multi_values else [parameters]
            for batch in batches:
                values = {getattr(key, "key", key): value for key, value in batch.items()}
                row = entity(**values)
                key = tuple(getattr(row, column.name) for column in entity.__table__.primary_key)
                if key not in table:
                    table[key] = row
                else:
                    for name, expression in statement._post_values_clause.update.items():
                        value = values[expression.key] if expression.table.name == "inserted" else getattr(table[key], expression.key)
                        setattr(table[key], name, value)
        elif isinstance(statement, Delete):
            table = self.database.tables.setdefault(statement.table.name, {})
            for key, row in list(table.items()):
                if all(evaluate(clause, row) for clause in statement._where_criteria):
                    del table[key]
        else:
            raise AssertionError(type(statement))


def saver(database, context=True):
    saver_class = importlib.import_module("zhanggui.service.checkpoints").SqlCheckpointSaver
    run_context = SimpleNamespace(run_id="run-1", worker_id="worker-1", attempt=1) if context is True else context
    return saver_class(database.factory, run_context=run_context)


def config(thread="thread-1", namespace="", checkpoint_id=None):
    configurable = {"thread_id": thread, "checkpoint_ns": namespace}
    if checkpoint_id is not None:
        configurable["checkpoint_id"] = checkpoint_id
    return {"configurable": configurable}


def checkpoint(checkpoint_id, value):
    result = empty_checkpoint()
    result["id"] = checkpoint_id
    result["channel_values"] = {"value": value}
    result["channel_versions"] = {"value": 1}
    return result


@pytest.mark.asyncio
async def test_roundtrip_parent_metadata_and_independent_sessions():
    database = MemoryDatabase()
    writer = saver(database)
    first = await writer.aput(config(), checkpoint("001", {"中文": b"\x00\xff"}), {"source": "input", "step": -1}, {"value": 1})
    second = await writer.aput(first, checkpoint("002", AIMessage(content="继续")), {"source": "loop", "step": 0}, {})
    reader = saver(database, None)
    restored = await reader.aget_tuple(config())
    assert restored.config == second
    assert restored.parent_config == first
    assert restored.checkpoint["channel_values"]["value"].content == "继续"
    assert restored.metadata["step"] == 0
    assert (await reader.aget_tuple(first)).checkpoint["channel_values"] == {"value": {"中文": b"\x00\xff"}}
    assert await reader.aget_tuple(config("missing")) is None
    assert len(database.sessions) == 5
    assert all(session.closed for session in database.sessions)


@pytest.mark.asyncio
async def test_pending_writes_retries_special_updates_and_task_path_order():
    database = MemoryDatabase()
    writer = saver(database)
    saved = await writer.aput(config(), checkpoint("001", "initial"), {}, {})
    await writer.aput_writes(saved, [("value", "first"), ("__error__", "old")], "task-a", "z")
    await writer.aput_writes(saved, [("value", "duplicate"), ("__error__", "new")], "task-a", "z")
    await writer.aput_writes(saved, [("value", "other")], "task-z", "a")
    restored = await saver(database, None).aget_tuple(saved)
    assert restored.pending_writes == [
        ("task-z", "value", "other"), ("task-a", "__error__", "new"), ("task-a", "value", "first"),
    ]


@pytest.mark.asyncio
async def test_listing_namespace_metadata_before_limit_and_delete_isolation():
    database = MemoryDatabase()
    writer = saver(database)
    for namespace, identifier, metadata in [("", "001", {"topic": {"id": 1}}), ("", "002", {"topic": {"id": 2}}), ("nested:subgraph", "003", {"topic": {"id": 1}})]:
        await writer.aput(config(namespace=namespace), checkpoint(identifier, identifier), metadata, {})
    other = await writer.aput(config("thread-2"), checkpoint("004", "retained"), {}, {})
    await writer.aput_writes(other, [("value", "retained")], "task")
    assert [item.checkpoint["id"] async for item in writer.alist(config(), limit=1)] == ["002"]
    assert [item.checkpoint["id"] async for item in writer.alist({"configurable": {"thread_id": "thread-1"}}, filter={"topic": {"id": 1}}, before=config(checkpoint_id="003"), limit=1)] == ["001"]
    assert [item.checkpoint["id"] async for item in writer.alist(config(checkpoint_id="001"))] == ["001"]
    assert len([item async for item in writer.alist(None)]) == 4
    assert [item async for item in writer.alist(None, limit=0)] == []
    await writer.adelete_thread("thread-1")
    assert [item async for item in writer.alist(config())] == []
    assert (await writer.aget_tuple(other)).pending_writes == [("task", "value", "retained")]
    assert all(session.closed for session in database.sessions)


@pytest.mark.asyncio
@pytest.mark.parametrize("mutation", ["worker", "attempt", "expired", "no_expiry", "cancelled", "waiting", "missing", "no_context"])
@pytest.mark.parametrize("operation", ["checkpoint", "writes", "delete"])
async def test_fencing_rejects_stale_mutations_without_changing_persistent_state(mutation, operation):
    database = MemoryDatabase()
    writer = saver(database)
    saved = await writer.aput(config(), checkpoint("001", "retained"), {}, {})
    if mutation == "worker":
        database.run.lease_owner = "worker-2"
    elif mutation == "attempt":
        database.run.attempt = 2
    elif mutation == "expired":
        database.run.lease_expires_at = models.utc_now_naive() - timedelta(seconds=1)
    elif mutation == "no_expiry":
        database.run.lease_expires_at = None
    elif mutation == "cancelled":
        database.run.status = "cancelling"
    elif mutation == "waiting":
        database.run.status = "waiting_input"
    elif mutation == "missing":
        database.run = None
    else:
        writer = saver(database, None)
    with pytest.raises(PlatformError) as failure:
        if operation == "checkpoint":
            await writer.aput(saved, checkpoint("002", "stale"), {}, {})
        elif operation == "writes":
            await writer.aput_writes(saved, [("value", "stale")], "task")
        else:
            await writer.adelete_thread("thread-1")
    assert failure.value.code == "WORKER_LEASE_LOST"
    restored = await saver(database, None).aget_tuple(config())
    assert restored.checkpoint["id"] == "001"
    assert restored.pending_writes == []


@pytest.mark.asyncio
async def test_lease_checked_after_waiting_for_row_lock():
    database = MemoryDatabase()
    original_scalar = MemorySession.scalar

    async def delayed_scalar(session, statement):
        result = await original_scalar(session, statement)
        if statement.column_descriptions[0]["entity"] is models.PlatformRun:
            database.run.lease_expires_at = models.utc_now_naive() - timedelta(seconds=1)
        return result

    with patch.object(MemorySession, "scalar", delayed_scalar):
        with pytest.raises(PlatformError):
            await saver(database).aput(config(), checkpoint("001", "stale"), {}, {})
    assert await saver(database, None).aget_tuple(config()) is None


@pytest.mark.asyncio
async def test_pending_writes_can_arrive_before_checkpoint_and_survive_checkpoint_upsert():
    database = MemoryDatabase()
    writer = saver(database)
    saved = config(namespace="子图:" * 300, checkpoint_id="001")
    await writer.aput_writes(saved, [("__resume__", {"value": "input"})], "task")
    await writer.aput(config(namespace="子图:" * 300), checkpoint("001", "first"), {}, {})
    await writer.aput(config(namespace="子图:" * 300), checkpoint("001", "updated"), {}, {})
    restored = await saver(database, None).aget_tuple(saved)
    assert restored.checkpoint["channel_values"]["value"] == "updated"
    assert restored.pending_writes == [("task", "__resume__", {"value": "input"})]
    assert await writer.aget_tuple(config(namespace="子图:" * 299)) is None


@pytest.mark.asyncio
async def test_namespace_thread_and_task_keys_remain_distinct():
    database = MemoryDatabase()
    writer = saver(database)
    for thread, namespace, value in [("thread", "Graph", "upper"), ("thread", "graph", "lower"), ("Thread", "Graph", "thread-case"), ("thread ", "Graph", "space")]:
        saved = await writer.aput(config(thread, namespace), checkpoint("001", value), {}, {})
        await writer.aput_writes(saved, [("value", "upper-task")], "Task")
        await writer.aput_writes(saved, [("value", "lower-task")], "task")
    for thread, namespace, expected in [("thread", "Graph", "upper"), ("thread", "graph", "lower"), ("Thread", "Graph", "thread-case"), ("thread ", "Graph", "space")]:
        restored = await writer.aget_tuple(config(thread, namespace))
        assert restored.checkpoint["channel_values"]["value"] == expected
        assert restored.pending_writes == [("Task", "value", "upper-task"), ("task", "value", "lower-task")]


@pytest.mark.asyncio
@pytest.mark.parametrize("operation", ["writes", "delete"])
async def test_mutation_rolls_back_as_a_unit_on_database_failure(operation):
    database = MemoryDatabase()
    writer = saver(database)
    saved = await writer.aput(config(), checkpoint("001", "initial"), {}, {})
    await writer.aput_writes(saved, [("value", "retained")], "original")
    original_execute = MemorySession.execute
    calls = 0

    async def fail_second_execute(session, statement):
        nonlocal calls
        calls += 1
        if calls == 2:
            raise RuntimeError("simulated database failure")
        return await original_execute(session, statement)

    with patch.object(MemorySession, "execute", fail_second_execute):
        with pytest.raises(RuntimeError, match="simulated database failure"):
            if operation == "writes":
                await writer.aput_writes(saved, [("__error__", "partial"), ("value", "failure")], "new")
            else:
                await writer.adelete_thread("thread-1")
    restored = await saver(database, None).aget_tuple(saved)
    assert restored.checkpoint["channel_values"]["value"] == "initial"
    assert restored.pending_writes == [("original", "value", "retained")]
    assert all(session.closed for session in database.sessions)


@pytest.mark.asyncio
async def test_new_attempt_requires_a_new_saver_even_if_context_is_mutated():
    database = MemoryDatabase()
    context = SimpleNamespace(run_id="run-1", worker_id="worker-1", attempt=1)
    old_writer = saver(database, context)
    saved = await old_writer.aput(config(), checkpoint("001", "original"), {}, {})
    database.run.attempt = context.attempt = 2
    with pytest.raises(PlatformError):
        await old_writer.aput_writes(saved, [("value", "stale")], "old-task")
    await saver(database, context).aput_writes(saved, [("value", "current")], "new-task")
    assert (await saver(database, None).aget_tuple(saved)).pending_writes == [("new-task", "value", "current")]


@pytest.mark.asyncio
async def test_list_does_not_keep_a_database_session_open_between_yields():
    database = MemoryDatabase()
    writer = saver(database)
    await writer.aput(config(), checkpoint("001", "value"), {}, {})
    iterator = saver(database, None).alist(config())
    assert (await anext(iterator)).checkpoint["id"] == "001"
    assert all(session.closed for session in database.sessions)
    await iterator.aclose()


@pytest.mark.asyncio
async def test_pickle_rows_are_rejected():
    database = MemoryDatabase()
    saved = await saver(database).aput(config(), checkpoint("001", "value"), {}, {})
    rows = database.tables[models.ServiceCheckpoint.__tablename__]
    next(iter(rows.values())).checkpoint_type = "pickle"
    with pytest.raises((ValueError, NotImplementedError)):
        await saver(database, None).aget_tuple(saved)


class ResumeState(TypedDict, total=False):
    answer: str


def build_graph(checkpointer):
    async def ask(state):
        return {"answer": interrupt({"question": "请输入订单号"})}

    builder = StateGraph(ResumeState)
    builder.add_node("ask", ask)
    builder.add_edge(START, "ask")
    builder.add_edge("ask", END)
    return builder.compile(checkpointer=checkpointer)


async def run_graph_process(snapshot_path, resume):
    database = MemoryDatabase()
    snapshot = Path(snapshot_path)
    if snapshot.exists():
        for table_name, stored_rows in json.loads(snapshot.read_text(encoding="utf-8")).items():
            entity = getattr(models, table_name)
            table = database.tables.setdefault(entity.__tablename__, {})
            for values in stored_rows:
                values = {name: base64.b64decode(value["binary"]) if isinstance(value, dict) and "binary" in value else value for name, value in values.items()}
                row = entity(**values)
                table[tuple(getattr(row, column.name) for column in entity.__table__.primary_key)] = row
    if resume:
        database.run.id = "run-2"
        database.run.attempt = 2
        database.run.lease_owner = "worker-2"
        context = SimpleNamespace(run_id="run-2", worker_id="worker-2", attempt=2)
    else:
        context = True
    graph = build_graph(saver(database, context))
    result = await graph.ainvoke(Command(resume="ORD-001") if resume else {}, config())
    if resume:
        assert result["answer"] == "ORD-001"
        assert not (await graph.aget_state(config())).interrupts
    else:
        assert result["__interrupt__"][0].value == {"question": "请输入订单号"}
    output = {}
    for entity_name in ("ServiceCheckpoint", "ServiceCheckpointWrite"):
        entity = getattr(models, entity_name)
        output[entity_name] = [
            {column.name: {"binary": base64.b64encode(getattr(row, column.name)).decode()} if isinstance(getattr(row, column.name), bytes) else getattr(row, column.name) for column in entity.__table__.columns}
            for row in database.tables.get(entity.__tablename__, {}).values()
        ]
    snapshot.write_text(json.dumps(output, ensure_ascii=False), encoding="utf-8")
    assert all(session.closed for session in database.sessions)


def test_interrupt_resume_in_a_new_process_with_a_new_worker(tmp_path):
    snapshot = tmp_path / "mock-checkpoints.json"
    for resume in (False, True):
        script = "import asyncio, runpy, sys; namespace = runpy.run_path(sys.argv[1]); asyncio.run(namespace['run_graph_process'](sys.argv[2], sys.argv[3] == 'True'))"
        result = subprocess.run([sys.executable, "-c", script, __file__, str(snapshot), str(resume)], capture_output=True, text=True, encoding="utf-8", errors="replace", timeout=30)
        assert result.returncode == 0, result.stdout + result.stderr
