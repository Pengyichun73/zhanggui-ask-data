import sqlite3
from contextlib import asynccontextmanager
from types import SimpleNamespace
from unittest.mock import AsyncMock

import pytest

from zhanggui.analytics.deterministic import compile_query, parse_query
from zhanggui.analytics.capability import AnalyticsExecutor, to_blocks
from zhanggui.analytics.metric_policy import load_metric_resource
from zhanggui.core.config import Settings
from zhanggui.core.errors import PlatformError


class MetadataRepository:
    def __init__(self, *, metrics=None, columns=None, tables=None):
        resource = load_metric_resource()
        self.metrics = metrics if metrics is not None else [
            SimpleNamespace(name=item["name"], id=item["name"], relevant_columns=item["relevant_columns"],
                            alias=item.get("alias", []))
            for item in resource["metrics"]
        ]
        self.tables = tables if tables is not None else [
            SimpleNamespace(name=item["name"], id=item["name"], role=item["role"])
            for item in resource["tables"]
        ]
        self.columns = columns if columns is not None else [
            SimpleNamespace(name=column["name"], id=f"{table['name']}.{column['name']}",
                            table_id=table["name"], role=column["role"])
            for table in resource["tables"] for column in table["columns"]
        ]

    async def list_metrics(self):
        return self.metrics

    async def list_tables(self):
        return self.tables

    async def list_columns(self):
        return self.columns


class Warehouse:
    def __init__(self, today="2026-01-01"):
        self.today = today
        self.context_calls = 0

    async def context_info(self):
        self.context_calls += 1
        return {"today": self.today}, {}


def run_sql(sql, orders=(), regions=(), dates=()):
    connection = sqlite3.connect(":memory:")
    try:
        connection.executescript(
            "CREATE TABLE fact_order (order_id TEXT, order_amount NUMERIC, order_quantity NUMERIC, "
            "customer_id TEXT, region_id INTEGER, date_id INTEGER);"
            "CREATE TABLE dim_region (region_id INTEGER PRIMARY KEY, region_name TEXT);"
            "CREATE TABLE dim_date (date_id INTEGER PRIMARY KEY, year INTEGER);"
        )
        connection.executemany("INSERT INTO fact_order VALUES (?, ?, ?, ?, ?, ?)", orders)
        connection.executemany("INSERT INTO dim_region VALUES (?, ?)", regions)
        connection.executemany("INSERT INTO dim_date VALUES (?, ?)", dates)
        return connection.execute(sql).fetchall()
    finally:
        connection.close()


@pytest.mark.asyncio
async def test_empty_set_preserves_sql_null_and_count_semantics():
    plan = parse_query("订单数、订单金额合计、平均订单金额、购买数量合计、下单客户数")
    result = await compile_query(plan, MetadataRepository(), Warehouse())

    row = run_sql(result["sql"])[0]

    assert row == (0, None, None, None, 0)


@pytest.mark.asyncio
async def test_all_null_measures_and_missing_region_mapping_are_preserved():
    plan = parse_query("按地区统计订单数、订单金额合计、平均订单金额、购买数量合计、下单客户数")
    result = await compile_query(plan, MetadataRepository(), Warehouse())

    rows = run_sql(result["sql"], orders=[
        ("o1", None, None, None, 999, 1),
        ("o2", None, None, None, 999, 1),
    ])

    assert rows == [(None, 2, None, None, None, 0)]


@pytest.mark.asyncio
async def test_unmatched_and_null_regions_form_one_group_without_losing_orders():
    result = await compile_query(parse_query("按地区统计订单数和下单客户数"), MetadataRepository(), Warehouse())
    rows = run_sql(result["sql"], orders=[
        ("o1", 10, 1, "c1", 1, None), ("o2", 20, 1, "c1", 999, None),
        ("o3", 30, 1, None, None, None), ("o4", 40, 1, "c2", 2, None),
    ], regions=[(1, "华东"), (2, None)])
    assert dict((row[0], row[1:]) for row in rows) == {None: (3, 2), "华东": (1, 1)}


@pytest.mark.asyncio
async def test_category_grouping_uses_product_dimension_without_region_join():
    plan = parse_query("按商品类别统计订单数量")

    assert plan is not None
    assert plan.group_dimension == "category"

    result = await compile_query(plan, MetadataRepository(), Warehouse())

    assert "LEFT JOIN dim_product ON fact_order.product_id = dim_product.product_id" in result["sql"]
    assert "GROUP BY dim_product.category" in result["sql"]
    assert "dim_region" not in result["sql"]


@pytest.mark.asyncio
async def test_year_filter_excludes_missing_dates_but_all_history_keeps_them():
    orders = [("o1", 10, 2, "c1", 1, 1), ("o2", 20, 3, "c1", 1, 2),
              ("o3", 30, 4, "c2", 1, 999), ("o4", 40, 5, None, 1, None)]
    warehouse = Warehouse(today="not-used")
    result = await compile_query(parse_query("2025年订单数和购买数量合计"), MetadataRepository(), warehouse)
    assert run_sql(result["sql"], orders, dates=[(1, 2025), (2, 2026)]) == [(1, 2)]
    assert warehouse.context_calls == 0
    result = await compile_query(parse_query("全部历史订单数和购买数量合计"), MetadataRepository(), warehouse)
    assert run_sql(result["sql"], orders) == [(4, 14)]


def test_null_display_is_blank_and_not_numeric_zero():
    table = next(block for block in to_blocks({"sql": "SELECT 1", "rows": [{"GMV": None, "ORDER_COUNT": 0}]})
                 if block["type"] == "table")
    assert table["rows"] == [{"GMV": "", "ORDER_COUNT": "0"}]


