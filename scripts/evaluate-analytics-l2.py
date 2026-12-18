"""同模型、同 Meta 候选的 SQL 生成对照；不覆盖检索、任务队列及 SSE。"""

import argparse
import asyncio
from dataclasses import asdict
from datetime import datetime, timezone
from decimal import Decimal, InvalidOperation
import hashlib
import re
import json
from pathlib import Path
from statistics import mean, median
from math import ceil
import time
from typing import Any

from sqlalchemy import event
import sqlglot
from sqlglot import exp

from zhanggui.analytics.deterministic import compile_query, parse_query
from zhanggui.analytics.nodes import _extract_sql, _invoke_text, prepare_sql_prompt
from zhanggui.analytics.repository import DataWarehouseRepository, MetaRepository
from zhanggui.analytics.sql_guard import (
    ensure_explainable_sql,
    ensure_grouping_intent,
    ensure_query_structure,
    ensure_supported_dimension,
)
from zhanggui.analytics.state import DataAgentContext
from zhanggui.core.config import load_settings
from zhanggui.core.database import create_analytics_engines, create_session_factory
from zhanggui.orchestration.models import build_llm


CASES = (
    {
        "id": "region_value_multi_metric",
        "query": "查询2025年华东地区的订单金额合计、订单数和下单客户数。",
        "tables": ("fact_order", "dim_region", "dim_date"),
        "metrics": ("GMV", "ORDER_COUNT", "ORDER_CUSTOMERS"),
        "reference": """SELECT SUM(fact_order.order_amount) AS GMV, COUNT(*) AS ORDER_COUNT,
COUNT(DISTINCT fact_order.customer_id) AS ORDER_CUSTOMERS
FROM fact_order LEFT JOIN dim_region ON fact_order.region_id = dim_region.region_id
LEFT JOIN dim_date ON fact_order.date_id = dim_date.date_id
WHERE dim_date.year = 2025 AND dim_region.region_name = '华东'""",
    },
    {
        "id": "quarter_single_year",
        "query": "按季度统计2025年订单金额合计和购买数量合计。",
        "tables": ("fact_order", "dim_date"),
        "metrics": ("GMV", "ORDER_QUANTITY"),
        "reference": """SELECT dim_date.quarter AS quarter, SUM(fact_order.order_amount) AS GMV,
SUM(fact_order.order_quantity) AS ORDER_QUANTITY
FROM fact_order LEFT JOIN dim_date ON fact_order.date_id = dim_date.date_id
WHERE dim_date.year = 2025 GROUP BY dim_date.quarter ORDER BY dim_date.quarter""",
    },
    {
        "id": "region_quarter_multi_metric",
        "query": "按地区和季度统计2025年订单金额合计、订单数和下单客户数，保留没有匹配地区的订单。",
        "tables": ("fact_order", "dim_region", "dim_date"),
        "metrics": ("GMV", "ORDER_COUNT", "ORDER_CUSTOMERS"),
        "reference": """SELECT dim_region.region_name AS region, dim_date.quarter AS quarter,
SUM(fact_order.order_amount) AS GMV, COUNT(*) AS ORDER_COUNT,
COUNT(DISTINCT fact_order.customer_id) AS ORDER_CUSTOMERS
FROM fact_order LEFT JOIN dim_region ON fact_order.region_id = dim_region.region_id
LEFT JOIN dim_date ON fact_order.date_id = dim_date.date_id
WHERE dim_date.year = 2025 GROUP BY dim_region.region_name, dim_date.quarter
ORDER BY dim_region.region_name, dim_date.quarter""",
    },
    {
        "id": "deterministic_region_two_metrics",
        "query": "按地区统计订单金额合计和订单数。",
        "tables": ("fact_order", "dim_region"),
        "metrics": ("GMV", "ORDER_COUNT"),
        "reference": """SELECT dim_region.region_name AS region, SUM(fact_order.order_amount) AS GMV,
COUNT(*) AS ORDER_COUNT
FROM fact_order LEFT JOIN dim_region ON fact_order.region_id = dim_region.region_id
GROUP BY dim_region.region_name ORDER BY dim_region.region_name""",
        "deterministic_supported": True,
    },
)


def readonly_only(connection, cursor, statement, parameters, context, executemany):
    keyword = statement.lstrip().split(None, 1)[0].upper() if statement.strip() else ""
    if keyword not in {"SELECT", "EXPLAIN"}:
        raise RuntimeError("L2 对照仅允许 SELECT 与 EXPLAIN")


