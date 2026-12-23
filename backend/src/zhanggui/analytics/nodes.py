"""问数图的节点实现。

节点只做编排与数据变换，模型、向量、ES、MySQL 都从 Runtime 上下文取得，
不在模块导入时创建客户端。
"""

import json
import asyncio
import logging
import re
from typing import Any

from zhanggui.analytics import prompts
from zhanggui.analytics.fast_path import identify_query
from zhanggui.analytics.metric_policy import metric_definition, render_metric_policy
from zhanggui.analytics.prompt_context import render_compact_schema
from zhanggui.analytics.sql_guard import (
    ensure_explainable_sql,
    ensure_grouping_intent,
    ensure_query_structure,
    ensure_supported_dimension,
)
from zhanggui.analytics.state import DataAgentContext, DataAgentState
from zhanggui.core.errors import PlatformError
from zhanggui.mcp.policy import ensure_non_monetary_analytics_sql
from zhanggui.core.async_io import blocking_io

_JSON_ARRAY = re.compile(r"\[[\s\S]*\]")
_FENCE = re.compile(r"```(?:sql|json)?\s*([\s\S]*?)```", re.IGNORECASE)
logger = logging.getLogger(__name__)
SQL_CORRECTION_MAX_ATTEMPTS = 2
_STEP_IDS = dict(zip(
    ("理解问题", "召回字段", "召回指标", "召回取值", "整理候选", "筛选表", "筛选指标", "补充上下文", "生成 SQL", "校验 SQL", "修正 SQL", "执行查询"),
    ("extract_keywords", "recall_column", "recall_metric", "recall_value", "merge_retrieved_info", "filter_table", "filter_metric", "add_extra_context", "generate_sql", "validate_sql", "correct_sql", "execute_sql"),
    strict=True,
))


def _progress(runtime: Any, step: str, status: str) -> None:
    writer = getattr(runtime, "stream_writer", None)
    if writer is not None:
        writer({"type": "progress", "step": step, "step_id": _STEP_IDS[step], "status": status})


async def _invoke_text(context: DataAgentContext, prompt: str, *, sql: bool = False) -> str:
    llm = context.sql_llm if sql and context.sql_llm is not None else context.llm
    message = await llm.ainvoke(prompt)
    if sql:
        for metadata in (getattr(message, "response_metadata", None), getattr(message, "additional_kwargs", None)):
            if not isinstance(metadata, dict):
                continue
            reasons = {str(metadata.get(key) or "").strip().lower() for key in ("finish_reason", "stop_reason")}
            status = str(metadata.get("status") or "").strip().lower()
            if (reasons.intersection({"length", "max_tokens", "max_output_tokens", "content_filter", "safety"})
                    or status in {"incomplete", "failed", "cancelled"}
                    or metadata.get("incomplete_details") or metadata.get("refusal")):
                raise PlatformError("ANALYTICS_SQL_OUTPUT_INCOMPLETE", "模型未完整交付 SQL，未继续校验或执行，请核对模型输出限制或缩小查询范围。", 422)
    content = getattr(message, "content", message)
    if isinstance(content, list):
        if sql and any(isinstance(part, dict) and part.get("type") == "refusal" for part in content):
            raise PlatformError("ANALYTICS_SQL_OUTPUT_INCOMPLETE", "模型拒绝了本次 SQL 生成，未继续校验或执行。", 422)
        if sql:
            content = "".join(
                part if isinstance(part, str) else part.get("text", "")
                for part in content if isinstance(part, str) or (isinstance(part, dict) and isinstance(part.get("text"), str))
            )
        else:
            content = "".join(
                part.get("text", "") if isinstance(part, dict) else str(part) for part in content
            )
    if sql and (not isinstance(content, str) or not content.strip()):
        raise PlatformError("ANALYTICS_SQL_OUTPUT_INCOMPLETE", "模型没有交付有效的 SQL 正文，未继续校验或执行。", 422)
    return str(content)


def _parse_string_array(raw: str) -> list[str]:
    match = _JSON_ARRAY.search(raw)
    if not match:
        return []
    try:
        parsed = json.loads(match.group(0))
    except json.JSONDecodeError:
        return []
    if not isinstance(parsed, list):
        return []
    return [item.strip() for item in parsed if isinstance(item, str) and item.strip()]


