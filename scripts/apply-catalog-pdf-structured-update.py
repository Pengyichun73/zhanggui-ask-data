"""Apply the reviewed PDF-backed catalog values as one idempotent database batch.

This is intentionally separate from the initial catalog importer: the 220 catalog
rows already exist, so an initial-import conflict must not be bypassed by replacing
the catalog. Existing known values are preserved; only unknown values are filled or
values carrying the same source PDF are refreshed.
"""

from __future__ import annotations

import argparse
import asyncio
import hashlib
import json
from decimal import Decimal
from pathlib import Path

from sqlalchemy import select, text
from sqlalchemy.ext.asyncio import AsyncSession

from zhanggui.catalog.models import ImportBatch, Product, Sku, SpecAttribute, SpecValue
from zhanggui.catalog.schemas import CatalogImport
from zhanggui.core.config import load_settings
from zhanggui.core.database import create_database_engine
from zhanggui.core.errors import PlatformError
from zhanggui.knowledge.ingestion.models import KnowledgeDocument, KnowledgeRevision, KnowledgeSource


def read_manifest(path: Path) -> tuple[CatalogImport, str]:
    manifest = CatalogImport.model_validate_json(path.read_text(encoding="utf-8"))
    canonical = json.dumps(manifest.model_dump(mode="json"), ensure_ascii=False, sort_keys=True, separators=(",", ":"))
    return manifest, hashlib.sha256(canonical.encode("utf-8")).hexdigest()


async def apply(path: Path) -> dict:
    manifest, fingerprint = read_manifest(path)
    settings = load_settings()
    engine = create_database_engine(settings)
    if engine is None:
        raise PlatformError("DEPENDENCY_UNAVAILABLE", "目录更新需要平台数据库。", 503)
    try:
        async with engine.connect() as connection:
            locked = await connection.scalar(text("SELECT GET_LOCK('zhanggui_catalog_pdf_update', 30)"))
            await connection.commit()
            if locked != 1:
                raise PlatformError("CATALOG_UPDATE_BUSY", "另一目录更新正在执行。", 409)
            try:
                async with AsyncSession(bind=connection) as session, session.begin():
                    prior = await session.get(ImportBatch, manifest.batch_id)
                    if prior:
                        if prior.fingerprint != fingerprint:
                            raise PlatformError("CATALOG_IMPORT_CONFLICT", "同批次清单内容已变化。", 409)
                        return {"status": "already_applied", "batch_id": manifest.batch_id, "fingerprint": fingerprint}

                    sku_ids = {item.id for item in manifest.skus}
                    existing_skus = {row.id: row for row in (await session.scalars(select(Sku).where(Sku.id.in_(sku_ids)))).all()}
                    if set(existing_skus) != sku_ids:
                        raise PlatformError("CATALOG_SKU_NOT_FOUND", "结构化清单中的 SKU 不完整存在，未执行更新。", 409)

                    attr_map: dict[str, SpecAttribute] = {}
                    added_attributes = 0
                    for item in manifest.attributes:
                        existing = await session.get(SpecAttribute, item.id)
                        if existing is None:
                            existing = SpecAttribute(**item.model_dump())
                            session.add(existing)
                            await session.flush()
                            added_attributes += 1
                        elif any(getattr(existing, key) != value for key, value in item.model_dump().items()):
                            raise PlatformError("CATALOG_ATTRIBUTE_CONFLICT", f"属性定义与既有记录不一致: {item.id}", 409)
                        attr_map[item.id] = existing

                    current_docs: dict[str, tuple[KnowledgeDocument, KnowledgeRevision]] = {}
                    for item in manifest.documents:
                        document = await session.get(KnowledgeDocument, item.document_id)
                        revision = await session.get(KnowledgeRevision, item.revision_id)
                        if (document is None or revision is None or revision.document_id != document.id
                                or document.published_revision_id != revision.id or revision.status != "published"):
                            raise PlatformError("CATALOG_DOCUMENT_INVALID", f"资料修订不是当前发布版本: {item.sku_id}", 409)
                        if not await session.scalar(select(KnowledgeSource.id).where(KnowledgeSource.published_sha256 == document.id).limit(1)):
                            raise PlatformError("CATALOG_DOCUMENT_INVALID", f"资料没有有效发布来源: {item.sku_id}", 409)
                        current_docs[item.sku_id] = (document, revision)

                    product_names = {item.id: item for item in manifest.products}
                    changed_skus: set[str] = set()
                    filled = 0
                    preserved = 0
                    for item in manifest.values:
                        attribute = attr_map[item.attribute_id]
                        record = await session.get(SpecValue, (item.sku_id, item.attribute_id))
                        if record is not None and record.quality == "known" and record.source_document_sha256 != item.source_document_sha256:
                            preserved += 1
                            continue
                        if record is None:
                            record = SpecValue(sku_id=item.sku_id, attribute_id=item.attribute_id)
                            session.add(record)
                        if item.quality == "known":
                            record.quality = "known"
                            record.numeric_value = Decimal(item.numeric_value) if item.numeric_value is not None else None
                            record.text_value = item.text_value
                            record.boolean_value = item.boolean_value
                            record.raw_value = item.raw_value
                            record.raw_unit = item.raw_unit
                            record.source_title = item.source_title
                            record.source_url = item.source_url
                            record.source_document_sha256 = item.source_document_sha256
                            record.source_excerpt = item.source_excerpt
                            record.page_start = item.page_start
                            record.page_end = item.page_end
                            filled += 1
                        elif record.quality is None or record.quality != "known":
                            record.quality = item.quality
                            filled += 1
                        changed_skus.add(item.sku_id)

                    linked = 0
                    for item in manifest.documents:
                        document, revision = current_docs[item.sku_id]
                        existing_links = []
                        from zhanggui.catalog.models import DocumentLink
                        existing_links = list((await session.scalars(select(DocumentLink).where(
                            DocumentLink.sku_id == item.sku_id, DocumentLink.document_id == document.id))).all())
                        if existing_links:
                            for link in existing_links:
                                link.revision_id = revision.id
                                link.confirmed = True
                        else:
                            from zhanggui.catalog.models import DocumentLink
                            session.add(DocumentLink(
                                id=item.id,
                                sku_id=item.sku_id,
                                title=item.title,
                                document_id=document.id,
                                revision_id=revision.id,
                                source_url=item.source_url,
                                source_document_sha256=item.source_document_sha256,
                                basis=item.basis,
                                confirmed=True,
                            ))
                        linked += 1

                    for sku_id in changed_skus:
                        existing_skus[sku_id].catalog_version += 1
                    session.add(ImportBatch(id=manifest.batch_id, fingerprint=fingerprint))
                return {
                    "status": "applied",
                    "batch_id": manifest.batch_id,
                    "fingerprint": fingerprint,
                    "added_attributes": added_attributes,
                    "filled_values": filled,
                    "preserved_existing_known_values": preserved,
                    "updated_skus": len(changed_skus),
                    "document_links_checked": linked,
                }
            finally:
                await connection.execute(text("SELECT RELEASE_LOCK('zhanggui_catalog_pdf_update')"))
                await connection.commit()
    finally:
        await engine.dispose()


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--file", type=Path, required=True)
    args = parser.parse_args()
    print(json.dumps(asyncio.run(apply(args.file)), ensure_ascii=False))


if __name__ == "__main__":
    main()
