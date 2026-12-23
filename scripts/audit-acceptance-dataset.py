"""Read-only integrity audit for acceptance-seed-20261222-v1."""
from __future__ import annotations

import argparse
import asyncio
import json
from pathlib import Path

from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncEngine

from zhanggui.core.config import load_settings

from seed_acceptance_dataset import writer_engine


BATCH_ID = "acceptance-seed-20261222-v1"


async def scalar(connection, query: str) -> int | float | str | None:
    return await connection.scalar(text(query))


async def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--server-env", type=Path, required=True)
    args = parser.parse_args()
    settings = load_settings()
    platform = writer_engine(settings, "zg_platform", args.server_env)
    customer = writer_engine(settings, "ecs", args.server_env)
    dw = writer_engine(settings, "zg_dw", args.server_env)
    try:
        async with platform.connect() as c:
            platform_result = {
                "accounts": await scalar(c, "SELECT COUNT(*) FROM app_accounts WHERE username LIKE 'acc_%'"),
                "role_bindings": await scalar(c, "SELECT COUNT(*) FROM admin_role_bindings WHERE owner_id LIKE 'acceptance:20261222:%'"),
                "customer_grants": await scalar(c, "SELECT COUNT(*) FROM service_customer_grants WHERE owner_id LIKE 'acceptance:20261222:%'"),
                "legacy_sku_links": await scalar(c, "SELECT COUNT(*) FROM catalog_legacy_sku_links WHERE source_sku_id LIKE 'ACC20261222-SKU-%'"),
                "catalog_skus": await scalar(c, "SELECT COUNT(*) FROM catalog_skus"),
                "demo_accounts": await scalar(c, "SELECT COUNT(*) FROM app_accounts WHERE username LIKE 'demo_%'"),
            }
        async with customer.connect() as c:
            counts = {}
            for table, condition in (
                ("user_info", "user_id LIKE 'ACC-CUST-%'"),
                ("receive_info", "receive_id LIKE 'RCV-ACC-20261222-%'"),
                ("sku_info", "sku_id LIKE 'ACC20261222-SKU-%'"),
                ("order_info", "order_id LIKE 'ORD-ACC-20261222-%'"),
                ("order_detail", "order_detail_id LIKE 'OD-ACC-20261222-%'"),
                ("order_logistics", "order_id LIKE 'ORD-ACC-20261222-%'"),
                ("logistics", "logistics_id LIKE 'EXP-ACC-20261222-%'"),
                ("postsale", "postsale_id LIKE 'PS-ACC-20261222-%'"),
                ("postsale_logistics", "postsale_id LIKE 'PS-ACC-20261222-%'"),
                ("logistics_complaints_record", "user_id LIKE 'ACC-CUST-%'"),
                ("logistics_complaint", "logistics_status='验收演示'"),
            ):
                counts[table] = await c.scalar(text(f"SELECT COUNT(*) FROM {table} WHERE {condition}"))
            orders = await c.execute(text("""
                SELECT COUNT(*), MIN(create_time), MAX(create_time),
                       SUM(order_status='已签收'), SUM(order_status='已发货'),
                       SUM(order_status='待发货'), SUM(order_status='已取消')
                FROM order_info WHERE order_id LIKE 'ORD-ACC-20261222-%'
            """))
            order_summary = list(orders.one())
            status_rows = (await c.execute(text("SELECT order_status,COUNT(*) FROM order_info WHERE order_id LIKE 'ORD-ACC-20261222-%' GROUP BY order_status ORDER BY order_status"))).all()
            customer_rows = (await c.execute(text("""
                SELECT o.user_id, COUNT(DISTINCT o.order_id), COUNT(DISTINCT p.postsale_id), COUNT(DISTINCT l.logistics_id)
                FROM order_info o LEFT JOIN order_detail d ON d.order_id=o.order_id
                LEFT JOIN postsale p ON p.order_detail_id=d.order_detail_id AND p.postsale_id LIKE 'PS-ACC-20261222-%'
                LEFT JOIN order_logistics ol ON ol.order_id=o.order_id
                LEFT JOIN logistics l ON l.logistics_id=ol.logistics_id AND l.logistics_id LIKE 'EXP-ACC-20261222-%'
                WHERE o.order_id LIKE 'ORD-ACC-20261222-%' GROUP BY o.user_id ORDER BY o.user_id
            """))).all()
            complaint_customer_rows = (await c.execute(text("SELECT user_id,COUNT(*) FROM logistics_complaints_record WHERE user_id LIKE 'ACC-CUST-%' GROUP BY user_id ORDER BY user_id"))).all()
            order_totals = dict((row[0], float(row[1])) for row in (await c.execute(text("""
                SELECT order_id, SUM(final_amount) FROM order_detail
                WHERE order_detail_id LIKE 'OD-ACC-20261222-%' GROUP BY order_id
            """))).all())
            detail_total_mismatch = await scalar(c, """
                SELECT COUNT(*) FROM order_detail
                WHERE order_detail_id LIKE 'OD-ACC-20261222-%'
                  AND ABS(total_amount-discount_amount-final_amount) > 0.01
            """)
            category_spread = await scalar(c, """
                SELECT COUNT(*) FROM (
                    SELECT d.order_id FROM order_detail d JOIN sku_info s ON s.sku_id=d.sku_id
                    WHERE d.order_detail_id LIKE 'OD-ACC-20261222-%'
                    GROUP BY d.order_id HAVING COUNT(DISTINCT s.sku_category) <> 1
                ) mixed_categories
            """)
            aftersale_window = await c.execute(text("""
                SELECT SUM(o.delivered_time >= '2026-12-07'), SUM(o.delivered_time < '2026-12-07')
                FROM postsale p JOIN order_detail d ON d.order_detail_id=p.order_detail_id
                JOIN order_info o ON o.order_id=d.order_id
                WHERE p.postsale_id LIKE 'PS-ACC-20261222-%'
            """))
            orphan_counts = {
                "orphan_details": await scalar(c, "SELECT COUNT(*) FROM order_detail d LEFT JOIN order_info o ON o.order_id=d.order_id WHERE d.order_detail_id LIKE 'OD-ACC-20261222-%' AND o.order_id IS NULL"),
                "orphan_orders_users": await scalar(c, "SELECT COUNT(*) FROM order_info o LEFT JOIN user_info u ON u.user_id=o.user_id WHERE o.order_id LIKE 'ORD-ACC-20261222-%' AND u.user_id IS NULL"),
            }
        async with dw.connect() as c:
            dw_result = {
                "facts": await scalar(c, "SELECT COUNT(*) FROM fact_order WHERE order_id LIKE 'ORD-ACC-20261222-%'"),
                "products": await scalar(c, "SELECT COUNT(*) FROM dim_product WHERE product_id LIKE 'ACC20261222-P%'"),
                "customers": await scalar(c, "SELECT COUNT(*) FROM dim_customer WHERE customer_id LIKE 'ACC20261222-C%'"),
                "regions": await scalar(c, "SELECT COUNT(*) FROM dim_region WHERE region_id LIKE 'ACC20261222-R%'"),
                "dates": await scalar(c, "SELECT COUNT(*) FROM dim_date WHERE date_id BETWEEN 20260601 AND 20261222"),
            }
            fact_amounts = {row[0]: float(row[1]) for row in (await c.execute(text("SELECT order_id,order_amount FROM fact_order WHERE order_id LIKE 'ORD-ACC-20261222-%'"))).all()}
            dw_result["fact_amount_mismatch"] = sum(
                order_id not in fact_amounts or abs(amount - fact_amounts[order_id]) > 0.01
                for order_id, amount in order_totals.items()
            ) + sum(order_id not in order_totals for order_id in fact_amounts)
        output = {
            "batch_id": BATCH_ID,
            "platform": platform_result,
            "customer": {"counts": counts, "order_summary": order_summary,
                         "status_counts": dict(status_rows),
                         "customer_coverage": [list(row) for row in customer_rows],
                         "complaints_by_customer": [list(row) for row in complaint_customer_rows],
                         "order_total_rows": len(order_totals),
                         "detail_amount_mismatches": detail_total_mismatch,
                         "multi_category_orders": category_spread,
                         "postsale_within_15_days_and_overdue": list(aftersale_window.one()),
                         **orphan_counts},
            "dw": dw_result,
        }
        print(json.dumps(output, ensure_ascii=False, default=str))
    finally:
        for engine in (platform, customer, dw):
            await engine.dispose()


if __name__ == "__main__":
    asyncio.run(main())
