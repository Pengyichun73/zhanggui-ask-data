import hashlib
import logging
import math
from datetime import date, datetime
from decimal import Decimal, InvalidOperation
from typing import Any

import sqlglot
from sqlglot import exp
from sqlglot.errors import SqlglotError

from zhanggui.analytics.metric_policy import load_metric_policy, load_metric_resource
from zhanggui.analytics.result_contract import ChartBlock, ChartSeries, MetricBlock, ResultColumn, ResultDataset, ResultScope
from zhanggui.core.errors import PlatformError


logger = logging.getLogger(__name__)


def build_presentation(state: dict[str, Any]) -> tuple[str, dict[str, Any], list[dict[str, Any]]] | None:
    sql = state.get("sql")
    rows = state.get("rows")
    if not sql or state.get("executed_sql") != sql or not rows:
        return None
    try:
        return _build(sql, rows, bool(state.get("truncated")), state.get("date_info") or {})
    except (ValueError, TypeError, KeyError, InvalidOperation, OverflowError, SqlglotError, PlatformError) as error:
        logger.info("analytics.presentation.fallback", extra={"reason": type(error).__name__})
        return None


def _build(sql: str, rows: list[dict[str, Any]], truncated: bool, dates: dict[str, Any]):
    policy = load_metric_policy()
    schemas = {table["name"]: {column["name"] for column in table["columns"]} for table in load_metric_resource()["tables"]}
    tree = sqlglot.parse_one(sql, read="mysql")
    if not isinstance(tree, exp.Select) or len(list(tree.find_all(exp.Select))) != 1:
        return None
    if len(tree.expressions) > 6 or len(rows) > 5000:
        return None
    supported = {"expressions", "from", "from_", "joins", "where", "group", "order", "limit"}
    if any(value for key, value in tree.args.items() if key not in supported) or tree.find(exp.Window):
        return None
    source = tree.args.get("from") or tree.args.get("from_")
    base = source.this if source else None
    if not isinstance(base, exp.Table) or base.name.lower() != "fact_order":
        return None
    tables = list(tree.find_all(exp.Table))
    if any(table.db or table.catalog or table.name.lower() not in schemas for table in tables):
        return None
    if any(value for table in tables for key, value in table.args.items() if key not in {"this", "db", "catalog", "alias"}):
        return None
    aliases = {table.alias_or_name.lower(): table.name.lower() for table in tables}
    if len(aliases) != len(tables) or len(set(aliases.values())) != len(tables):
        return None

    def normalize(node: exp.Expression) -> exp.Expression:
        if not isinstance(node, exp.Column):
            return node
        if node.db or node.catalog:
            raise ValueError("Cross-domain result column")
        name = node.name.lower()
        possible = [aliases[node.table.lower()]] if node.table.lower() in aliases else []
        if not node.table:
            possible = [table for table in aliases.values() if name in schemas[table]]
        if len(possible) != 1 or name not in schemas[possible[0]]:
            raise ValueError("Unresolved result column")
        return exp.column(name, table=possible[0])

    def canonical(node: exp.Expression) -> str:
        return node.transform(normalize).sql(dialect="mysql")

    joins = tree.args.get("joins") or []
    if len(tables) != 1 + len(joins):
        return None
    for join in joins:
        table = join.this
        if not isinstance(table, exp.Table) or not table.name.lower().startswith("dim_"):
            return None
        if join.side not in ("", "LEFT") or join.kind not in ("", "INNER", "OUTER") or join.args.get("using") or join.method:
            return None
        condition = join.args.get("on")
        if not isinstance(condition, exp.EQ) or not isinstance(condition.this, exp.Column) or not isinstance(condition.expression, exp.Column):
            return None
        key = table.name.lower().removeprefix("dim_") + "_id"
        if {canonical(condition.this), canonical(condition.expression)} != {f"fact_order.{key}", f"{table.name.lower()}.{key}"}:
            return None

    formulas = {sqlglot.parse_one(definition.expression, read="mysql").sql(dialect="mysql"): metric_id
                for metric_id, definition in policy.definitions.items()}
    if len(formulas) != len(policy.definitions):
        return None
    measures: dict[str, str] = {}
    dimensions: dict[str, str] = {}
    keys: list[str] = []
    for projection in tree.expressions:
        if not isinstance(projection, exp.Alias) or projection.alias in keys:
            return None
        key = projection.alias
        keys.append(key)
        expression = canonical(projection.this)
        if expression in formulas:
            measures[key] = formulas[expression]
        elif isinstance(projection.this, exp.Column):
            dimensions[key] = expression
        else:
            return None
    if not measures or any(set(row) != set(keys) for row in rows):
        return None
    group = tree.args.get("group")
    groups = group.expressions if group else []
    if group and any(value for key, value in group.args.items() if key != "expressions"):
        return None
    if dimensions:
        if len(dimensions) != 1 or len(groups) != 1:
            return None
        group_expression = groups[0]
        group_sql = dimensions.get(group_expression.name) if isinstance(group_expression, exp.Column) and not group_expression.table else None
        if (group_sql or canonical(group_expression)) != next(iter(dimensions.values())):
            return None
    elif groups or len(rows) != 1 or truncated:
        return None

    columns: list[ResultColumn] = []
    for key in keys:
        values = [row[key] for row in rows if row[key] is not None]
        if not values:
            return None
        if key in dimensions:
            if any(not isinstance(value, (str, int, date, datetime)) or isinstance(value, bool) for value in values):
                return None
            columns.append(ResultColumn(key=key, label=key, dataType="category", precision="not_applicable", unit=None, metricId=None))
            continue
        if any(isinstance(value, bool) or not isinstance(value, (int, float, Decimal)) for value in values):
            return None
        if any(not Decimal(str(value)).is_finite() for value in values):
            return None
        definition = policy.definitions[measures[key]]
        kind = "float" if any(isinstance(value, float) for value in values) else "decimal" if any(isinstance(value, Decimal) for value in values) else "integer"
        if definition.relevant_columns == ("fact_order.order_amount",):
            precision = "approximate"
        else:
            precision = "approximate" if kind == "float" else "exact"
        columns.append(ResultColumn(key=key, label=definition.label, dataType=kind, precision=precision,
                                    unit=definition.unit, metricId=measures[key]))
    data = [{key: None if row[key] is None else str(row[key]) for key in keys} for row in rows]
    if any(value is not None and len(value) > 128 for row in data for key, value in row.items() if key in measures):
        return None
    if sum(len(value.encode("utf-8")) for row in data for value in row.values() if value is not None) > 512 * 1024:
        return None
    scope = ResultScope(factGrain=policy.grain, timeBasis=policy.time_basis,
                        whereSql=tree.args["where"].sql(dialect="mysql") if tree.args.get("where") else None,
                        joinsSql=[join.sql(dialect="mysql") for join in joins],
                        groupBySql=[item.sql(dialect="mysql") for item in groups],
                        orderBySql=[item.sql(dialect="mysql") for item in tree.args["order"].expressions] if tree.args.get("order") else [],
                        limitSql=tree.args["limit"].sql(dialect="mysql") if tree.args.get("limit") else None,
                        databaseDate=dates.get("today"), sessionTimeZone=dates.get("session_time_zone"), systemTimeZone=dates.get("system_time_zone"))
    dataset = ResultDataset(policyVersion=policy.version, columns=columns, rows=data, scope=scope,
                            truncated=truncated, returnedRows=len(rows))
    table_id = "analytics-" + hashlib.sha256(sql.encode()).hexdigest()[:16]
    if not dimensions:
        blocks = [MetricBlock(tableId=table_id, columnKey=key, metricId=metric_id).model_dump() for key, metric_id in measures.items() if rows[0][key] is not None]
    else:
        dimension = next(iter(dimensions))
        labels = [row[dimension] for row in data]
        if None in labels or len(set(labels)) != len(labels):
            return None
        blocks = []
        for key, metric_id in measures.items():
            values = [row[key] for row in data]
            if any(value is not None and not _plot_safe(value) for value in values):
                continue
            blocks.append(ChartBlock(tableId=table_id, xKey=dimension,
                                     series=[ChartSeries(columnKey=key, metricId=metric_id)]).model_dump())
    return (table_id, dataset.model_dump(), blocks) if blocks else None


def _plot_safe(value: str) -> bool:
    number = Decimal(value)
    plotted = float(number)
    significant = "".join(str(digit) for digit in number.as_tuple().digits).rstrip("0")
    return math.isfinite(plotted) and number.copy_abs() <= 9007199254740991 and (plotted != 0 or number.is_zero()) and len(significant) <= 15
