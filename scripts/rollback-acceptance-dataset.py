"""Rollback only acceptance-seed-20261222-v1 rows recorded by the seed marker."""
from __future__ import annotations

import argparse
import asyncio
from pathlib import Path

from sqlalchemy import bindparam, text
from sqlalchemy.engine import URL, make_url
from sqlalchemy.ext.asyncio import create_async_engine

from zhanggui.core.config import load_settings


BATCH_ID = "acceptance-seed-20261222-v1"


def writer_engine(settings, database: str, server_env: Path):
    values = {}
    for line in server_env.read_text(encoding="utf-8").splitlines():
        if "=" in line and not line.lstrip().startswith("#"):
            key, value = line.split("=", 1)
            values[key] = value.strip().strip("'")
    password = values.get("MYSQL_ROOT_PASSWORD")
    if not password:
        raise ValueError("MYSQL_ROOT_PASSWORD is missing")
    base = make_url(settings.customer_dsn)
    return create_async_engine(URL.create("mysql+asyncmy", username="root", password=password, host=base.host, port=base.port, database=database, query={"allow_public_key_retrieval": "true"}))


async def keys(connection, table: str) -> list[str]:
    return [row[0] for row in (await connection.execute(text("SELECT row_key FROM acceptance_seed_rows WHERE batch_id=:batch_id AND table_name=:table_name"), {"batch_id": BATCH_ID, "table_name": table})).all()]


async def delete_simple(connection, table: str, column: str, values: list[str]) -> int:
    if not values:
        return 0
    statement = text(f"DELETE FROM {table} WHERE {column} IN :values").bindparams(bindparam("values", expanding=True))
    result = await connection.execute(statement, {"values": values})
    return result.rowcount or 0


async def rollback_platform(engine) -> int:
    total = 0
    async with engine.begin() as c:
        if not await c.scalar(text("SELECT COUNT(*) FROM acceptance_seed_batches WHERE batch_id=:batch_id"), {"batch_id": BATCH_ID}): return 0
        account_ids = await keys(c, "app_accounts")
        await delete_simple(c, "app_login_sessions", "account_id", account_ids)
        grants = await keys(c, "service_customer_grants")
        await delete_simple(c, "service_customer_grants", "CONCAT(owner_id,'|',source_system,'|',customer_id)", grants)
        owners = await keys(c, "admin_role_bindings")
        await delete_simple(c, "admin_role_bindings", "CONCAT(owner_id,'|',role)", owners)
        link_keys = await keys(c, "catalog_legacy_sku_links")
        await delete_simple(c, "catalog_legacy_sku_links", "CONCAT(source_system,'|',source_sku_id)", link_keys)
        total += await delete_simple(c, "app_accounts", "id", await keys(c, "app_accounts"))
        await c.execute(text("DELETE FROM acceptance_seed_rows WHERE batch_id=:batch_id"), {"batch_id": BATCH_ID})
        await c.execute(text("DELETE FROM acceptance_seed_batches WHERE batch_id=:batch_id"), {"batch_id": BATCH_ID})
    return total


async def rollback_customer(engine) -> int:
    total = 0
    async with engine.begin() as c:
        if not await c.scalar(text("SELECT COUNT(*) FROM acceptance_seed_batches WHERE batch_id=:batch_id"), {"batch_id": BATCH_ID}): return 0
        total += await delete_simple(c, "postsale_logistics", "CONCAT(postsale_id,'|',logistics_id)", await keys(c, "postsale_logistics"))
        total += await delete_simple(c, "postsale", "postsale_id", await keys(c, "postsale"))
        total += await delete_simple(c, "logistics_complaints_record", "CONCAT(logistics_id,'|',logistics_complaint)", await keys(c, "logistics_complaints_record"))
        total += await delete_simple(c, "order_logistics", "CONCAT(order_id,'|',logistics_id)", await keys(c, "order_logistics"))
        total += await delete_simple(c, "logistics", "logistics_id", await keys(c, "logistics"))
        total += await delete_simple(c, "order_detail", "order_detail_id", await keys(c, "order_detail"))
        total += await delete_simple(c, "order_info", "order_id", await keys(c, "order_info"))
        total += await delete_simple(c, "receive_info", "receive_id", await keys(c, "receive_info"))
        total += await delete_simple(c, "sku_info", "sku_id", await keys(c, "sku_info"))
        total += await delete_simple(c, "user_info", "user_id", await keys(c, "user_info"))
        total += await delete_simple(c, "product_category", "product_category", await keys(c, "product_category"))
        complaints = await keys(c, "logistics_complaint")
        for value in complaints:
            status, complaint = value.split("|", 1)
            result = await c.execute(text("DELETE FROM logistics_complaint WHERE logistics_status=:status AND logistics_complaint=:complaint"), {"status": status, "complaint": complaint})
            total += result.rowcount or 0
        await c.execute(text("DELETE FROM acceptance_seed_rows WHERE batch_id=:batch_id"), {"batch_id": BATCH_ID})
        await c.execute(text("DELETE FROM acceptance_seed_batches WHERE batch_id=:batch_id"), {"batch_id": BATCH_ID})
    return total


async def rollback_dw(engine) -> int:
    total = 0
    async with engine.begin() as c:
        if not await c.scalar(text("SELECT COUNT(*) FROM acceptance_seed_batches WHERE batch_id=:batch_id"), {"batch_id": BATCH_ID}): return 0
        for table, column in (("fact_order", "order_id"), ("dim_region", "region_id"), ("dim_product", "product_id"), ("dim_customer", "customer_id")):
            values = await keys(c, table)
            total += await delete_simple(c, table, column, values)
        date_ids = [int(value) for value in await keys(c, "dim_date")]
        for date_id in date_ids:
            result = await c.execute(text("DELETE FROM dim_date WHERE date_id=:date_id AND NOT EXISTS (SELECT 1 FROM fact_order WHERE fact_order.date_id=dim_date.date_id)"), {"date_id": date_id})
            total += result.rowcount or 0
        await c.execute(text("DELETE FROM acceptance_seed_rows WHERE batch_id=:batch_id"), {"batch_id": BATCH_ID})
        await c.execute(text("DELETE FROM acceptance_seed_batches WHERE batch_id=:batch_id"), {"batch_id": BATCH_ID})
    return total


async def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--server-env", type=Path, required=True)
    args = parser.parse_args()
    settings = load_settings()
    platform = writer_engine(settings, "zg_platform", args.server_env)
    customer = writer_engine(settings, "ecs", args.server_env)
    dw = writer_engine(settings, "zg_dw", args.server_env)
    try:
        print(__import__("json").dumps({"batch_id": BATCH_ID, "platform_accounts_removed": await rollback_platform(platform), "customer_rows_removed": await rollback_customer(customer), "dw_rows_removed": await rollback_dw(dw)}, ensure_ascii=False))
    finally:
        for engine in (platform, customer, dw): await engine.dispose()


if __name__ == "__main__":
    asyncio.run(main())
