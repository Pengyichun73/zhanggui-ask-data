import asyncio
import json
from pathlib import Path

from sqlalchemy import text

from zhanggui.core.config import load_settings
from zhanggui.core.database import create_customer_engine, create_database_engine


async def inventory() -> dict:
    settings = load_settings()
    platform = create_database_engine(settings)
    customer = create_customer_engine(settings)
    if platform is None or customer is None:
        raise RuntimeError("需要配置平台与客服只读连接")
    try:
        async with customer.connect() as connection:
            skus = (await connection.execute(text("""
                SELECT s.sku_id, s.sku_name, s.sku_category,
                       COUNT(DISTINCT d.order_id) AS order_count,
                       COUNT(d.order_detail_id) AS order_line_count
                FROM sku_info s LEFT JOIN order_detail d ON d.sku_id=s.sku_id
                GROUP BY s.sku_id, s.sku_name, s.sku_category ORDER BY s.sku_id
            """))).mappings().all()
        async with platform.connect() as connection:
            documents = (await connection.execute(text("""
                SELECT d.id AS document_id, d.title, r.id AS revision_id, r.page_count, r.chunk_count
                FROM knowledge_ingest_documents d JOIN knowledge_ingest_revisions r ON r.id=d.published_revision_id
                WHERE r.status='published' AND r.collection_name=:collection AND r.embedding_model=:model
                  AND EXISTS (SELECT 1 FROM knowledge_ingest_sources s WHERE s.published_sha256=d.id)
                ORDER BY d.title, d.id
            """), {"collection": settings.knowledge_ingest_collection, "model": settings.knowledge_embedding_model})).mappings().all()
            mappings = (await connection.execute(text("""
                SELECT m.source_system, m.sku_id, m.product_id, p.model_code, p.display_name, m.basis, m.confirmed
                FROM service_sku_models m JOIN service_product_models p ON p.id=m.product_id
                ORDER BY m.source_system, m.sku_id
            """))).mappings().all()
        return {"source": "readonly_database_inventory", "business_writes": 0,
                "skus": [dict(row) for row in skus], "documents": [dict(row) for row in documents],
                "existing_mappings": [dict(row) for row in mappings]}
    finally:
        await platform.dispose()
        await customer.dispose()


if __name__ == "__main__":
    print(json.dumps(asyncio.run(inventory()), ensure_ascii=False))