def normalize(value: Any) -> Any:
    if value is None:
        return None
    try:
        number = Decimal(str(value))
        return number.normalize() if number.is_finite() else str(value)
    except (InvalidOperation, ValueError):
        return str(value)


def projections(sql: str, schema: list[dict[str, Any]]) -> list[tuple[str, str]]:
    tree = sqlglot.parse_one(sql, read="mysql")
    if not isinstance(tree, exp.Select) or len(list(tree.find_all(exp.Select))) != 1:
        raise ValueError("Evaluation supports a single aggregate SELECT without subqueries")
    known = {table["name"]: {column["name"] for column in table["columns"]} for table in schema}
    tables = list(tree.find_all(exp.Table))
    if any(table.db or table.catalog or table.name not in known for table in tables):
        raise ValueError("Table outside the fixed candidate schema")
    aliases = {table.alias_or_name: table.name for table in tables}

    def canonical(node: exp.Expression) -> exp.Expression:
        if isinstance(node, exp.Column):
            possible = [aliases[node.table]] if node.table in aliases else []
            if not node.table:
                possible = [table for table in aliases.values() if node.name in known[table]]
            if node.db or node.catalog or len(possible) != 1 or node.name not in known[possible[0]]:
                raise ValueError("Column outside the fixed candidate schema")
            return exp.column(node.name, table=possible[0])
        if isinstance(node, exp.Count) and isinstance(node.this, exp.Literal) and not node.this.is_string:
            return exp.Count(this=exp.Star())
        return node

    projection_aliases = {
        item.alias_or_name
        for item in tree.expressions
        if isinstance(item, exp.Alias)
    }
    for column in tree.find_all(exp.Column):
        if not column.table and column.name in projection_aliases:
            continue
        canonical(column)
    result = []
    for item in tree.expressions:
        expression = item.this if isinstance(item, exp.Alias) else item
        result.append((item.alias_or_name, expression.transform(canonical).sql(dialect="mysql")))
    if len({key for key, _ in result}) != len(result):
        raise ValueError("Duplicate output column labels")
    return result


def comparable_rows(rows: list[dict[str, Any]], columns: list[tuple[str, str]]) -> list[Any]:
    """按已校验的投影顺序比较值。别名不参与语义比较，缺失别名时使用结果列顺序。"""
    comparable = []
    for row in rows:
        ordered = list(row.values())
        if len(ordered) != len(columns):
            raise ValueError("Result column count differs from the validated projection")
        if columns and all(key and key in row for key, _ in columns):
            selected = [row[key] for key, _ in columns]
        else:
            selected = ordered
        comparable.append(tuple(normalize(value) for value in selected))
    return sorted(comparable, key=repr)


def _aggregate_signature(expression: exp.Expression) -> tuple[str, bool, set[str]] | None:
    aggregate = expression
    if isinstance(aggregate, exp.Alias):
        aggregate = aggregate.this
    if isinstance(aggregate, exp.Sum):
        kind = "sum"
    elif isinstance(aggregate, exp.Count):
        kind = "count"
    else:
        return None
    columns = {column.name for column in aggregate.find_all(exp.Column)}
    return kind, bool(aggregate.args.get("distinct")), columns


def _canonical_expression(expression: str) -> str:
    return " ".join(expression.lower().split())


def _compatible_projection(actual: tuple[str, str], expected: tuple[str, str]) -> bool:
    actual_expression = sqlglot.parse_one(actual[1], read="mysql")
    expected_expression = sqlglot.parse_one(expected[1], read="mysql")
    actual_aggregate = _aggregate_signature(actual_expression)
    expected_aggregate = _aggregate_signature(expected_expression)
    if expected_aggregate is None or actual_aggregate is None:
        return expected_aggregate is None and actual_aggregate is None and (
            _canonical_expression(actual[1]) == _canonical_expression(expected[1])
        )
    actual_kind, actual_distinct, actual_columns = actual_aggregate
    expected_kind, expected_distinct, expected_columns = expected_aggregate
    if actual_kind != expected_kind or actual_distinct != expected_distinct:
        return False
    if expected_kind == "count" and not expected_distinct:
        return True
    return expected_columns.issubset(actual_columns)


