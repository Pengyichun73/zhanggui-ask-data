"""问数只读接口：语义层结构查询与受控 SQL 试跑。

这里不生成 SQL，也不调用大模型；生成链路属于 Worker 中的 analytics.query 能力。
"""

from typing import Any

from fastapi import APIRouter, Depends, Query, Request
from pydantic import Field
from sqlalchemy.ext.asyncio import AsyncSession

from zhanggui.analytics.repository import (
    DataWarehouseRepository,
    MetaRepository,
)
from zhanggui.analytics.schema_context import (
    build_table_summary,
    expand_tables,
    render_schema_prompt,
)
from zhanggui.api.dependencies import get_dw_session, get_meta_session, get_owner_id
from zhanggui.api.schemas import ApiModel


router = APIRouter()


class SqlPreviewRequest(ApiModel):
    sql: str = Field(min_length=1, max_length=20_000)


@router.get("/analytics/tables")
async def list_tables(
    request: Request,
    _: str = Depends(get_owner_id),
    session: AsyncSession = Depends(get_meta_session),
) -> dict[str, Any]:
    repository = MetaRepository(session, await request.app.state.meta_catalog.get("tables"))
    tables = await build_table_summary(repository)
    return {
        "items": [
            {
                "id": entry.table.id,
                "name": entry.table.name,
                "role": entry.table.role,
                "description": entry.table.description,
            }
            for entry in tables
        ]
    }


@router.get("/analytics/tables/{table_id}/columns")
async def list_columns(
    table_id: str,
    request: Request,
    _: str = Depends(get_owner_id),
    session: AsyncSession = Depends(get_meta_session),
) -> dict[str, Any]:
    repository = MetaRepository(session, await request.app.state.meta_catalog.get("tables", "columns"))
    table = await repository.get_table(table_id)
    if table is None:
        return {"items": []}
    columns = await repository.list_columns(table_id)
    return {
        "table": {"id": table.id, "name": table.name, "role": table.role},
        "items": [
            {
                "id": column.id,
                "name": column.name,
                "type": column.type,
                "role": column.role,
                "description": column.description,
            }
            for column in columns
        ],
    }


@router.get("/analytics/metrics")
async def list_metrics(
    request: Request,
    _: str = Depends(get_owner_id),
    session: AsyncSession = Depends(get_meta_session),
) -> dict[str, Any]:
    repository = MetaRepository(session, await request.app.state.meta_catalog.get("metrics"))
    metrics = await repository.list_metrics()
    return {
        "items": [
            {
                "id": metric.id,
                "name": metric.name,
                "description": metric.description,
                "relevant_columns": metric.relevant_columns,
            }
            for metric in metrics
        ]
    }


@router.get("/analytics/schema-context")
async def schema_context(
    request: Request,
    tables: list[str] = Query(default_factory=list),
    include_columns: bool = Query(True),
    _: str = Depends(get_owner_id),
    session: AsyncSession = Depends(get_meta_session),
) -> dict[str, Any]:
    repository = MetaRepository(session, await request.app.state.meta_catalog.get())
    if tables:
        selected = await expand_tables(repository, tables)
    else:
        selected = await build_table_summary(repository)
    metrics = await repository.list_metrics()
    return {
        "prompt": render_schema_prompt(selected, metrics, include_columns=include_columns),
        "table_count": len(selected),
    }


@router.post("/analytics/sql/explain")
async def explain_sql(
    payload: SqlPreviewRequest,
    request: Request,
    _: str = Depends(get_owner_id),
    session: AsyncSession = Depends(get_dw_session),
) -> dict[str, Any]:
    """只做 EXPLAIN，不返回数据行。"""
    settings = request.app.state.settings
    await DataWarehouseRepository(
        session, timeout_seconds=settings.analytics_query_timeout_seconds
    ).explain(payload.sql)
    return {"ok": True}


@router.post("/analytics/sql/preview")
async def preview_sql(
    payload: SqlPreviewRequest,
    request: Request,
    _: str = Depends(get_owner_id),
    session: AsyncSession = Depends(get_dw_session),
) -> dict[str, Any]:
    settings = request.app.state.settings
    rows, truncated = await DataWarehouseRepository(
        session,
        max_rows=settings.analytics_max_result_rows,
        timeout_seconds=settings.analytics_query_timeout_seconds,
    ).execute_readonly(payload.sql)
    return {"rows": rows, "row_count": len(rows), "truncated": truncated}