def _extract_sql(raw: str) -> str:
    fence = _FENCE.search(raw)
    text = fence.group(1) if fence else raw
    return text.strip().strip("`").strip()


async def extract_keywords(state: DataAgentState, runtime: Any) -> dict[str, Any]:
    context: DataAgentContext = runtime.context
    _progress(runtime, "理解问题", "running")
    try:
        plan = await identify_query(context.meta, state["query"]) if context.prompts.get("fast_path") == "enabled" else {"confident": False}
        if plan["confident"]:
            keywords = plan["keywords"]
        else:
            raw = await _invoke_text(context, prompts.EXTEND_KEYWORDS.format(query=state["query"]))
            keywords = _parse_string_array(raw) or [state["query"]]
        keywords = list(dict.fromkeys(keywords))[:8]
        vectors = await context.embeddings.embed(keywords)
    except BaseException:
        _progress(runtime, "理解问题", "error")
        raise
    _progress(runtime, "理解问题", "success")
    return {"keywords": keywords, "keyword_vectors": vectors, "fast_path": plan["confident"],
            "required_tables": plan.get("table_ids", []), "required_metrics": plan.get("metric_ids", [])}


async def recall_column(state: DataAgentState, runtime: Any) -> dict[str, Any]:
    context: DataAgentContext = runtime.context
    _progress(runtime, "召回字段", "running")
    try:
        found: dict[str, dict[str, Any]] = {}
        batches = await blocking_io(context.vectors.search_many, "column", state["keyword_vectors"], limit=10) if context.prompts.get("batch_retrieval") == "enabled" else [
            await blocking_io(context.vectors.search, "column", vector, limit=10) for vector in state["keyword_vectors"]]
        for hits in batches:
            for hit in hits:
                business_id = hit.get("business_id")
                if business_id and business_id not in found:
                    found[business_id] = hit
    except BaseException:
        _progress(runtime, "召回字段", "error")
        raise
    _progress(runtime, "召回字段", "success")
    return {"retrieved_columns": list(found.values())}


async def recall_metric(state: DataAgentState, runtime: Any) -> dict[str, Any]:
    context: DataAgentContext = runtime.context
    _progress(runtime, "召回指标", "running")
    try:
        found: dict[str, dict[str, Any]] = {}
        batches = await blocking_io(context.vectors.search_many, "metric", state["keyword_vectors"], limit=10) if context.prompts.get("batch_retrieval") == "enabled" else [
            await blocking_io(context.vectors.search, "metric", vector, limit=10) for vector in state["keyword_vectors"]]
        for hits in batches:
            for hit in hits:
                business_id = hit.get("business_id")
                if business_id and business_id not in found:
                    found[business_id] = hit
    except BaseException:
        _progress(runtime, "召回指标", "error")
        raise
    _progress(runtime, "召回指标", "success")
    return {"retrieved_metrics": list(found.values())}


async def recall_value(state: DataAgentState, runtime: Any) -> dict[str, Any]:
    context: DataAgentContext = runtime.context
    _progress(runtime, "召回取值", "running")
    try:
        found: dict[str, dict[str, Any]] = {}
        semaphore = asyncio.Semaphore(3)

        async def search(keyword: str) -> list[dict[str, Any]]:
            async with semaphore:
                return await context.values.search(keyword, limit=10)

        batches = await context.values.search_many(state["keywords"], limit=10) if context.prompts.get("batch_retrieval") == "enabled" else await asyncio.gather(*(search(keyword) for keyword in state["keywords"]))
        for hits in batches:
            for hit in hits:
                value_id = hit.get("id")
                if value_id and value_id not in found:
                    found[value_id] = hit
    except BaseException:
        _progress(runtime, "召回取值", "error")
        raise
    _progress(runtime, "召回取值", "success")
    return {"retrieved_values": list(found.values())}