def _query_shape(sql: str, schema: list[dict[str, Any]]) -> dict[str, Any]:
    tree = sqlglot.parse_one(sql, read="mysql")
    known = {table["name"]: {column["name"] for column in table["columns"]} for table in schema}
    tables = list(tree.find_all(exp.Table))
    aliases = {table.alias_or_name: table.name for table in tables}

    def canonical(node: exp.Expression) -> str:
        value = node.copy()
        for column in value.find_all(exp.Column):
            possible = [aliases[column.table]] if column.table in aliases else []
            if not column.table:
                possible = [table for table in aliases.values() if column.name in known[table]]
            if column.db or column.catalog or len(possible) != 1 or column.name not in known[possible[0]]:
                raise ValueError("Column outside the fixed candidate schema")
            column.set("table", exp.to_identifier(possible[0]))
        return _canonical_expression(value.sql(dialect="mysql"))

    projection_aliases = {
        item.alias_or_name
        for item in tree.expressions
        if isinstance(item, exp.Alias)
    }
    group = tree.args.get("group")
    order = tree.args.get("order")
    joins = {}
    for table in tables:
        for join in table.args.get("joins", []) or []:
            target = join.this
            if isinstance(target, exp.Table):
                joins[target.name] = str(join.args.get("kind") or "INNER").upper()
    return {
        "has_limit": tree.args.get("limit") is not None,
        "has_order": bool(order and order.expressions),
        "group": [canonical(item) for item in (group.expressions if group else [])],
        "joins": joins,
    }


def _requests_result_order(query: str) -> bool:
    return re.search(r"(排序|从高到低|从低到高|升序|降序|最高|最低|前\s*\d+|top\s*\d+)", query, re.IGNORECASE) is not None


def _validate_query_shape(query: str, actual: dict[str, Any], expected: dict[str, Any]) -> None:
    if actual["has_limit"] != expected["has_limit"]:
        raise ValueError("Generated LIMIT differs from the approved reference")
    if _requests_result_order(query) and actual["has_order"] != expected["has_order"]:
        raise ValueError("Generated ORDER BY differs from the approved reference")
    if actual["group"] != expected["group"]:
        raise ValueError("Generated GROUP BY differs from the approved reference")
    if "保留" in query and "没有匹配" in query:
        for table, kind in expected["joins"].items():
            if kind == "LEFT" and actual["joins"].get(table) != "LEFT":
                raise ValueError("Generated JOIN does not preserve unmatched rows")


def _validate_projections(actual: list[tuple[str, str]], expected: list[tuple[str, str]]) -> None:
    if len(actual) != len(expected) or any(
        not _compatible_projection(found, approved) for found, approved in zip(actual, expected)
    ):
        raise ValueError("Generated projections differ from the approved reference")



def results_match(actual_rows, actual_columns, expected_rows, expected_columns, actual_truncated, expected_truncated) -> bool:
    """空参考结果也是有效结果；截断的任一侧都不能当作匹配。"""
    return (
        not actual_truncated and not expected_truncated
        and comparable_rows(actual_rows, actual_columns) == comparable_rows(expected_rows, expected_columns)
    )


def percentile(values: list[float], fraction: float) -> float:
    ordered = sorted(values)
    if not ordered:
        raise ValueError("Percentiles require at least one observation")
    return ordered[max(0, ceil(fraction * len(ordered)) - 1)]


class MeasuredModel:
    def __init__(self, model: Any) -> None:
        self.model = model
        self.calls = 0
        self.ttft_ms: list[float] = []
        self.usage: Any = None
        self.returned_model: Any = None
        self.finish_reason: Any = None

    async def ainvoke(self, prompt: str) -> Any:
        self.calls += 1
        stream_started = time.perf_counter()
        first_token_recorded = False
        chunks = []
        try:
            async for chunk in self.model.astream(prompt):
                if not first_token_recorded and getattr(chunk, "text", ""):
                    self.ttft_ms.append(round((time.perf_counter() - stream_started) * 1000, 2))
                    first_token_recorded = True
                chunks.append(chunk)
        except Exception:
            if chunks:
                message = None
                for item in chunks:
                    message = item if message is None else message + item
            if message is None:
                raise
        else:
            message = None
            for item in chunks:
                message = item if message is None else message + item
        metadata = getattr(message, "response_metadata", {}) or {}
        self.usage = getattr(message, "usage_metadata", None) or metadata.get("token_usage")
        self.returned_model = metadata.get("model_name") or metadata.get("model")
        self.finish_reason = metadata.get("finish_reason") or metadata.get("stop_reason")
        return message


