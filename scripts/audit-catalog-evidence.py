"""Audit catalog specification evidence without changing business data."""

from __future__ import annotations

import argparse
import asyncio
import json
from collections import Counter
from pathlib import Path

from sqlalchemy import func, select
from zhanggui.catalog.quality import located_specification
from sqlalchemy.ext.asyncio import AsyncSession

from zhanggui.catalog.models import DocumentLink, Sku, SpecAttribute, SpecValue
from zhanggui.core.config import load_settings
from zhanggui.core.database import create_database_engine
from zhanggui.knowledge.ingestion.models import KnowledgeDocument, KnowledgeRevision, KnowledgeSource


def has_value(value: SpecValue) -> bool:
    return any(item is not None for item in (
        value.numeric_value, value.text_value, value.boolean_value, value.raw_value,
    ))


async def collect() -> dict:
    engine = create_database_engine(load_settings())
    try:
        async with engine.connect() as connection:
            async with AsyncSession(bind=connection, expire_on_commit=False) as session:
                rows = list((await session.execute(
                    select(SpecValue, SpecAttribute, Sku).join(
                        SpecAttribute, SpecAttribute.id == SpecValue.attribute_id
                    ).join(Sku, Sku.id == SpecValue.sku_id)
                )).all())

                verified = set((await session.execute(select(SpecValue.sku_id, SpecValue.attribute_id)
                                                       .where(*located_specification()))).all())
                linked = await session.scalar(select(func.count(func.distinct(DocumentLink.sku_id)))
                    .join(KnowledgeDocument, KnowledgeDocument.id == DocumentLink.document_id)
                    .join(KnowledgeRevision, KnowledgeRevision.id == DocumentLink.revision_id)
                    .join(KnowledgeSource, KnowledgeSource.published_sha256 == KnowledgeDocument.id)
                    .where(DocumentLink.confirmed.is_(True), KnowledgeRevision.document_id == KnowledgeDocument.id,
                           KnowledgeDocument.published_revision_id == KnowledgeRevision.id,
                           KnowledgeRevision.status == "published"))

                counts = Counter()
                by_sku: dict[str, Counter] = {}
                incomplete_examples: list[dict] = []
                for value, attribute, sku in rows:
                    quality = value.quality or "unknown"
                    counts[quality] += 1
                    bucket = by_sku.setdefault(sku.id, Counter())
                    bucket[quality] += 1
                    if quality != "known":
                        continue

                    value_present = has_value(value)
                    source_complete = bool(
                        value.source_title and value.source_excerpt
                        and (value.source_url or value.source_document_sha256)
                    )
                    source_matches_link = (value.sku_id, value.attribute_id) in verified
                    if source_matches_link:
                        counts["evidence_complete_known"] += 1
                        bucket["evidence_complete_known"] += 1
                    else:
                        counts["known_missing_complete_evidence"] += 1
                        bucket["known_missing_complete_evidence"] += 1
                        incomplete_examples.append({
                            "sku_id": sku.id,
                            "model_code": sku.model_code,
                            "attribute_id": attribute.id,
                            "attribute": attribute.label,
                            "value_present": value_present,
                            "source_complete": source_complete,
                            "evidence_complete": source_matches_link,
                        })

                sku_rows = [{
                    "sku_id": sku_id,
                    "known": bucket["known"],
                    "evidence_complete_known": bucket["evidence_complete_known"],
                    "known_missing_complete_evidence": bucket["known_missing_complete_evidence"],
                    "unknown": bucket["unknown"],
                    "not_applicable": bucket["not_applicable"],
                } for sku_id, bucket in sorted(by_sku.items())]
                known = counts["known"]
                return {
                    "schema_version": "catalog-evidence-audit.v2",
                    "definition": {
                        "evidence_complete_known": "quality=known、值非空、来源标题与摘录非空、来源 URL 或文件指纹存在，并能匹配当前商品已确认且已发布的资料",
                        "source_of_truth": ["catalog_spec_values", "catalog_document_links", "knowledge_ingest_documents", "knowledge_ingest_revisions", "knowledge_ingest_sources"],
                    },
                    "counts": {**counts, "known_evidence_rate": (counts["evidence_complete_known"] / known if known else 0)},
                    "published_linked_skus": linked,
                    "effective_counts": {"known": len(verified), "unknown": counts["unknown"] + known - len(verified),
                                         "not_applicable": counts["not_applicable"]},
                    "sku_count": len(by_sku),
                    "sku_rows": sku_rows,
                    "incomplete_examples": incomplete_examples,
                }
    finally:
        await engine.dispose()


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--output", type=Path)
    args = parser.parse_args()
    report = asyncio.run(collect())
    payload = json.dumps(report, ensure_ascii=False, indent=2)
    if args.output:
        args.output.parent.mkdir(parents=True, exist_ok=True)
        args.output.write_text(payload + "\n", encoding="utf-8")
    print(payload)


if __name__ == "__main__":
    main()