async def merge_retrieved_info(state: DataAgentState, runtime: Any) -> dict[str, Any]:
    """把召回结果合并成表级与指标级上下文，并补齐 meta 详情。"""
    context: DataAgentContext = runtime.context
    _progress(runtime, "整理候选", "running")
    table_ids: list[str] = []
    column_ids: list[str] = [hit["business_id"] for hit in state.get("retrieved_columns", [])]
    if state.get("fast_path"):
        for column in await context.meta.list_columns():
            if column.table_id in state["required_tables"] and column.id not in column_ids:
                column_ids.append(column.id)
    for hit in state.get("retrieved_values", []):
        column_id = hit.get("column_id")
        if column_id and column_id not in column_ids:
            column_ids.append(column_id)

    metrics: dict[str, dict[str, Any]] = {}
    metric_hits = [*state.get("retrieved_metrics", []), *({"business_id": identifier} for identifier in state.get("required_metrics", []))]
    for hit in metric_hits:
        metric = await context.meta.get_metric(hit["business_id"])
        if metric is None:
            continue
        metrics[metric.id] = {
            "id": metric.id,
            "name": metric.name,
            "description": metric.description,
            "relevant_columns": metric.relevant_columns,
            "alias": list(metric.alias or []),
        }
        # 指标的相关列必须进入候选，否则只召回指标时无法定位事实表。
        for column_id in metric.relevant_columns:
            if column_id not in column_ids:
                column_ids.append(column_id)

    tables: dict[str, dict[str, Any]] = {}
    seen_columns: dict[str, set[str]] = {}
    for column_id in column_ids:
        column = await context.meta.get_column(column_id)
        if column is None or column.table_id is None:
            continue
        if column.table_id not in table_ids:
            table_ids.append(column.table_id)
        table = tables.get(column.table_id)
        if table is None:
            table_meta = await context.meta.get_table(column.table_id)
            table = {
                "name": table_meta.name if table_meta else column.table_id,
                "role": table_meta.role if table_meta else None,
                "description": table_meta.description if table_meta else None,
                "columns": [],
            }
            tables[column.table_id] = table
            seen_columns[column.table_id] = set()
        if column.name in seen_columns[column.table_id]:
            continue
        seen_columns[column.table_id].add(column.name)
        table["columns"].append(
            {
                "name": column.name,
                "type": column.type,
                "role": column.role,
                "description": column.description,
                "alias": list(column.alias or []),
                "examples": list(column.examples or []),
            }
        )

    # 主外键是 JOIN 的必要信息，不能依赖向量召回是否命中。
    for table_id in list(tables):
        for key_column in await context.meta.list_key_columns(table_id):
            if key_column.name in seen_columns[table_id]:
                continue
            seen_columns[table_id].add(key_column.name)
            tables[table_id]["columns"].append(
                {
                    "name": key_column.name,
                    "type": key_column.type,
                    "role": key_column.role,
                    "description": key_column.description,
                    "alias": list(key_column.alias or []),
                    "examples": list(key_column.examples or []),
                }
            )

    _progress(runtime, "整理候选", "success")
    return {"table_infos": list(tables.values()), "metric_infos": list(metrics.values())}


async def filter_table(state: DataAgentState, runtime: Any) -> dict[str, Any]:
    context: DataAgentContext = runtime.context
    tables = state.get("table_infos", [])
    if state.get("fast_path"):
        selected = [table for table in tables if table["name"] in state["required_tables"]]
        if {table["name"] for table in selected} != set(state["required_tables"]):
            raise PlatformError("METADATA_INVALID", "普通查询所需的表结构不完整，未继续生成 SQL。", 409)
        return {"table_infos": selected}
    if len(tables) <= 1:
        return {"table_infos": tables}
    _progress(runtime, "筛选表", "running")
    try:
        listing = "\n".join(
            f"- {table['name']}：{table.get('description') or ''}" for table in tables
        )
        raw = await _invoke_text(
            context, prompts.FILTER_TABLE.format(query=state["query"], tables=listing)
        )
        keep = set(_parse_string_array(raw))
        selected = [table for table in tables if table["name"] in keep] or tables
    except BaseException:
        _progress(runtime, "筛选表", "error")
        raise
    _progress(runtime, "筛选表", "success")
    return {"table_infos": selected}


