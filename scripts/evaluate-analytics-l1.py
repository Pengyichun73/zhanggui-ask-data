"""对 L1 确定性问数执行只读、无模型的固定题集对账。"""

import argparse
import asyncio
from decimal import Decimal, InvalidOperation
import json
from pathlib import Path
import time
from typing import Any

from sqlalchemy import event, text

from zhanggui.analytics.capability import AnalyticsExecutor
from zhanggui.analytics.deterministic import parse_query
from zhanggui.analytics.repository import DataWarehouseRepository
from zhanggui.core.config import load_settings
from zhanggui.core.database import create_analytics_engines, create_session_factory


METRIC_SQL = {
    "GMV": "SUM(fact_order.order_amount)",
    "ORDER_COUNT": "COUNT(*)",
    "AOV": "AVG(fact_order.order_amount)",
    "ORDER_QUANTITY": "SUM(fact_order.order_quantity)",
    "ORDER_CUSTOMERS": "COUNT(DISTINCT fact_order.customer_id)",
}

SUPPORTED_CASES = (
    ("gmv_total", "请查询订单金额合计"),
    ("aov_total", "查询平均订单金额"),
    ("region_gmv_and_aov", "按地区统计全部历史订单金额合计和平均订单金额，保留没有匹配地区的订单，不假设币种。"),
    ("year_2025_gmv", "查询2025年订单金额合计"),
    ("previous_year_gmv", "去年订单金额合计"),
    ("order_count_total", "订单数"),
    ("order_quantity_total", "购买数量合计"),
    ("order_customers_total", "下单客户数"),
)

REQUIRED_METRICS = {
    "GMV", "AOV", "ORDER_COUNT", "ORDER_QUANTITY", "ORDER_CUSTOMERS",
}

UNSUPPORTED_CASES = (
    ("payment_status", "统计2025年已支付订单金额合计", "unsupported_filter"),
    ("specific_region_value", "按地区统计订单数并只看华东", "unsupported_filter_value"),
    ("conflicting_periods", "全部历史2025年订单数", "conflicting_time_scope"),
    ("unsupported_negation", "不要统计订单数", "unsupported_negation"),
    ("unknown_metric", "查询退款率", "unknown_metric"),
    ("duplicate_metric", "订单数和订单数", "duplicate_metric"),
)


def readonly_only(connection, cursor, statement, parameters, context, executemany):
    keyword = statement.lstrip().split(None, 1)[0].upper() if statement.strip() else ""
    if keyword not in {"SELECT", "EXPLAIN"}:
        raise RuntimeError("L1 评估仅允许 SELECT 与 EXPLAIN")


def normalize_row(row: dict[str, Any]) -> tuple[tuple[str, Any], ...]:
    normalized = []
    for key, value in row.items():
        if value is None:
            comparable: Any = None
        else:
            try:
                number = Decimal(str(value))
                comparable = number.normalize() if number.is_finite() else str(value)
            except (InvalidOperation, ValueError):
                comparable = str(value)
        normalized.append((str(key), comparable))
    return tuple(normalized)


def golden_sql(metrics: tuple[str, ...], group_region: bool, year: int | None) -> str:
    selections = [f"{METRIC_SQL[metric]} AS `{metric}`" for metric in metrics]
    joins = []
    if group_region:
        selections.insert(0, "dim_region.region_name AS `地区`")
        joins.append("LEFT JOIN dim_region ON fact_order.region_id = dim_region.region_id")
    if year is not None:
        joins.append("LEFT JOIN dim_date ON fact_order.date_id = dim_date.date_id")
    sql = "SELECT " + ", ".join(selections) + "\nFROM fact_order"
    if joins:
        sql += "\n" + "\n".join(joins)
    if year is not None:
        sql += f"\nWHERE dim_date.year = {year}"
    if group_region:
        sql += "\nGROUP BY dim_region.region_name\nORDER BY dim_region.region_name"
    return sql


