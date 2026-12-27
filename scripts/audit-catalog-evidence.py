"""Read-only audit of catalog specification evidence provenance."""

from __future__ import annotations

import asyncio
import json
import os
import sys
from collections import Counter
from datetime import UTC, datetime

from sqlalchemy import text

from sqlalchemy.ext.asyncio import create_async_engine


async def audit(database_url: str) -> dict[str, object]:
    engine = create_async_engine(database_url, pool_pre_ping=True)
    try:
        async with engine.connect() as connection:
            rows = (
                await connection.execute(
                    text(
                        """
                        SELECT sv.sku_id, sv.attribute_id, sv.quality,
                               sv.source_title, sv.source_url, sv.source_document_sha256,
                               sv.source_excerpt, sv.match_method,
                               dl.document_id AS linked_document_id,
                               dl.revision_id AS linked_revision_id,
                               kd.published_revision_id,
                               kr.status AS revision_status,
                               ks.published_sha256 AS published_source_id
                        FROM catalog_spec_values sv
                        LEFT JOIN catalog_document_links dl
                          ON dl.sku_id = sv.sku_id
                         AND (dl.source_document_sha256 = sv.source_document_sha256
                              OR (sv.source_document_sha256 IS NULL
                                  AND sv.source_url IS NOT NULL
                                  AND dl.source_url = sv.source_url))
                        LEFT JOIN knowledge_ingest_documents kd ON kd.id = dl.document_id
                        LEFT JOIN knowledge_ingest_revisions kr
                          ON kr.id = dl.revision_id
                         AND kr.document_id = kd.id
                        LEFT JOIN knowledge_ingest_sources ks
                          ON ks.published_sha256 = kd.id
                        ORDER BY sv.sku_id, sv.attribute_id
                        """
                    )
                )
            ).mappings().all()

        status = Counter()
        origin = Counter()
        complete_source = 0
        published_bound = 0
        description_only = 0
        fingerprint_missing = 0
        relation_mismatch = 0
        seen = set()

        for row in rows:
            key = (row["sku_id"], row["attribute_id"])
            if key in seen:
                continue
            seen.add(key)
            quality = row["quality"] or "unknown"
            status[quality] += 1
            if quality == "not_applicable":
                origin["not_applicable"] += 1
                continue

            excerpt = bool((row["source_excerpt"] or "").strip())
            source = bool(row["source_url"] or row["source_document_sha256"])
            if excerpt and source:
                complete_source += 1

            is_published = bool(
                row["linked_document_id"]
                and row["published_revision_id"]
                and row["linked_revision_id"] == row["published_revision_id"]
                and row["revision_status"] == "published"
                and row["published_source_id"] == row["linked_document_id"]
            )
            if is_published:
                published_bound += 1
                origin["published_document"] += 1
            elif row["match_method"] and excerpt and not source:
                description_only += 1
                origin["description_excerpt"] += 1
            elif source:
                origin["catalog_source"] += 1
            else:
                origin["unknown"] += 1

            if not row["source_document_sha256"] and not row["source_url"]:
                fingerprint_missing += 1
            if row["linked_document_id"] and not is_published:
                relation_mismatch += 1

        return {
            "schema_version": "catalog-evidence-audit.v1",
            "generated_at": datetime.now(UTC).isoformat(),
            "database_scope": "read_only",
            "specification_rows": len(seen),
            "quality_counts": dict(status),
            "evidence_origin_counts": dict(origin),
            "complete_source_excerpt_count": complete_source,
            "published_bound_source_count": published_bound,
            "description_only_count": description_only,
            "source_fingerprint_missing_count": fingerprint_missing,
            "published_relation_mismatch_count": relation_mismatch,
        }
    finally:
        await engine.dispose()


def main() -> int:
    database_url = os.environ.get("CATALOG_AUDIT_DATABASE_URL")
    if not database_url:
        print("CATALOG_AUDIT_DATABASE_URL is required", file=sys.stderr)
        return 2
    result = asyncio.run(audit(database_url))
    print(json.dumps(result, ensure_ascii=False, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
