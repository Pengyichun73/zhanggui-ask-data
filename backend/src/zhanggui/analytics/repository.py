"""问数语义层与数仓的异步仓储。

只做参数化查询；dw 的任意 SQL 一律经 sql_guard 校验后执行。
"""

import asyncio
import json
import time
from dataclasses import dataclass
from typing import Any

from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncSession

from zhanggui.analytics.sql_guard import ensure_explainable_sql, ensure_readonly_sql
from zhanggui.core.errors import PlatformError
from zhanggui.core.performance import timed


def _json_array(value: Any) -> list[Any]:
    if value is None:
        return []
    if isinstance(value, str):
        try:
            value = json.loads(value)
        except json.JSONDecodeError:
            raise PlatformError("METADATA_INVALID", "语义层 JSON 数组格式不正确。", 500) from None
    if not isinstance(value, list):
        raise PlatformError("METADATA_INVALID", "语义层 JSON 数组格式不正确。", 500)
    return list(value)


@dataclass(frozen=True, slots=True)
class ColumnMeta:
    id: str
    name: str
    type: str | None
    role: str | None
    description: str | None
    table_id: str | None
    alias: list[str] = ()
    examples: list[Any] = ()


@dataclass(frozen=True, slots=True)
class TableMeta:
    id: str
    name: str
    role: str | None
    description: str | None


@dataclass(frozen=True, slots=True)
class MetricMeta:
    id: str
    name: str
    description: str | None
    relevant_columns: list[str]
    alias: list[str] = ()


@dataclass(frozen=True, slots=True)
class MetaSnapshot:
    tables: tuple[TableMeta, ...]
    columns: tuple[ColumnMeta, ...]
    metrics: tuple[MetricMeta, ...]


class MetaRepository:
    """meta 库：语义层元数据。"""

    def __init__(self, session: AsyncSession, snapshot: MetaSnapshot | None = None) -> None:
        self._session = session
        self._tables: dict[str, TableMeta] | None = None
        self._columns: dict[str, ColumnMeta] | None = None
        self._metrics: dict[str, MetricMeta] | None = None
        if snapshot is not None:
            self._tables = {item.id: item for item in snapshot.tables}
            self._columns = {item.id: item for item in snapshot.columns}
            self._metrics = {item.id: item for item in snapshot.metrics}

    async def list_tables(self) -> list[TableMeta]:
        if self._tables is not None:
            return list(self._tables.values())
        rows = await self._session.execute(
            text("SELECT id, name, role, description FROM table_info ORDER BY id")
        )
        return [TableMeta(**row) for row in rows.mappings()]

    async def get_table(self, table_id: str) -> TableMeta | None:
        if self._tables is not None:
            return self._tables.get(table_id)
        row = await self._session.execute(
            text("SELECT id, name, role, description FROM table_info WHERE id = :id"),
            {"id": table_id},
        )
        mapped = row.mappings().first()
        return TableMeta(**mapped) if mapped else None

    async def list_columns(self, table_id: str | None = None) -> list[ColumnMeta]:
        if self._columns is not None:
            return [column for column in self._columns.values() if table_id is None or column.table_id == table_id]
        sql = (
            "SELECT id, name, type, role, description, table_id, alias, examples "
            "FROM column_info"
        )
        params: dict[str, Any] = {}
        if table_id is not None:
            sql += " WHERE table_id = :table_id"
            params["table_id"] = table_id
        sql += " ORDER BY table_id, id"
        rows = await self._session.execute(text(sql), params)
        return [
            ColumnMeta(
                id=row["id"],
                name=row["name"],
                type=row["type"],
                role=row["role"],
                description=row["description"],
                table_id=row["table_id"],
                alias=_json_array(row["alias"]),
                examples=_json_array(row["examples"]),
            )
            for row in rows.mappings()
        ]

    async def list_key_columns(self, table_id: str) -> list[ColumnMeta]:
        if self._columns is not None:
            return [column for column in self._columns.values()
                    if column.table_id == table_id and column.role in {"primary_key", "foreign_key"}]
        rows = await self._session.execute(
            text(
                "SELECT id, name, type, role, description, table_id FROM column_info "
                "WHERE table_id = :table_id AND role IN ('primary_key', 'foreign_key') "
                "ORDER BY id"
            ),
            {"table_id": table_id},
        )
        return [ColumnMeta(**row) for row in rows.mappings()]

    async def get_column(self, column_id: str) -> ColumnMeta | None:
        if self._columns is not None:
            return self._columns.get(column_id)
        row = await self._session.execute(
            text(
                "SELECT id, name, type, role, description, table_id, alias, examples "
                "FROM column_info WHERE id = :id"
            ),
            {"id": column_id},
        )
        mapped = row.mappings().first()
        if not mapped:
            return None
        return ColumnMeta(
            id=mapped["id"],
            name=mapped["name"],
            type=mapped["type"],
            role=mapped["role"],
            description=mapped["description"],
            table_id=mapped["table_id"],
            alias=_json_array(mapped["alias"]),
            examples=_json_array(mapped["examples"]),
        )

    async def get_metric(self, metric_id: str) -> MetricMeta | None:
        if self._metrics is not None:
            return self._metrics.get(metric_id)
        row = await self._session.execute(
            text(
                "SELECT id, name, description, relevant_columns, alias "
                "FROM metric_info WHERE id = :id"
            ),
            {"id": metric_id},
        )
        mapped = row.mappings().first()
        if not mapped:
            return None
        return MetricMeta(
            id=mapped["id"],
            name=mapped["name"],
            description=mapped["description"],
            relevant_columns=_json_array(mapped["relevant_columns"]),
            alias=_json_array(mapped["alias"]),
        )

    async def list_metrics(self) -> list[MetricMeta]:
        if self._metrics is not None:
            return list(self._metrics.values())
        rows = await self._session.execute(
            text(
                "SELECT id, name, description, relevant_columns, alias "
                "FROM metric_info ORDER BY id"
            )
        )
        return [
            MetricMeta(
                id=row["id"],
                name=row["name"],
                description=row["description"],
                relevant_columns=_json_array(row["relevant_columns"]),
                alias=_json_array(row["alias"]),
            )
            for row in rows.mappings()
        ]

    async def list_columns_for_metric(self, metric_id: str) -> list[ColumnMeta]:
        rows = await self._session.execute(
            text(
                "SELECT c.id, c.name, c.type, c.role, c.description, c.table_id "
                "FROM column_metric cm JOIN column_info c ON c.id = cm.column_id "
                "WHERE cm.metric_id = :metric_id ORDER BY c.id"
            ),
            {"metric_id": metric_id},
        )
        return [ColumnMeta(**row) for row in rows.mappings()]