async def run_evaluation(output_path: Path) -> dict[str, Any]:
    settings = load_settings().model_copy(update={"analytics_deterministic_enabled": True})
    engines = create_analytics_engines(settings)
    if set(engines) != {"meta", "dw"}:
        raise RuntimeError("Meta 与 DW 的连接配置均为 L1 验收必需项")

    for engine in engines.values():
        event.listen(engine.sync_engine, "before_cursor_execute", readonly_only)

    sessions = {name: create_session_factory(engine) for name, engine in engines.items()}
    executor = AnalyticsExecutor(settings, sessions)
    report: dict[str, Any] = {
        "version": "analytics-l1-evaluation.v1",
        "mode": "read_only_actual_meta_dw_no_model",
        "supported": [],
        "metadata_blocked": [],
        "unsupported": [],
        "all_passed": False,
    }

    try:
        metadata = await executor._catalog.get()
        registered_metric_names = {metric.name for metric in metadata.metrics}
        report["registered_metrics"] = sorted(registered_metric_names)

        for case_id, query in SUPPORTED_CASES:
            started = time.perf_counter()
            parsed = await executor._deterministic(query)
            if parsed is None:
                raise AssertionError(f"支持案例未命中确定性分支：{case_id}")

            plan = parse_query(query)
            year = None
            if plan.period in {"今年", "去年"}:
                async with sessions["dw"]() as session:
                    date_row = (await session.execute(text("SELECT YEAR(CURDATE()) AS current_year"))).mappings().one()
                year = int(date_row["current_year"]) - (1 if plan.period == "去年" else 0)
            elif plan.period and plan.period.endswith("年"):
                year = int(plan.period[:-1])

            actual_table = next((block for block in parsed["blocks"] if block.get("type") == "table"), None)
            if actual_table is None:
                raise AssertionError(f"确定性分支未返回表格：{case_id}")

            actual_sql = next((block["sql"] for block in parsed["blocks"] if block.get("type") == "sql"), None)
            if not actual_sql:
                raise AssertionError(f"确定性分支未返回 SQL：{case_id}")

            async with sessions["dw"]() as session:
                warehouse = DataWarehouseRepository(
                    session,
                    max_rows=settings.analytics_max_result_rows,
                    timeout_seconds=settings.analytics_query_timeout_seconds,
                )
                actual_rows, actual_truncated = await warehouse.execute_readonly(actual_sql)
                reference_sql = golden_sql(plan.metrics, plan.group_region, year)
                await warehouse.explain(reference_sql)
                expected_rows, expected_truncated = await warehouse.execute_readonly(reference_sql)
            if actual_truncated != expected_truncated or expected_truncated != actual_table["truncated"]:
                raise AssertionError(f"截断状态与参考结果不一致：{case_id}")

            actual_rows_normalized = [normalize_row(row) for row in actual_rows]
            expected_rows_normalized = [normalize_row(row) for row in expected_rows]
            matched = sorted(actual_rows_normalized, key=repr) == sorted(expected_rows_normalized, key=repr)
            if not matched:
                raise AssertionError(f"确定性结果与批准公式参考查询不一致：{case_id}")
            expected_display = [
                {key: "" if value is None else str(value) for key, value in row.items()}
                for row in expected_rows
            ]
            if actual_table["rows"] != expected_display:
                raise AssertionError(f"返回表格与批准公式参考结果不一致：{case_id}")

            report["supported"].append({
                "case_id": case_id,
                "result_match": True,
                "response_table_match": True,
                "metrics": list(plan.metrics),
                "resolved_year": year,
                "actual_sql": actual_sql,
                "reference_sql": reference_sql,
                "actual_rows": actual_table["rows"],
                "reference_rows": expected_display,
                "row_count": len(actual_rows_normalized),
                "elapsed_ms": round((time.perf_counter() - started) * 1000, 2),
            })

        report["missing_metrics"] = sorted(REQUIRED_METRICS - registered_metric_names)
        if report["missing_metrics"]:
            raise AssertionError(f"批准指标未全部登记：{report['missing_metrics']}")

        for case_id, query, fallback_reason_code in UNSUPPORTED_CASES:
            if parse_query(query) is not None:
                raise AssertionError(f"不支持案例错误命中确定性分支：{case_id}")
            report["unsupported"].append({
                "case_id": case_id,
                "falls_back": True,
                "fallback_reason_code": fallback_reason_code,
            })

        report["covered_metrics"] = sorted({metric for case in report["supported"] for metric in case["metrics"]})
        report["all_passed"] = (
            len(report["supported"]) == len(SUPPORTED_CASES)
            and len(report["unsupported"]) == len(UNSUPPORTED_CASES)
            and not report["missing_metrics"]
            and REQUIRED_METRICS <= set(report["covered_metrics"])
        )
        report["case_set_passed"] = report["all_passed"]
        report["gate_scope"] = "fixed_eight_supported_and_six_unsupported_cases_only"
        report["production_enablement"] = False
        report["ready_to_enable"] = False
        report["status"] = "runtime_checks_passed" if report["all_passed"] else "runtime_checks_incomplete"
        output_path.parent.mkdir(parents=True, exist_ok=True)
        output_path.write_text(json.dumps(report, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
        return report
    finally:
        await asyncio.gather(*(engine.dispose() for engine in engines.values()))


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--execute", action="store_true", help="确认执行真实 Meta/DW 只读对账")
    parser.add_argument(
        "--output",
        type=Path,
        default=Path(".deploy/analytics-l1-20261215/report.json"),
        help="验收报告输出位置（默认位于忽略目录）",
    )
    args = parser.parse_args()
    if not args.execute:
        parser.error("需要显式传入 --execute")
    print(json.dumps(asyncio.run(run_evaluation(args.output)), ensure_ascii=False))
