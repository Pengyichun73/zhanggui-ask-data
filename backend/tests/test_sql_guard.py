import pytest

from zhanggui.analytics.sql_guard import (
    ensure_explainable_sql,
    ensure_grouping_intent,
    ensure_readonly_sql,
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
    ],
)
def test_grouping_intent_allows_valid_or_non_grouping_query(query: str, sql: str) -> None:
    ensure_grouping_intent(query, sql)