async def run_case(mode: str, model: Any, state: dict[str, Any], reference: str,
                   warehouse: DataWarehouseRepository, budget: int) -> dict[str, Any]:
    measured = MeasuredModel(model)
    context = DataAgentContext(
        llm=measured, sql_llm=measured, embeddings=None, reranker=None, vectors=None,
        values=None, meta=None, warehouse=warehouse,
        sql_context_max_chars=budget if mode == "compact" else None,
    )
    started = time.perf_counter()
    result: dict[str, Any] = {
        "mode": mode, "prompt_chars": 0, "prompt_prepare_ms": 0,
        "provider_network_split_available": False, "result_matches_reference": False,
        "retry_count": 0, "retry_errors": [],
    }
    invoke_started = time.perf_counter()
    try:
        expected_columns = projections(reference, state["table_infos"])
        expected_shape = _query_shape(reference, state["table_infos"])
        sql = ""
        for attempt in range(3):
            retry_state = {**state, "sql": sql, "error": result["retry_errors"][-1] if result["retry_errors"] else None}
            prompt_started = time.perf_counter()
            prompt = prepare_sql_prompt(retry_state, context, correction=attempt > 0)
            result["prompt_chars"] = max(result["prompt_chars"], len(prompt))
            result["prompt_prepare_ms"] += round((time.perf_counter() - prompt_started) * 1000, 2)
            raw = await _invoke_text(context, prompt, sql=True)
            sql = _extract_sql(raw)
            result["sql"] = sql
            try:
                validation_started = time.perf_counter()
                ensure_explainable_sql(sql)
                ensure_supported_dimension(state["query"])
                ensure_grouping_intent(state["query"], sql)
                ensure_query_structure(state["query"], sql, state["table_infos"], reject_nested=True)
                actual_columns = projections(sql, state["table_infos"])
                _validate_projections(actual_columns, expected_columns)
                _validate_query_shape(state["query"], _query_shape(sql, state["table_infos"]), expected_shape)
                result["sql_validation_ms"] = round((time.perf_counter() - validation_started) * 1000, 2)
                explain_started = time.perf_counter()
                await warehouse.explain(sql)
                result["explain_ms"] = round((time.perf_counter() - explain_started) * 1000, 2)
                break
            except Exception as error:
                if attempt >= 2:
                    raise
                result["retry_count"] = attempt + 1
                result["retry_errors"].append(str(error)[:256])
        await warehouse.explain(reference)
        execute_started = time.perf_counter()
        actual_rows, actual_truncated = await warehouse.execute_readonly(sql)
        result["database_execute_ms"] = round((time.perf_counter() - execute_started) * 1000, 2)
        reference_started = time.perf_counter()
        expected_rows, expected_truncated = await warehouse.execute_readonly(reference)
        result["reference_execute_ms"] = round((time.perf_counter() - reference_started) * 1000, 2)
        result.update(
            row_count=len(actual_rows), reference_row_count=len(expected_rows),
            truncated=actual_truncated,
            reference_has_rows=bool(expected_rows),
            result_matches_reference=results_match(
                actual_rows, actual_columns, expected_rows, expected_columns, actual_truncated, expected_truncated
            ),
        )
    except Exception as error:
        result["error_type"] = type(error).__name__
        result["error_code"] = getattr(error, "code", None)
        result["error_message"] = str(error)[:256]
    finally:
        result["model_round_trip_ms"] = result.get(
            "model_round_trip_ms", round((time.perf_counter() - invoke_started) * 1000, 2)
        )
        result["model_calls"] = measured.calls
        result["llm_ttft_ms"] = round(mean(measured.ttft_ms), 2) if measured.ttft_ms else None
        result["total_ms"] = round((time.perf_counter() - started) * 1000, 2)
        result["usage"] = measured.usage
        result["returned_model"] = measured.returned_model
        result["finish_reason"] = measured.finish_reason
    return result