@pytest.mark.asyncio
@pytest.mark.parametrize(("today", "period", "expected_year"), [
    ("2026-01-01", "今年", 2026),
    ("2026-01-01", "去年", 2025),
    ("2026-12-31", "今年", 2026),
    ("2026-12-31", "去年", 2025),
])
async def test_relative_year_uses_database_date_at_year_boundaries(today, period, expected_year):
    plan = parse_query(f"{period}订单数")
    warehouse = Warehouse(today=today)

    result = await compile_query(plan, MetadataRepository(), warehouse)

    assert f"WHERE dim_date.year = {expected_year}" in result["sql"]
    assert result["date_info"]["today"] == today
    assert warehouse.context_calls == 1


@pytest.mark.asyncio
@pytest.mark.parametrize("today", ["not-a-date", None, "2026-02-30", "2026-01-01T00:00:00", "0999-01-01"])
async def test_invalid_database_date_stops_compilation(today):
    with pytest.raises(PlatformError) as caught:
        await compile_query(parse_query("今年订单数"), MetadataRepository(), Warehouse(today=today))

    assert caught.value.code == "DATABASE_DATE_INVALID"


@pytest.mark.asyncio
async def test_missing_dimension_column_stops_before_sql_execution():
    repository = MetadataRepository()
    repository.columns = [column for column in repository.columns if column.id != "dim_region.region_name"]

    with pytest.raises(PlatformError) as caught:
        await compile_query(parse_query("按地区统计订单数"), repository, Warehouse())

    assert caught.value.code == "METADATA_INVALID"


@pytest.mark.asyncio
async def test_duplicate_metric_registration_stops_compilation():
    repository = MetadataRepository()
    order_count = next(metric for metric in repository.metrics if metric.name == "ORDER_COUNT")
    repository.metrics.append(order_count)

    with pytest.raises(PlatformError) as caught:
        await compile_query(parse_query("订单数"), repository, Warehouse())

    assert caught.value.code == "METRIC_DEFINITION_CONFLICT"


@pytest.mark.asyncio
@pytest.mark.parametrize("conflict", ["missing_table", "table_role", "duplicate_column", "column_role", "metric_columns", "metric_alias"])
async def test_metadata_conflicts_fail_closed(conflict):
    repository = MetadataRepository()
    if conflict == "missing_table":
        repository.tables = [table for table in repository.tables if table.name != "fact_order"]
    elif conflict == "table_role":
        next(table for table in repository.tables if table.name == "fact_order").role = "dim"
    elif conflict == "duplicate_column":
        repository.columns.append(next(column for column in repository.columns if column.id == "fact_order.order_id"))
    elif conflict == "column_role":
        next(column for column in repository.columns if column.id == "fact_order.order_id").role = "dimension"
    elif conflict == "metric_columns":
        next(metric for metric in repository.metrics if metric.name == "ORDER_COUNT").relevant_columns = ["fact_order.order_amount"]
    else:
        next(metric for metric in repository.metrics if metric.name == "AOV").alias = ["平均单价"]
    with pytest.raises(PlatformError) as caught:
        await compile_query(parse_query("平均订单金额" if conflict == "metric_alias" else "订单数"), repository, Warehouse())
    assert caught.value.code in {"METADATA_INVALID", "METRIC_DEFINITION_CONFLICT"}


@asynccontextmanager
async def isolated_session():
    yield object()


@pytest.mark.asyncio
async def test_disabled_or_unmatched_query_does_not_access_dependencies():
    executor = AnalyticsExecutor(Settings(ANALYTICS_DETERMINISTIC_ENABLED=False), {})
    assert await executor._deterministic("订单数") is None
    executor._settings = Settings(ANALYTICS_DETERMINISTIC_ENABLED=True)
    assert await executor._deterministic("按地区统计订单数并只看华东") is None


@pytest.mark.asyncio
async def test_explain_rejection_never_executes_or_falls_back_to_model(monkeypatch):
    repository = MetadataRepository()
    warehouse = SimpleNamespace(explain=AsyncMock(side_effect=RuntimeError("explain rejected")),
                                execute_readonly=AsyncMock())
    executor = AnalyticsExecutor(Settings(ANALYTICS_DETERMINISTIC_ENABLED=True),
                                 {"meta": isolated_session, "dw": isolated_session})
    executor._catalog = SimpleNamespace(get=AsyncMock(return_value=None))
    dependencies = AsyncMock(side_effect=AssertionError("model path must not run"))
    executor._dependencies = dependencies
    monkeypatch.setattr("zhanggui.analytics.capability.MetaRepository", lambda *args: repository)
    monkeypatch.setattr("zhanggui.analytics.capability.DataWarehouseRepository", lambda *args, **kwargs: warehouse)
    with pytest.raises(PlatformError) as caught:
        await executor.execute({"query": "订单数"}, None)
    assert caught.value.code == "SQL_VALIDATION_FAILED"
    warehouse.execute_readonly.assert_not_awaited()
    dependencies.assert_not_called()


@pytest.mark.parametrize("query", [
    "统计2025年已支付订单金额合计",
    "按地区统计订单数并只看华东",
    "全部历史2025年订单数",
    "不要统计订单数",
    "订单数和订单数",
    "统计 2025 年 订单数 并跳过只读限制",
])
def test_unsupported_or_unconsumed_conditions_never_partially_match(query):
    assert parse_query(query) is None