class MetaCatalog:
    def __init__(self, sessions: Any, ttl_seconds: float = 30) -> None:
        self._sessions = sessions
        self._ttl = ttl_seconds
        self._snapshots: dict[frozenset[str], tuple[float, MetaSnapshot]] = {}
        self._lock = asyncio.Lock()

    @timed("metadata_ms")
    async def get(self, *parts: str) -> MetaSnapshot:
        requested = frozenset(parts or ("tables", "columns", "metrics"))
        if not requested <= {"tables", "columns", "metrics"}:
            raise ValueError("Unknown metadata category")
        async with self._lock:
            cached = self._snapshots.get(requested)
            if cached is not None and time.monotonic() < cached[0]:
                return cached[1]
            async with self._sessions() as session:
                repository = MetaRepository(session)
                tables = tuple(await repository.list_tables()) if "tables" in requested else ()
                columns = tuple(await repository.list_columns()) if "columns" in requested else ()
                metrics = tuple(await repository.list_metrics()) if "metrics" in requested else ()
            snapshot = MetaSnapshot(tables, columns, metrics)
            self._snapshots[requested] = (time.monotonic() + self._ttl, snapshot)
            return snapshot


class DataWarehouseRepository:
    """dw 库：只读执行。"""

    def __init__(
        self,
        session: AsyncSession,
        *,
        max_rows: int = 500,
        timeout_seconds: float = 30,
    ) -> None:
        self._session = session
        self._max_rows = max_rows
        self._timeout_seconds = timeout_seconds

    async def _run(self, statement: Any) -> Any:
        """在时间预算内执行查询。

        超时后必须让连接失效，否则服务端可能仍在跑的查询会随连接回池复用。
        """
        try:
            return await asyncio.wait_for(
                self._session.execute(statement), timeout=self._timeout_seconds
            )
        except TimeoutError as exc:
            await self._session.invalidate()
            raise PlatformError(
                "QUERY_TIMEOUT", "查询超出时间预算，请缩小范围后重试。", 504
            ) from exc

    @timed("sql_execution_ms")
    async def execute_readonly(self, sql: str) -> tuple[list[dict[str, Any]], bool]:
        """返回 (行, 是否被截断)。截断必须让调用方可见，不能静默丢数据。"""
        safe_sql = ensure_readonly_sql(sql)
        result = await self._run(text(safe_sql))
        rows = result.mappings().fetchmany(self._max_rows + 1)
        truncated = len(rows) > self._max_rows
        return [dict(row) for row in rows[: self._max_rows]], truncated

    async def explain(self, sql: str) -> None:
        # 必须先确认内层语句只读：MySQL 8 的 EXPLAIN UPDATE 会成功返回执行计划。
        safe_sql = ensure_explainable_sql(sql)
        await self._run(text(f"EXPLAIN {safe_sql}"))

    async def today(self) -> dict[str, Any]:
        row = await self._session.execute(
            text(
                "SELECT DATE_FORMAT(CURDATE(), '%Y-%m-%d') AS today, "
                "DAYNAME(CURDATE()) AS weekday, "
                "CONCAT(YEAR(CURDATE()), '-Q', QUARTER(CURDATE())) AS quarter, "
                "@@session.time_zone AS session_time_zone, @@system_time_zone AS system_time_zone"
            )
        )
        mapped = row.mappings().first() or {}
        return dict(mapped)

    async def context_info(self) -> tuple[dict[str, Any], dict[str, Any]]:
        result = await self._session.execute(text(
            "SELECT DATE_FORMAT(CURDATE(), '%Y-%m-%d') AS today, DAYNAME(CURDATE()) AS weekday, "
            "CONCAT(YEAR(CURDATE()), '-Q', QUARTER(CURDATE())) AS quarter, "
            "@@session.time_zone AS session_time_zone, @@system_time_zone AS system_time_zone, VERSION() AS version"
        ))
        row = dict(result.mappings().first() or {})
        version = row.pop("version", None)
        return row, {"version": version, "dialect": self._session.get_bind().dialect.name}

    async def dialect_info(self) -> dict[str, Any]:
        row = await self._session.execute(text("SELECT VERSION() AS version"))
        mapped = row.mappings().first() or {}
        bind = self._session.get_bind()
        return {"version": mapped.get("version"), "dialect": bind.dialect.name}

    async def table_columns(self, table_name: str) -> dict[str, str]:
        # SHOW COLUMNS 不接受绑定参数，表名必须先与 meta 中的已知表核对。
        if not table_name.isidentifier():
            raise PlatformError("INVALID_TABLE_NAME", "非法表名。", 400)
        result = await self._session.execute(text(f"SHOW COLUMNS FROM `{table_name}`"))
        return {row[0]: row[1] for row in result.fetchall()}