async def run_deterministic_case(state: dict[str, Any], reference: str,
                                 meta: MetaRepository, warehouse: DataWarehouseRepository) -> dict[str, Any]:
    started = time.perf_counter()
    result: dict[str, Any] = {
        "mode": "deterministic", "prompt_chars": 0, "model_round_trip_ms": 0,
        "provider_network_split_available": False, "result_matches_reference": False,
    }
    parse_started = time.perf_counter()
    plan = parse_query(state["query"])
    result["plan_parse_ms"] = round((time.perf_counter() - parse_started) * 1000, 2)
    if plan is None:
        result["error_type"] = "DETERMINISTIC_PLAN_NOT_MATCHED"
        result["total_ms"] = round((time.perf_counter() - started) * 1000, 2)
        return result
    schema_started = time.perf_counter()
    compiled = await compile_query(plan, meta, warehouse)
    result["schema_prepare_ms"] = round((time.perf_counter() - schema_started) * 1000, 2)
    sql = compiled["sql"]
    result["sql"] = sql
    ensure_explainable_sql(sql)
    ensure_grouping_intent(state["query"], sql)
    actual_columns = projections(sql, state["table_infos"])
    expected_columns = projections(reference, state["table_infos"])
    try:
        _validate_projections(actual_columns, expected_columns)
        _validate_query_shape(
            state["query"], _query_shape(sql, state["table_infos"]),
            _query_shape(reference, state["table_infos"]),
        )
    except ValueError as error:
        result["error_type"] = type(error).__name__
        result["error_message"] = str(error)[:256]
        result["total_ms"] = round((time.perf_counter() - started) * 1000, 2)
        return result
    explain_started = time.perf_counter()
    await warehouse.explain(sql)
    await warehouse.explain(reference)
    result["explain_ms"] = round((time.perf_counter() - explain_started) * 1000, 2)
    execute_started = time.perf_counter()
    actual_rows, actual_truncated = await warehouse.execute_readonly(sql)
    result["database_execute_ms"] = round((time.perf_counter() - execute_started) * 1000, 2)
    reference_started = time.perf_counter()
    expected_rows, expected_truncated = await warehouse.execute_readonly(reference)
    result["reference_execute_ms"] = round((time.perf_counter() - reference_started) * 1000, 2)
    result.update(
        row_count=len(actual_rows), reference_row_count=len(expected_rows), truncated=actual_truncated,
        reference_has_rows=bool(expected_rows),
        result_matches_reference=results_match(
            actual_rows, actual_columns, expected_rows, expected_columns, actual_truncated, expected_truncated
        ),
    )
    result["total_ms"] = round((time.perf_counter() - started) * 1000, 2)
    return result


def summarize(report: dict[str, Any]) -> None:
    report["summary"] = {}
    report["by_case"] = {}
    for mode in ("legacy", "compact", "deterministic"):
        cases = [case for case in report["cases"] if case["mode"] == mode]
        if not cases:
            continue
        round_trips = [case["model_round_trip_ms"] for case in cases]
        report["summary"][mode] = {
            "calls": len(cases), "correct": sum(case["result_matches_reference"] for case in cases),
            "median_model_round_trip_ms": median(round_trips),
            "p90_model_round_trip_ms": percentile(round_trips, 0.90),
            "p95_model_round_trip_ms": percentile(round_trips, 0.95),
            "mean_model_round_trip_ms": mean(round_trips),
            "max_model_round_trip_ms": max(round_trips),
            "median_total_ms": median(case["total_ms"] for case in cases),
            "median_prompt_chars": median(case["prompt_chars"] for case in cases),
        }
    model_case_ids = sorted({case["case_id"] for case in report["cases"] if case["mode"] in {"legacy", "compact"}})
    for case_id in model_case_ids:
        report["by_case"][case_id] = {}
        for mode in ("legacy", "compact"):
            cases = [case for case in report["cases"] if case["case_id"] == case_id and case["mode"] == mode]
            if not cases:
                continue
            round_trips = [case["model_round_trip_ms"] for case in cases]
            report["by_case"][case_id][mode] = {
                "calls": len(cases),
                "correct": sum(case["result_matches_reference"] for case in cases),
                "median_model_round_trip_ms": median(round_trips),
                "p90_model_round_trip_ms": percentile(round_trips, 0.90),
                "p95_model_round_trip_ms": percentile(round_trips, 0.95),
                "max_model_round_trip_ms": max(round_trips),
                "median_prompt_chars": median(case["prompt_chars"] for case in cases),
            }
        legacy = {case["round"]: case for case in report["cases"]
                  if case["case_id"] == case_id and case["mode"] == "legacy"}
        compact = {case["round"]: case for case in report["cases"]
                   if case["case_id"] == case_id and case["mode"] == "compact"}
        paired_rounds = sorted(legacy.keys() & compact.keys())
        report["by_case"][case_id]["paired"] = {
            "pairs": len(paired_rounds),
            "compact_faster_pairs": sum(compact[round_index]["model_round_trip_ms"] < legacy[round_index]["model_round_trip_ms"]
                                         for round_index in paired_rounds),
            "legacy_only_correct_pairs": sum(legacy[round_index]["result_matches_reference"]
                                             and not compact[round_index]["result_matches_reference"]
                                             for round_index in paired_rounds),
            "compact_only_correct_pairs": sum(compact[round_index]["result_matches_reference"]
                                               and not legacy[round_index]["result_matches_reference"]
                                               for round_index in paired_rounds),
            "both_correct_pairs": sum(compact[round_index]["result_matches_reference"]
                                       and legacy[round_index]["result_matches_reference"]
                                       for round_index in paired_rounds),
        }
    supported = sum(bool(case.get("deterministic_supported")) for case in CASES)
    expected_cases = report["rounds"] * (len(CASES) * 2 + supported)
    passed = (len(report["cases"]) == expected_cases
              and all(case["result_matches_reference"] for case in report["cases"]))
    report["status"] = "correctness_passed" if passed else "comparison_failed"
    report["latency_improvement_established"] = False
    report["sequential_model_calls"] = sum(case["mode"] in {"legacy", "compact"} for case in report["cases"])
    report["model_identity_scope"] = "same_requested_route_and_options; physical_backend_identity_not_exposed"
    report["limitations"] = [
        "Small alternating-order sample, not a controlled latency distribution",
        "Model round-trip combines provider processing and network transit; gateway does not expose an independent split",
        "Gateway-reported token/cache usage is not independently measured",
        "Does not cover retrieval, planning, queueing, cancellation or SSE",
    ]


