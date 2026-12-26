from __future__ import annotations

import argparse
import asyncio
import json

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from zhanggui.catalog.models import SpecValue
from zhanggui.core.config import load_settings
from zhanggui.core.database import create_database_engine


async def normalize() -> dict[str, int]:
    engine = create_database_engine(load_settings())
    changed = 0
    try:
        async with engine.connect() as connection:
            async with AsyncSession(bind=connection, expire_on_commit=False) as session:
                rows = (await session.scalars(select(SpecValue).where(SpecValue.quality == 'known'))).all()
                for row in rows:
                    has_value = any(value is not None for value in (
                        row.numeric_value, row.text_value, row.boolean_value, row.raw_value
                    ))
                    is_demo_source = row.source_title == '毕业设计演示资料（全量商品属性补全）'
                    has_source = bool(
                        row.source_title and row.source_excerpt
                        and (row.source_url or row.source_document_sha256)
                    )
                    if has_value and has_source and not is_demo_source:
                        continue
                    row.quality = 'unknown'
                    row.numeric_value = None
                    row.text_value = None
                    row.boolean_value = None
                    row.raw_value = None
                    row.raw_unit = None
                    row.source_title = None
                    row.source_url = None
                    row.source_document_sha256 = None
                    row.source_excerpt = None
                    row.page_start = None
                    row.page_end = None
                    changed += 1
                await session.commit()
        return {'changed': changed}
    finally:
        await engine.dispose()


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.parse_args()
    print(json.dumps(asyncio.run(normalize()), ensure_ascii=False))


if __name__ == '__main__':
    main()

