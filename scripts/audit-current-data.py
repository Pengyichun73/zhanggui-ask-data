"""只读核对当前元数据投影与已发布知识；不会重建索引。"""

import argparse
import asyncio
from collections import Counter
from dataclasses import asdict
import json

import httpx
from pymilvus import MilvusClient
from sqlalchemy import text

from zhanggui.analytics.indexing import _column_points, _metric_points
from zhanggui.analytics.repository import MetaRepository
from zhanggui.core.config import load_settings
from zhanggui.core.database import create_analytics_engines, create_customer_engine, create_database_engine, create_session_factory


async def audit():
    settings = load_settings()
    engines = {"platform": create_database_engine(settings), "customer": create_customer_engine(settings), **create_analytics_engines(settings)}
    report = {"read_only": True}
    try:
        async with create_session_factory(engines["meta"])() as session:
            meta = MetaRepository(session)
            columns, metrics = await meta.list_columns(), await meta.list_metrics()
        expected = {"column": {point.point_id: asdict(point) for column in columns for point in _column_points(column)},
                    "metric": {point.point_id: asdict(point) for metric in metrics for point in _metric_points(metric)}}
        expected_values = {f"{column.id}.{str(value).strip()}": {"id": f"{column.id}.{str(value).strip()}", "column_id": column.id, "value": str(value).strip()}
                           for column in columns for value in column.examples if str(value).strip()}
        async with engines["platform"].connect() as connection:
            published = [dict(row) for row in (await connection.execute(text(
                "SELECT r.id,r.document_id,r.collection_name,r.chunk_count,r.indexed_chunks,r.embedded_chunks,r.status "
                "FROM knowledge_ingest_documents d JOIN knowledge_ingest_revisions r ON r.id=d.published_revision_id"
            ))).mappings()]
            queries = {
                "skus": "SELECT COUNT(*) FROM catalog_skus",
                "spec_quality": "SELECT quality,COUNT(*) AS count FROM catalog_spec_values GROUP BY quality",
                "without_confirmed_manual": "SELECT COUNT(*) FROM catalog_skus s WHERE NOT EXISTS (SELECT 1 FROM catalog_document_links l JOIN knowledge_ingest_documents d ON d.id=l.document_id WHERE l.sku_id=s.id AND l.confirmed=1 AND l.revision_id=d.published_revision_id)",
                "without_default_image": "SELECT COUNT(*) FROM catalog_skus s WHERE s.image_path IS NULL AND NOT EXISTS (SELECT 1 FROM catalog_galleries g JOIN catalog_images i ON i.id=g.default_image_id AND i.sku_id=g.sku_id WHERE g.sku_id=s.id)",
                "revision_states": "SELECT status,COUNT(*) AS count FROM knowledge_ingest_revisions GROUP BY status",
                "latest_revision_states": "SELECT r.status,COUNT(*) AS count FROM knowledge_ingest_documents d JOIN knowledge_ingest_revisions r ON r.id=d.latest_revision_id GROUP BY r.status",
                "expired_processing_leases": "SELECT COUNT(*) FROM knowledge_ingest_revisions WHERE status IN ('parsing','chunking','embedding','indexing') AND (lease_expires_at IS NULL OR lease_expires_at<UTC_TIMESTAMP())",
                "source_states": "SELECT ready,COUNT(*) AS count FROM knowledge_ingest_sources GROUP BY ready",
                "figures": "SELECT status,COUNT(*) AS count FROM knowledge_figure_assets GROUP BY status",
                "admin_tables": "SELECT COUNT(*) FROM information_schema.tables WHERE table_schema=DATABASE() AND table_name IN ('admin_role_bindings','ai_mutation_proposals','admin_audit_logs')",
            }
            report["platform"] = {}
            for label, sql in queries.items():
                rows = (await connection.execute(text(sql))).mappings().all()
                report["platform"][label] = [dict(row) for row in rows] if len(rows) != 1 or len(rows[0]) != 1 else next(iter(rows[0].values()))
        async with engines["customer"].connect() as connection:
            report["business_counts"] = {name: await connection.scalar(text("SELECT COUNT(*) FROM " + name)) for name in ("order_info", "order_detail", "logistics", "postsale")}
        async with engines["dw"].connect() as connection:
            report["reference_orders"] = [dict(row) for row in (await connection.execute(text(
                "SELECT r.region_name,SUM(f.order_amount) AS amount,COUNT(*) AS orders FROM fact_order f LEFT JOIN dim_region r ON r.region_id=f.region_id GROUP BY r.region_name ORDER BY r.region_name"
            ))).mappings()]
        report["milvus"] = await asyncio.to_thread(vector_audit, settings, expected, published)
        async with httpx.AsyncClient(base_url=settings.elasticsearch_url, timeout=30, trust_env=False) as client:
            response = await client.post("/" + settings.elasticsearch_value_index + "/_search", json={"size": 10000, "query": {"match_all": {}}})
            response.raise_for_status()
            payload = response.json()
            actual = {item["_id"]: item["_source"] for item in payload["hits"]["hits"]}
            sample = await client.post("/" + settings.elasticsearch_value_index + "/_search", json={"size": 3, "query": {"match": {"value": "华东"}}})
            sample.raise_for_status()
            report["elasticsearch"] = {"expected": len(expected_values), "actual": payload["hits"]["total"], "projection_matches": actual == expected_values,
                                       "east_china_hits": sample.json()["hits"]["total"]}
        report["runtime_policy"] = {key: getattr(settings, key) for key in (
            "worker_concurrency", "analytics_fast_path_enabled", "progressive_delivery_enabled", "knowledge_token_delivery_enabled",
            "knowledge_first_text_timeout_seconds", "knowledge_extractive_fallback_enabled", "ai_run_timeout_seconds", "ai_max_model_calls", "ai_max_total_tokens",
            "knowledge_ingest_enabled", "knowledge_ocr_enabled", "admin_governance_enabled")}
        return report
    finally:
        for engine in engines.values():
            if engine is not None:
                await engine.dispose()


