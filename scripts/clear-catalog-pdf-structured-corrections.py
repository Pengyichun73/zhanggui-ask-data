"""Clear PDF-derived values that were rejected by the tightened extractor rules."""

from __future__ import annotations

import argparse
import asyncio
import hashlib
import json
from pathlib import Path

from sqlalchemy import select, text
from sqlalchemy.ext.asyncio import AsyncSession

from zhanggui.catalog.models import ImportBatch, Sku, SpecValue
from zhanggui.core.config import load_settings
from zhanggui.core.database import create_database_engine
from zhanggui.core.errors import PlatformError


CORRECTIONS = (
    ("asus-gt-axe11000", "router-wireless-standard"),
    ("asus-gt-axe11000", "router-wan-ports"),
    ("asus-gt-axe11000", "router-lan-ports"),
    ("asus-zenwifi-pro-et12", "router-wireless-standard"),
    ("garmin-forerunner-265", "sports-gps"),
    ("garmin-forerunner-965", "sports-gps"),
    ("garmin-venu-3", "sports-gps"),
)


async def apply(report_path: Path) -> dict:
    report = json.loads(report_path.read_text(encoding="utf-8"))
    records = {item["product_id"]: item for item in report["records"]}
    canonical = json.dumps(CORRECTIONS, ensure_ascii=False, separators=(",", ":"))
    batch_id = "kb-catalog-pdf-87-structured-correction-20261221"
    fingerprint = hashlib.sha256(canonical.encode("utf-8")).hexdigest()
    settings = load_settings()
    engine = create_database_engine(settings)
    if engine is None:
        raise PlatformError("DEPENDENCY_UNAVAILABLE", "目录纠正需要平台数据库。", 503)
    try:
        async with engine.connect() as connection:
            locked = await connection.scalar(text("SELECT GET_LOCK('zhanggui_catalog_pdf_update', 30)"))
            await connection.commit()
            if locked != 1:
                raise PlatformError("CATALOG_UPDATE_BUSY", "另一目录更新正在执行。", 409)
            try:
                async with AsyncSession(bind=connection) as session, session.begin():
                    prior = await session.get(ImportBatch, batch_id)
                    if prior:
                        if prior.fingerprint != fingerprint:
                            raise PlatformError("CATALOG_IMPORT_CONFLICT", "纠正批次内容已变化。", 409)
                        return {"status": "already_applied", "batch_id": batch_id}
                    changed = 0
                    for product_id, attribute_id in CORRECTIONS:
                        sku_id = f"sku-{product_id}"
                        record = await session.get(SpecValue, (sku_id, attribute_id))
                        if record is None:
                            continue
                        expected_sha = records[product_id]["sha256"]
                        if record.source_document_sha256 != expected_sha:
                            raise PlatformError("CATALOG_EVIDENCE_CHANGED", f"纠正目标证据已变化: {sku_id}/{attribute_id}", 409)
                        record.quality = "unknown"
                        record.numeric_value = None
                        record.text_value = None
                        record.boolean_value = None
                        record.raw_value = None
                        record.raw_unit = None
                        record.source_title = None
                        record.source_url = None
                        record.source_document_sha256 = None
                        record.source_excerpt = None
                        record.page_start = None
                        record.page_end = None
                        sku = await session.get(Sku, sku_id)
                        if sku is not None:
                            sku.catalog_version += 1
                        changed += 1
                    session.add(ImportBatch(id=batch_id, fingerprint=fingerprint))
                return {"status": "applied", "batch_id": batch_id, "cleared_values": changed}
            finally:
                await connection.execute(text("SELECT RELEASE_LOCK('zhanggui_catalog_pdf_update')"))
                await connection.commit()
    finally:
        await engine.dispose()


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--report", type=Path, required=True)
    args = parser.parse_args()
    print(json.dumps(asyncio.run(apply(args.report)), ensure_ascii=False))


if __name__ == "__main__":
    main()
