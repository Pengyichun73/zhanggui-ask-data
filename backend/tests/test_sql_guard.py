import pytest

from zhanggui.analytics.sql_guard import (
    ensure_explainable_sql,
    ensure_grouping_intent,
    ensure_readonly_sql,
    ensure_query_structure,
)
from zhanggui.core.errors import PlatformError


@pytest.mark.parametrize(
    "sql",
    [
        "SELECT * FROM fact_order",
        "select order_id from fact_order where order_id = 'ORD20250101001'",
        "SELECT * FROM order_info WHERE status = 'created'",
        "SELECT * FROM `order_info` WHERE `status` = 'deleted'",
        "WITH t AS (SELECT 1) SELECT * FROM t",
        "SHOW TABLES",
        "EXPLAIN SELECT * FROM fact_order",
        "EXPLAIN FORMAT=JSON SELECT * FROM fact_order",
        "SELECT * FROM fact_order -- drop",
        "SELECT * FROM fact_order /* update */",
    ],
)
def test_allows_readonly(sql: str) -> None:
    ensure_readonly_sql(sql)


@pytest.mark.parametrize(
    "sql",
    [
        "SELECT 1; DROP TABLE fact_order",
        "UPDATE fact_order SET order_amount = 0",
        "DELETE FROM fact_order",
        "INSERT INTO fact_order VALUES (1)",
        "EXPLAIN UPDATE fact_order SET order_amount = 0",
        "EXPLAIN DELETE FROM fact_order",
        "EXPLAIN DROP TABLE fact_order",
        "EXPLAIN",
        "EXPLAIN EXPLAIN SELECT 1",
        "",
        "   ",
    ],
)
def test_rejects_write_and_multi_statement(sql: str) -> None:
    with pytest.raises(PlatformError):
        ensure_readonly_sql(sql)


def test_explainable_rejects_nested_explain() -> None:
    with pytest.raises(PlatformError):
        ensure_explainable_sql("EXPLAIN SELECT 1")


def test_explainable_returns_inner_statement() -> None:
    assert ensure_explainable_sql("SELECT 1;") == "SELECT 1"


def test_grouping_intent_rejects_global_aggregate() -> None:
    with pytest.raises(PlatformError):
        ensure_grouping_intent(
            "统计去年各地区的销售总额",
            "SELECT COALESCE(SUM(order_amount), 0) AS gmv FROM fact_order",
        )


@pytest.mark.parametrize(
    "query, sql",
    [
        (
            "统计去年各地区的销售总额",
            "SELECT region_name, SUM(order_amount) FROM fact_order GROUP BY region_name",
        ),
        ("统计销售总额", "SELECT SUM(order_amount) FROM fact_order"),
        (
            "按品牌统计销量",
            "SELECT brand, SUM(order_quantity) FROM fact_order GROUP BY brand",
        ),
        (
            "按大区统计2025年订单金额合计",
            "SELECT region_name, SUM(order_amount) FROM fact_order GROUP BY region_name",
        ),
    ],
)
def test_grouping_intent_allows_valid_or_non_grouping_query(query: str, sql: str) -> None:
    ensure_grouping_intent(query, sql)


TABLE_INFOS = [
    {"name": "fact_order", "columns": [{"name": "order_amount"}, {"name": "order_id"}, {"name": "customer_id"}, {"name": "date_id"}, {"name": "region_id"}]},
    {"name": "dim_region", "columns": [{"name": "region_id"}, {"name": "region_name"}]},
    {"name": "dim_date", "columns": [{"name": "date_id"}, {"name": "year"}, {"name": "quarter"}]},
]


def test_query_structure_rejects_dimension_for_filtered_aggregate() -> None:
    with pytest.raises(PlatformError, match="禁止输出维度"):
        ensure_query_structure(
            "查询2025年华东地区的订单金额合计和订单数",
            "SELECT dim_region.region_name, SUM(fact_order.order_amount) FROM fact_order "
            "JOIN dim_region ON fact_order.region_id = dim_region.region_id "
            "JOIN dim_date ON fact_order.date_id = dim_date.date_id "
            "WHERE dim_date.year = 2025 AND dim_region.region_name = '华东' "
            "GROUP BY dim_region.region_name",
            TABLE_INFOS,
        )