def vector_audit(settings, expected, published):
    client = MilvusClient(uri=settings.milvus_uri, timeout=30)
    result = {}
    try:
        for kind, name in (("column", settings.milvus_column_collection), ("metric", settings.milvus_metric_collection)):
            iterator = client.query_iterator(collection_name=name, batch_size=200, output_fields=["point_id", "business_id", "kind", "text"], consistency_level="Strong")
            actual = {}
            try:
                while batch := iterator.next():
                    actual.update({row["point_id"]: row for row in batch})
            finally:
                iterator.close()
            result[kind] = {"actual": len(actual), "expected": len(expected[kind]), "projection_matches": actual == expected[kind]}
        for name in sorted({row["collection_name"] for row in published}):
            iterator = client.query_iterator(collection_name=name, batch_size=200, output_fields=["document_id", "revision_id"], consistency_level="Strong")
            counts = Counter()
            try:
                while batch := iterator.next():
                    counts.update((row["document_id"], row["revision_id"]) for row in batch)
            finally:
                iterator.close()
            documents = [row for row in published if row["collection_name"] == name]
            current = {(row["document_id"], row["id"]) for row in documents}
            mismatches = sum(counts[(row["document_id"], row["id"])] != row["chunk_count"] or row["chunk_count"] != row["indexed_chunks"] or row["chunk_count"] != row["embedded_chunks"] or row["status"] != "published" for row in documents)
            result[name] = {"published_documents": len(documents), "published_chunks": sum(counts[key] for key in current),
                            "expected_published_chunks": sum(row["chunk_count"] for row in documents), "inconsistent_revisions": mismatches,
                            "other_revision_chunks": sum(count for key, count in counts.items() if key not in current)}
        return result
    finally:
        client.close()


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--execute", action="store_true", help="允许连接真实数据库执行只读核对")
    if not parser.parse_args().execute:
        parser.error("需要显式 --execute；不会执行任何重建或导入")
    print(json.dumps(asyncio.run(audit()), ensure_ascii=False, default=str))
