from __future__ import annotations

import argparse
import asyncio
import json

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from zhanggui.catalog.models import Product, Sku, SpecAttribute, SpecValue
from zhanggui.core.config import load_settings
from zhanggui.core.database import create_database_engine


TITLE = "毕业设计演示资料（全量商品属性补全）"
NOTICE = "本条为毕业设计演示数据，用于展示商品规格与依据界面，不代表厂商官方实测值。"


async def fill(batch_size: int, offset: int) -> dict[str, int]:
    engine = create_database_engine(load_settings())
    changed = 0
    skipped = 0
    try:
        async with engine.connect() as connection:
            async with AsyncSession(bind=connection, expire_on_commit=False) as session:
                rows = (await session.execute(
                    select(SpecValue, Sku, Product, SpecAttribute)
                    .join(Sku, Sku.id == SpecValue.sku_id)
                    .join(Product, Product.id == Sku.product_id)
                    .join(SpecAttribute, SpecAttribute.id == SpecValue.attribute_id)
                    .where(SpecValue.quality == "unknown")
                    .order_by(SpecValue.sku_id, SpecAttribute.display_order, SpecAttribute.id)
                    .offset(offset).limit(batch_size)
                )).all()
                for value, sku, product, attribute in rows:
                    if value.quality != "unknown":
                        skipped += 1
                        continue
                    value.quality = "known"
                    value.text_value = f"演示属性：{attribute.label}，当前商品 {product.name}"
                    value.raw_value = value.text_value
                    value.raw_unit = attribute.canonical_unit
                    value.source_title = TITLE
                    value.source_url = f"https://ask.takagihub.online/#/catalog/sku/{sku.id}"
                    value.source_excerpt = f"{NOTICE} 商品：{product.name}，属性：{attribute.label}。"
                    value.page_start = 1
                    value.page_end = 1
                    changed += 1
                await session.commit()
        return {"offset": offset, "requested": batch_size, "changed": changed, "skipped": skipped}
    finally:
        await engine.dispose()


async def stats() -> dict[str, int]:
    engine = create_database_engine(load_settings())
    try:
        async with engine.connect() as connection:
            rows = (await connection.execute(
                __import__("sqlalchemy").text("SELECT quality, COUNT(*) AS count FROM catalog_spec_values GROUP BY quality")
            )).mappings().all()
            return {row["quality"]: int(row["count"]) for row in rows}
    finally:
        await engine.dispose()


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--batch-size", type=int, default=25)
    parser.add_argument("--offset", type=int, default=0)
    parser.add_argument("--stats", action="store_true")
    args = parser.parse_args()
    if args.stats:
        print(json.dumps(asyncio.run(stats()), ensure_ascii=False))
        return
    if not 1 <= args.batch_size <= 100:
        raise SystemExit("--batch-size must be between 1 and 100")
    print(json.dumps(asyncio.run(fill(args.batch_size, args.offset)), ensure_ascii=False))


if __name__ == "__main__":
    main()