def test_query_structure_rejects_unjoined_and_wrong_owner_columns() -> None:
    with pytest.raises(PlatformError, match="不属于已关联"):
        ensure_query_structure(
            "查询2025年华东地区的订单金额合计",
            "SELECT SUM(fact_order.order_amount) FROM fact_order "
            "JOIN dim_region ON fact_order.region_id = dim_region.region_id "
            "WHERE dim_date.year = 2025",
            TABLE_INFOS,
        )
    with pytest.raises(PlatformError, match="不属于已关联"):
        ensure_query_structure(
            "按地区和季度统计订单金额",
            "SELECT d.region_name, d.quarter, SUM(f.order_amount) FROM fact_order f "
            "LEFT JOIN dim_region d ON f.region_id = d.region_id "
            "GROUP BY d.region_name, d.quarter",
            TABLE_INFOS,
        )


def test_query_structure_allows_direct_aggregate_and_grouped_dimensions() -> None:
    ensure_query_structure(
        "按大区统计2025年订单金额合计",
        "SELECT dim_region.region_name, SUM(fact_order.order_amount) FROM fact_order "
        "LEFT JOIN dim_region ON fact_order.region_id = dim_region.region_id "
        "LEFT JOIN dim_date ON fact_order.date_id = dim_date.date_id "
        "WHERE dim_date.year = 2025 GROUP BY dim_region.region_name",
        TABLE_INFOS,
    )
    ensure_query_structure(
        "查询2025年华东地区的订单金额合计和订单数",
        "SELECT SUM(fact_order.order_amount), COUNT(*) FROM fact_order "
        "JOIN dim_region ON fact_order.region_id = dim_region.region_id "
        "JOIN dim_date ON fact_order.date_id = dim_date.date_id "
        "WHERE dim_date.year = 2025 AND dim_region.region_name = '华东'",
        TABLE_INFOS,
    )
    ensure_query_structure(
        "统计2025年订单金额合计最高的前3个地区",
        "SELECT dim_region.region_name, SUM(fact_order.order_amount) AS GMV FROM fact_order "
        "LEFT JOIN dim_region ON fact_order.region_id = dim_region.region_id "
        "LEFT JOIN dim_date ON fact_order.date_id = dim_date.date_id "
        "WHERE dim_date.year = 2025 GROUP BY dim_region.region_name ORDER BY GMV DESC LIMIT 3",
        TABLE_INFOS,
    )


@pytest.mark.parametrize(
    "sql",
    [
        "SELECT SUM(fact_order.order_amount) FROM fact_order",
        "SELECT SUM(fact_order.order_amount) FROM fact_order "
        "JOIN dim_date ON fact_order.date_id = dim_date.date_id "
        "WHERE dim_date.year = 2024",
        "SELECT SUM(fact_order.order_amount) FROM fact_order "
        "JOIN dim_date ON fact_order.date_id = dim_date.date_id "
        "WHERE dim_date.date_id BETWEEN 20250101 AND 20251231",
    ],
)
def test_query_structure_rejects_missing_or_mismatched_explicit_year(sql: str) -> None:
    with pytest.raises(PlatformError, match="年份"):
        ensure_query_structure("查询2025年订单金额合计", sql, TABLE_INFOS)


def test_query_structure_allows_matching_explicit_year_filter() -> None:
    ensure_query_structure(
        "查询2025年订单金额合计",
        "SELECT SUM(fact_order.order_amount) FROM fact_order "
        "JOIN dim_date ON fact_order.date_id = dim_date.date_id "
        "WHERE dim_date.year = 2025",
        TABLE_INFOS,
    )


def test_query_structure_rejects_unknown_table() -> None:
    with pytest.raises(PlatformError, match="候选 Schema 之外"):
        ensure_query_structure(
            "查询订单金额",
            "SELECT SUM(fact_order.order_amount) FROM fact_order JOIN unknown_table ON 1 = 1",
            TABLE_INFOS,
        )
    ensure_query_structure(
        "按地区和季度统计订单金额",
        "SELECT r.region_name, d.quarter, SUM(f.order_amount) FROM fact_order f "
        "LEFT JOIN dim_region r ON f.region_id = r.region_id "
        "LEFT JOIN dim_date d ON f.date_id = d.date_id "
        "GROUP BY r.region_name, d.quarter",
        TABLE_INFOS,
    )