async def filter_metric(state: DataAgentState, runtime: Any) -> dict[str, Any]:
    context: DataAgentContext = runtime.context
    metrics = state.get("metric_infos", [])
    if state.get("fast_path"):
        return {"metric_infos": [metric for metric in metrics if metric["id"] in state["required_metrics"]]}
    if len(metrics) <= 1:
        return {"metric_infos": metrics}
    _progress(runtime, "筛选指标", "running")
    try:
        listing = "\n".join(
            f"- {metric['name']}：{metric.get('description') or ''}" for metric in metrics
        )
        raw = await _invoke_text(
            context, prompts.FILTER_METRIC.format(query=state["query"], metrics=listing)
        )
        keep = set(_parse_string_array(raw))
        selected = [metric for metric in metrics if metric["name"] in keep] or metrics
    except BaseException:
        _progress(runtime, "筛选指标", "error")
        raise
    _progress(runtime, "筛选指标", "success")
    return {"metric_infos": selected}


def render_schema(tables: list[dict[str, Any]], metrics: list[dict[str, Any]]) -> str:
    lines: list[str] = ["# 表"]
    for table in tables:
        lines.append(f"表 {table['name']}（{table.get('role') or 'dim'}）：{table.get('description') or ''}")
        for column in table.get("columns", []):
            detail = f"  - {column['name']} {column.get('type') or ''} {column.get('role') or ''}：{column.get('description') or ''}"
            aliases = [alias for alias in column.get("alias") or [] if alias]
            if aliases:
                detail += f"；别名：{'、'.join(aliases)}"
            examples = [str(value) for value in column.get("examples") or [] if str(value).strip()]
            if examples:
                detail += f"；示例值：{'、'.join(examples[:5])}"
            lines.append(detail)
    if metrics:
        lines.append("# 指标")
        for metric in metrics:
            columns = ", ".join(metric.get("relevant_columns") or [])
            aliases = [alias for alias in metric.get("alias") or [] if alias]
            detail = f"- {metric['name']}：{metric.get('description') or ''} 关联列：{columns}"
            if aliases:
                detail += f"；别名：{'、'.join(aliases)}"
            definition = metric_definition(metric.get("id") or metric["name"], metric.get("relevant_columns") or [], metric.get("alias") or [])
            if definition:
                detail += f"；批准口径：{definition}"
            lines.append(detail)
    return "\n".join([*lines, render_metric_policy()])


def prepare_sql_prompt(state: DataAgentState, context: DataAgentContext, *, correction: bool = False) -> str:
    tables, metrics = state.get("table_infos", []), state.get("metric_infos", [])
    template = prompts.CORRECT_SQL if correction else prompts.GENERATE_SQL
    values = {
        "query": state["query"],
        "date_info": json.dumps(state.get("date_info") or {}, ensure_ascii=False),
        "error": state.get("error") or "",
        "sql": state.get("sql") or "",
    }
    for enriched in (True, False):
        schema = render_compact_schema(
            tables, metrics, state.get("retrieved_values", []), query=state["query"], enriched=enriched,
        ) if context.sql_context_max_chars is not None else render_schema(tables, metrics)
        prompt = template.format(schema=schema, **values)
        if context.sql_context_max_chars is None or len(prompt) <= context.sql_context_max_chars:
            logger.info("analytics.prompt.prepared", extra={
                "stage": "correct_sql" if correction else "generate_sql",
                "prompt_chars": len(prompt), "schema_chars": len(schema),
                "context_mode": "legacy" if context.sql_context_max_chars is None else "compact_enriched" if enriched else "compact_core",
                "table_count": len(tables),
                "column_count": sum(len(table.get("columns", [])) for table in tables),
            })
            return prompt
    logger.warning("analytics.prompt.rejected", extra={
        "stage": "correct_sql" if correction else "generate_sql",
        "prompt_chars": len(prompt), "schema_chars": len(schema),
        "prompt_max_chars": context.sql_context_max_chars,
        "context_mode": "compact_core",
        "table_count": len(tables),
        "column_count": sum(len(table.get("columns", [])) for table in tables),
    })
    raise PlatformError("ANALYTICS_CONTEXT_TOO_LARGE", "完整查询条件与必要元数据超出问数上下文预算，请缩小范围；未删减条件或继续调用模型。", 422)


