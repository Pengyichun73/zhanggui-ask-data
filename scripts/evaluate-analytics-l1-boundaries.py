"""通过服务器 MySQL 只读 CTE 验收 L1 边界，不创建表或写入业务数据。"""

import argparse
import asyncio
import json
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import AsyncMock

from sqlalchemy import event, text

from zhanggui.analytics.capability import to_blocks
from zhanggui.analytics.deterministic import compile_query, parse_query
from zhanggui.analytics.repository import DataWarehouseRepository, MetaRepository
from zhanggui.analytics.sql_guard import ensure_readonly_sql
from zhanggui.core.config import load_settings
from zhanggui.core.database import create_analytics_engines, create_session_factory


METRICS = "订单数、订单金额合计、平均订单金额、购买数量合计、下单客户数"
REGIONS = "SELECT 1 AS region_id, '华东' AS region_name UNION ALL SELECT 2, NULL"
DATES = "SELECT 1 AS date_id, 2025 AS year UNION ALL SELECT 2, 2026"
EMPTY = (
    "SELECT CAST(NULL AS CHAR) AS order_id, CAST(NULL AS DECIMAL(12,2)) AS order_amount, "
    "CAST(NULL AS SIGNED) AS order_quantity, CAST(NULL AS CHAR) AS customer_id, "
    "CAST(NULL AS SIGNED) AS region_id, CAST(NULL AS SIGNED) AS date_id WHERE 1=0"
)
ALL_NULL = (
    "SELECT 'o1' AS order_id, CAST(NULL AS DECIMAL(12,2)) AS order_amount, "
    "CAST(NULL AS SIGNED) AS order_quantity, CAST(NULL AS CHAR) AS customer_id, "
    "999 AS region_id, 1 AS date_id UNION ALL SELECT 'o2', NULL, NULL, NULL, NULL, NULL"
)
MIXED = (
    "SELECT 'o1' AS order_id, CAST(10 AS DECIMAL(12,2)) AS order_amount, 2 AS order_quantity, "
    "'c1' AS customer_id, 1 AS region_id, 1 AS date_id "
    "UNION ALL SELECT 'o2', 20, 3, 'c1', 999, 2 "
    "UNION ALL SELECT 'o3', NULL, NULL, 'c2', NULL, 999 "
    "UNION ALL SELECT 'o4', 40, 5, NULL, 2, NULL"
)


def read_only(connection, cursor, statement, parameters, context, executemany):
    ensure_readonly_sql(statement)


async def evaluate(output):
    settings = load_settings()
    engines = create_analytics_engines(settings)
    if set(engines) != {"meta", "dw"}:
        raise RuntimeError("Meta 与 DW 配置不完整")
    for engine in engines.values():
        event.listen(engine.sync_engine, "before_cursor_execute", read_only)
    sessions = {name: create_session_factory(engine) for name, engine in engines.items()}
    report = {"version": "analytics-l1-boundaries.v1", "mode": "mysql_readonly_cte_no_writes_no_model",
              "cases": [], "all_passed": False, "production_enablement": False}
    cases = [
        ("empty", METRICS, EMPTY, None, [(0, None, None, None, 0)]),
        ("empty_grouped", "按地区统计" + METRICS, EMPTY, None, []),
        ("all_null", METRICS, ALL_NULL, None, [(2, None, None, None, 0)]),
        ("missing_regions", "按地区统计" + METRICS, ALL_NULL, None, [(None, 2, None, None, None, 0)]),
        ("mixed_total", METRICS, MIXED, None, [(4, 70, 70 / 3, 10, 2)]),
        ("mixed_regions", "按地区统计订单数和下单客户数", MIXED, None,
         [(None, 3, 2), ("华东", 1, 1)]),
        ("explicit_year_missing_date", "2025年订单数", MIXED, None, [(1,)]),
        ("empty_year", "2024年" + METRICS, MIXED, None, [(0, None, None, None, 0)]),
        ("new_year_current", "今年订单数", MIXED, "2026-01-01", [(1,)]),
        ("new_year_previous", "去年订单数", MIXED, "2026-01-01", [(1,)]),
        ("year_end_current", "今年订单数", MIXED, "2026-12-31", [(1,)]),
        ("year_end_previous", "去年订单数", MIXED, "2026-12-31", [(1,)]),
    ]
    try:
        async with sessions["meta"]() as meta_session, sessions["dw"]() as dw_session:
            repository = MetaRepository(meta_session)
            warehouse = DataWarehouseRepository(dw_session, timeout_seconds=15)
            for identifier, query, facts, today, expected in cases:
                compiler_warehouse = SimpleNamespace(context_info=AsyncMock(return_value=({"today": today}, {})))
                state = await compile_query(parse_query(query), repository, compiler_warehouse)
                sql = f"WITH fact_order AS ({facts}), dim_region AS ({REGIONS}), dim_date AS ({DATES}) " + state["sql"]
                await warehouse.explain(sql)
                rows, truncated = await warehouse.execute_readonly(sql)
                actual = [tuple(row.values()) for row in rows]
                if len(actual) != len(expected) or truncated:
                    raise AssertionError(identifier + ": row count mismatch")
                for actual_row, expected_row in zip(actual, expected):
                    for value, target in zip(actual_row, expected_row, strict=True):
                        if isinstance(target, float):
                            if value is None or abs(float(value) - target) > 0.0001:
                                raise AssertionError(identifier + ": aggregate mismatch")
                        elif value != target:
                            raise AssertionError(identifier + ": NULL/count/dimension mismatch")
                blocks = to_blocks({**state, "rows": rows})
                tables = [block for block in blocks if block["type"] == "table"]
                if rows:
                    display = [{key: "" if value is None else str(value) for key, value in row.items()} for row in rows]
                    if len(tables) != 1 or tables[0]["rows"] != display:
                        raise AssertionError(identifier + ": display mismatch")
                elif tables:
                    raise AssertionError(identifier + ": fabricated empty table")
                report["cases"].append({"id": identifier, "passed": True, "rows": len(rows),
                                        "display_match": True, "synthetic_database_date": today})
            server = dict((await dw_session.execute(text("SELECT VERSION() AS version, CURDATE() AS today"))).mappings().one())
            report["server"] = {key: str(value) for key, value in server.items()}
            state = await compile_query(parse_query("今年订单数"), repository, warehouse)
            report["actual_database_year"] = state["date_info"]["today"]
        report["all_passed"] = True
        return report
    finally:
        await asyncio.gather(*(engine.dispose() for engine in engines.values()))
        output.parent.mkdir(parents=True, exist_ok=True)
        output.write_text(json.dumps(report, ensure_ascii=False, indent=2), encoding="utf-8")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--execute", action="store_true")
    parser.add_argument("--output", type=Path, required=True)
    arguments = parser.parse_args()
    if not arguments.execute:
        parser.error("需要显式传入 --execute")
    result = asyncio.run(evaluate(arguments.output))
    print(json.dumps({"all_passed": result["all_passed"], "cases": len(result["cases"]),
                      "server": result["server"]}, ensure_ascii=False))
