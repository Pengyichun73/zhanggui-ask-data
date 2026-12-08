import argparse
import asyncio
import hashlib
import json
from pathlib import Path

from sqlalchemy import exists, select, text, tuple_
from sqlalchemy.ext.asyncio import AsyncSession

from zhanggui.catalog import models
from zhanggui.catalog.schemas import CatalogImport
from zhanggui.core.errors import PlatformError


def read_manifest(path: Path) -> tuple[CatalogImport, str]:
    if path.stat().st_size > 4 * 1024 * 1024:
        raise ValueError("目录数据清单不得超过4MB")
    manifest = CatalogImport.model_validate_json(path.read_text(encoding="utf-8"))
    canonical = json.dumps(manifest.model_dump(mode="json"), ensure_ascii=False, sort_keys=True, separators=(",", ":"))
    return manifest, hashlib.sha256(canonical.encode()).hexdigest()


async def apply_manifest(manifest: CatalogImport, fingerprint: str, *, reuse_definitions: bool = False) -> str:
    from zhanggui.core.config import load_settings
    from zhanggui.core.database import create_database_engine
    from zhanggui.knowledge.ingestion.models import KnowledgeDocument, KnowledgeRevision, KnowledgeSource

    settings = load_settings()
    engine = create_database_engine(settings)
    if engine is None:
        raise PlatformError("DEPENDENCY_UNAVAILABLE", "导入目录需要平台数据库。", 503)
    try:
        async with engine.connect() as connection:
            locked = await connection.scalar(text("SELECT GET_LOCK('zhanggui_catalog_import', 15)"))
            await connection.commit()
            if locked != 1:
                raise PlatformError("CATALOG_IMPORT_BUSY", "另一项目录维护正在执行。", 409)
            try:
                async with AsyncSession(bind=connection) as session, session.begin():
                    prior = await session.get(models.ImportBatch, manifest.batch_id)
                    if prior:
                        if prior.fingerprint != fingerprint:
                            raise PlatformError("CATALOG_IMPORT_CONFLICT", "同批次内容已变化，不能覆盖原目录。", 409)
                        return "already_applied"
                    categories = []
                    remaining = {item.id: item for item in manifest.categories}
                    while remaining:
                        ready = [item for item in remaining.values() if item.parent_id not in remaining]
                        categories.extend(ready)
                        for item in ready:
                            remaining.pop(item.id)
                    groups = [(models.Category, categories), (models.Product, manifest.products), (models.Sku, manifest.skus),
                              (models.SpecAttribute, list(manifest.attributes)), (models.SpecValue, manifest.values),
                              (models.DocumentLink, manifest.documents), (models.LegacySkuLink, manifest.legacy_links)]
                    for model, items in groups:
                        if not items:
                            continue
                        if reuse_definitions and model in (models.Category, models.SpecAttribute):
                            additions = []
                            for item in items:
                                existing = await session.get(model, item.id)
                                if existing is None:
                                    additions.append(item)
                                elif any(getattr(existing, field) != value for field, value in item.model_dump().items()):
                                    raise PlatformError("CATALOG_IMPORT_CONFLICT", "复用类目或属性必须与既有定义完全一致，未覆盖原定义。", 409)
                            items[:] = additions
                            if not items:
                                continue
                        columns = list(model.__table__.primary_key.columns)
                        identities = [tuple(getattr(item, column.name) for column in columns) for item in items]
                        predicate = columns[0].in_([item[0] for item in identities]) if len(columns) == 1 else tuple_(*columns).in_(identities)
                        if await session.scalar(select(columns[0]).where(predicate).limit(1)) is not None:
                            raise PlatformError("CATALOG_IMPORT_CONFLICT", "清单涉及既有目录标识；本工具只支持首次增量登记，不覆盖更新。", 409)
                    for item in manifest.documents:
                        if item.document_id:
                            revision = await session.get(KnowledgeRevision, item.revision_id)
                            document = await session.get(KnowledgeDocument, item.document_id)
                            if (not revision or not document or revision.document_id != document.id or document.published_revision_id != revision.id
                                or revision.status != "published" or revision.collection_name != settings.knowledge_ingest_collection
                                or revision.embedding_model != settings.knowledge_embedding_model):
                                raise PlatformError("CATALOG_DOCUMENT_INVALID", "资料修订不是指定文档的当前发布版本。", 409)
                            if not await session.scalar(select(exists().where(KnowledgeSource.published_sha256 == document.id))):
                                raise PlatformError("CATALOG_DOCUMENT_INVALID", "资料缺少当前有效的发布来源，未登记适用关系。", 409)
                    for model, items in groups:
                        session.add_all([model(**item.model_dump()) for item in items])
                        await session.flush()
                    session.add(models.ImportBatch(id=manifest.batch_id, fingerprint=fingerprint))
                return "applied"
            finally:
                await connection.execute(text("SELECT RELEASE_LOCK('zhanggui_catalog_import')"))
                await connection.commit()
    finally:
        await engine.dispose()


def main():
    parser = argparse.ArgumentParser(description="显式登记目录清单；默认仅验证结构，不连接数据库")
    parser.add_argument("--file", type=Path, required=True)
    parser.add_argument("--apply", action="store_true")
    parser.add_argument("--reuse-definitions", action="store_true", help="仅允许复用完全一致的既有类目与属性；不覆盖商品、规格或资料")
    args = parser.parse_args()
    manifest, fingerprint = read_manifest(args.file)
    result = asyncio.run(apply_manifest(manifest, fingerprint, reuse_definitions=args.reuse_definitions)) if args.apply else "validated_only"
    print(json.dumps({"status": result, "batch_id": manifest.batch_id, "fingerprint": fingerprint,
                      "categories": len(manifest.categories), "skus": len(manifest.skus), "specifications": len(manifest.values)}))


if __name__ == "__main__":
    main()