async def add_extra_context(state: DataAgentState, runtime: Any) -> dict[str, Any]:
    context: DataAgentContext = runtime.context
    _progress(runtime, "补充上下文", "running")
    try:
        if hasattr(context.warehouse, "context_info"):
            date_info, db_info = await context.warehouse.context_info()
        else:
            date_info = await context.warehouse.today()
            db_info = await context.warehouse.dialect_info()
    except BaseException:
        _progress(runtime, "补充上下文", "error")
        raise
    _progress(runtime, "补充上下文", "success")
    return {"date_info": date_info, "db_info": db_info}


async def generate_sql(state: DataAgentState, runtime: Any) -> dict[str, Any]:
    context: DataAgentContext = runtime.context
    _progress(runtime, "生成 SQL", "running")
    try:
        ensure_supported_dimension(state.get("query", ""))
        raw = await _invoke_text(
            context, prepare_sql_prompt(state, context), sql=True,
        )
        sql = _extract_sql(raw)
    except BaseException:
        _progress(runtime, "生成 SQL", "error")
        raise
    _progress(runtime, "生成 SQL", "success")
    return {"sql": sql}


async def validate_sql(state: DataAgentState, runtime: Any) -> dict[str, Any]:
    context: DataAgentContext = runtime.context
    _progress(runtime, "校验 SQL", "running")
    sql = state.get("sql", "")
    if state.get("non_monetary_mcp"):
        ensure_non_monetary_analytics_sql(sql)
    try:
        ensure_supported_dimension(state.get("query", ""))
        ensure_explainable_sql(sql)
        ensure_grouping_intent(state.get("query", ""), sql)
        ensure_query_structure(state.get("query", ""), sql, state.get("table_infos", []))
    except PlatformError as error:
        _progress(runtime, "校验 SQL", "error")
        if error.code == "SQL_UNSUPPORTED_DIMENSION":
            raise
        if state.get("correction_attempts", 0) >= SQL_CORRECTION_MAX_ATTEMPTS:
            raise PlatformError(
                "SQL_VALIDATION_FAILED",
                "生成的查询未通过结构校验，已停止执行。",
                422,
            ) from error
        return {"error": error.message}
    try:
        await context.warehouse.explain(sql)
    except Exception as error:  # noqa: BLE001 - 数据库错误需要回传给纠正节点
        _progress(runtime, "校验 SQL", "error")
        if state.get("correction_attempts", 0) >= SQL_CORRECTION_MAX_ATTEMPTS:
            raise PlatformError(
                "SQL_VALIDATION_FAILED",
                "生成的查询未通过数据库校验，已停止执行。",
                422,
            ) from error
        return {"error": str(error)}
    _progress(runtime, "校验 SQL", "success")
    return {"error": None}


async def correct_sql(state: DataAgentState, runtime: Any) -> dict[str, Any]:
    context: DataAgentContext = runtime.context
    _progress(runtime, "修正 SQL", "running")
    try:
        raw = await _invoke_text(
            context, prepare_sql_prompt(state, context, correction=True), sql=True,
        )
        sql = _extract_sql(raw)
    except BaseException:
        _progress(runtime, "修正 SQL", "error")
        raise
    _progress(runtime, "修正 SQL", "success")
    # 修正结果必须重新校验，不能直接进入执行。
    return {"sql": sql, "error": None, "correction_attempts": state.get("correction_attempts", 0) + 1}


async def execute_sql(state: DataAgentState, runtime: Any) -> dict[str, Any]:
    context: DataAgentContext = runtime.context
    _progress(runtime, "执行查询", "running")
    try:
        if state.get("non_monetary_mcp"):
            ensure_non_monetary_analytics_sql(state["sql"])
        rows, truncated = await context.warehouse.execute_readonly(state["sql"])
    except BaseException:
        _progress(runtime, "执行查询", "error")
        raise
    _progress(runtime, "执行查询", "success")
    return {"rows": rows, "truncated": truncated, "executed_sql": state["sql"]}