async def run(output_path: Path, rounds: int) -> dict[str, Any]:
    settings = load_settings()
    engines = create_analytics_engines(settings)
    if set(engines) != {"meta", "dw"}:
        raise RuntimeError("Meta 与 DW 的连接配置均为 L2 对照必需项")
    for engine in engines.values():
        event.listen(engine.sync_engine, "before_cursor_execute", readonly_only)
    sessions = {name: create_session_factory(engine) for name, engine in engines.items()}
    report: dict[str, Any] = {
        "version": "analytics-l2-context-comparison.v3",
        "started_at": datetime.now(timezone.utc).isoformat(),
        "mode": "fixed_model_route_legacy_compact_deterministic_sql_generation_and_readonly_execution",
        "production_flags": {"deterministic": settings.analytics_deterministic_enabled,
                             "compact": settings.analytics_compact_context_enabled},
        "requested_single_client_concurrency": 1,
        "model_identity_scope": "fixed_requested_route_and_options; physical_backend_identity_may_not_be_exposed",
        "timing_scope": {
            "model_round_trip_ms": "provider execution plus network transit combined",
            "provider_vs_network_split": "not independently exposed by the configured gateway",
            "database_execute_ms": "timed separately after SQL validation and EXPLAIN",
        },
        "rounds": rounds, "cases": [], "status": "incomplete",
        "exclusions": ["embedding", "milvus", "elasticsearch", "graph_planning", "queue", "sse"],
    }
    output_path.parent.mkdir(parents=True, exist_ok=True)

    def save() -> None:
        output_path.write_text(json.dumps(report, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")

    try:
        options: dict[str, Any] = {}
        if settings.analytics_llm_reasoning_effort is not None:
            options["reasoning_effort"] = settings.analytics_llm_reasoning_effort
        if settings.analytics_llm_max_output_tokens is not None:
            options["max_tokens"] = settings.analytics_llm_max_output_tokens
        if options and settings.llm_provider != "openai":
            raise ValueError("SQL model options require the existing OpenAI-compatible provider")
        llm_settings = settings.model_copy(update={"llm_model": settings.analytics_llm_model or settings.llm_model})
        model = build_llm(llm_settings)
        if options:
            model = model.bind(**options)
        report["model"] = {"requested": llm_settings.llm_model, "provider": settings.llm_provider,
                           "temperature": 0, "options": options,
                           "streaming_transport": settings.llm_request_streaming_enabled}
        meta_started = time.perf_counter()
        async with sessions["meta"]() as session:
            repository = MetaRepository(session)
            tables = await repository.list_tables()
            columns = await repository.list_columns()
            metrics = await repository.list_metrics()
        report["meta_schema_prepare_ms"] = round((time.perf_counter() - meta_started) * 1000, 2)
        for round_index in range(rounds):
            for case_index, case in enumerate(CASES):
                deterministic_plan = parse_query(case["query"])
                if bool(case.get("deterministic_supported")) != (deterministic_plan is not None):
                    raise ValueError("Deterministic support case does not match the current compiler boundary")
                if deterministic_plan is not None and not case.get("deterministic_supported"):
                    raise ValueError("A comparison question unexpectedly matches L1")
                selected_tables = [table for table in tables if table.name in case["tables"]]
                selected_metrics = [asdict(metric) for metric in metrics if metric.name in case["metrics"]]
                if {table.name for table in selected_tables} != set(case["tables"]) or {metric["name"] for metric in selected_metrics} != set(case["metrics"]):
                    raise ValueError("Selected tables or approved metrics are missing in Meta")
                table_infos = [{**asdict(table), "columns": [asdict(column) for column in columns if column.table_id == table.id]}
                               for table in selected_tables]
                state = {"query": case["query"], "table_infos": table_infos,
                         "metric_infos": selected_metrics, "retrieved_values": []}
                report["candidate_sha256"] = report.get("candidate_sha256", {})
                report["candidate_sha256"][case["id"]] = hashlib.sha256(
                    json.dumps(state, ensure_ascii=False, sort_keys=True).encode("utf-8")).hexdigest()
                modes = ("legacy", "compact") if (round_index + case_index) % 2 == 0 else ("compact", "legacy")
                for mode in modes:
                    async with sessions["dw"]() as session:
                        warehouse = DataWarehouseRepository(session, max_rows=settings.analytics_max_result_rows,
                                                            timeout_seconds=settings.analytics_query_timeout_seconds)
                        context_started = time.perf_counter()
                        date_info, _ = await warehouse.context_info()
                        context_prepare_ms = round((time.perf_counter() - context_started) * 1000, 2)
                        result = await run_case(mode, model, {**state, "date_info": date_info},
                                                case["reference"], warehouse, settings.analytics_context_max_chars)
                        result["warehouse_context_prepare_ms"] = context_prepare_ms
                    result.update(case_id=case["id"], round=round_index + 1, query=case["query"])
                    report["cases"].append(result)
                    save()
                    print(json.dumps({key: result.get(key) for key in ("case_id", "mode", "model_round_trip_ms", "prompt_prepare_ms", "database_execute_ms", "prompt_chars", "result_matches_reference", "error_code")}), flush=True)
                if case.get("deterministic_supported"):
                    async with sessions["meta"]() as meta_session, sessions["dw"]() as dw_session:
                        meta_repository = MetaRepository(meta_session)
                        warehouse = DataWarehouseRepository(dw_session, max_rows=settings.analytics_max_result_rows,
                                                            timeout_seconds=settings.analytics_query_timeout_seconds)
                        result = await run_deterministic_case(state, case["reference"], meta_repository, warehouse)
                    result.update(case_id=case["id"], round=round_index + 1, query=case["query"])
                    report["cases"].append(result)
                    save()
                    print(json.dumps({key: result.get(key) for key in ("case_id", "mode", "plan_parse_ms", "schema_prepare_ms", "database_execute_ms", "result_matches_reference", "error_type")}), flush=True)
        summarize(report)
        report["finished_at"] = datetime.now(timezone.utc).isoformat()
        save()
        return report
    finally:
        await asyncio.gather(*(engine.dispose() for engine in engines.values()))


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--execute", action="store_true", help="确认真实模型调用及 Meta/DW 只读对账")
    parser.add_argument("--rounds", type=int, choices=range(1, 21), default=1,
                        help="每题原/紧凑配对轮数（四题每轮八次模型请求；最大 160 次）")
    parser.add_argument("--output", type=Path, default=Path(".deploy/analytics-l2-20261215/fixed-suite.json"))
    args = parser.parse_args()
    if not args.execute:
        parser.error("需要显式传入 --execute")
    model_cases = len(CASES)
    requested_model_calls = args.rounds * model_cases * 2
    if requested_model_calls > 500:
        parser.error("请求的模型调用数超过 500 条安全上限")
    result = asyncio.run(run(args.output, args.rounds))
    print(json.dumps({"status": result["status"], "summary": result["summary"]}, ensure_ascii=False))
    raise SystemExit(0 if result["status"] == "correctness_passed" else 1)
