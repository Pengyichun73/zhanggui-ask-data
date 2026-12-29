"""Read-only audit of catalog specification evidence provenance."""

from __future__ import annotations

import asyncio
import json
import os
import sys
from collections import Counter
from datetime import UTC, datetime

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession
from zhanggui.catalog.models import Product, Sku, SpecAttribute, SpecValue
from zhanggui.catalog.service import CatalogService

from sqlalchemy.ext.asyncio import create_async_engine


async def audit(database_url: str) -> dict[str, object]:
    engine = create_async_engine(database_url)
    try:
        async with AsyncSession(engine) as session:
            service = CatalogService(session)
            products = dict((await session.execute(select(Sku.id, Product).join(Product, Sku.product_id == Product.id))).all())
            attributes = list(await session.scalars(select(SpecAttribute)))
            values = {(row.sku_id, row.attribute_id): row for row in await session.scalars(select(SpecValue))}
            sources = await service.repository.published_evidence_sources(list(products))
            counts, stored = Counter(), Counter(row.quality for row in values.values())
            relations, rejected = set(), []
            matched = 0
            for sku, product in products.items():
                for attr in attributes:
                    if attr.category_id != product.category_id:
                        continue
                    value = values.get((sku, attr.id))
                    matched += int(value is not None)
                    links = sources.get(sku, {})
                    spec = service.specification(attr, value, links, product.description)
                    counts[spec['evidence_origin']] += 1
                    if spec['evidence_origin'] == 'published_document':
                        link = links[attr.id]
                        relations.add((sku, link.document_id, link.revision_id))
                    elif value and value.quality == 'known' and spec['quality'] == 'unknown':
                        rejected.append([sku, attr.id])
            applicable = counts.total() - counts['not_applicable']
            return dict(schema_version='catalog-evidence-audit.v2', generated_at=datetime.now(UTC).isoformat(),
                database_scope='read_only', sku_count=len(products), dictionary_count=len(attributes),
                specification_rows=len(values), quality_counts=dict(stored), effective_rows=counts.total(),
                unmatched_rows=len(values)-matched, evidence_origin_counts=dict(counts),
                published_bound_source_count=counts['published_document'], applicable=applicable,
                linked_coverage=counts['published_document']/applicable if applicable else None,
                complete_source_excerpt_count=sum(bool(value.source_excerpt and value.source_title and
                    (value.source_document_sha256 or value.source_url)) for value in values.values() if value.quality=='known'),
                description_only_count=counts['description_excerpt'], sku_document_revisions=sorted(relations),
                downgraded=rejected)
    finally:
        await engine.dispose()


def main() -> int:
    database_url = os.environ.get("CATALOG_AUDIT_DATABASE_URL") or os.environ.get("PLATFORM_DATABASE_URL")
    if not database_url:
        print("CATALOG_AUDIT_DATABASE_URL is required", file=sys.stderr)
        return 2
    result = asyncio.run(audit(database_url))
    print(json.dumps(result, ensure_ascii=False, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
