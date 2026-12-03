import asyncio
import hashlib
import json
import os
from datetime import date, datetime
from decimal import Decimal

import httpx
from pymilvus import DataType, MilvusClient
from sqlalchemy import text
from sqlalchemy.ext.asyncio import create_async_engine


def normalized(value):
    if isinstance(value, dict):
        return {str(key): normalized(item) for key, item in value.items()}
    if isinstance(value, (list, tuple)):
        return [normalized(item) for item in value]
    if isinstance(value, (datetime, date)):
        return {"$datetime": value.isoformat()}
    if isinstance(value, Decimal):
        return {"$decimal": str(value)}
    if isinstance(value, bytes):
        return {"$bytes": value.hex()}
    if hasattr(value, "item"):
        return value.item()
    return value


def fingerprint(rows):
    serialized = [json.dumps(normalized(row), ensure_ascii=False, sort_keys=True,
                             separators=(",", ":"), allow_nan=False) for row in rows]
    return hashlib.sha256("\n".join(sorted(serialized)).encode("utf-8")).hexdigest()


def quoted(name):
    return "`" + name.replace("`", "``") + "`"


async def mysql_audit(baseline):
    report = {}
    identifiers = {"column": set(), "metric": set(), "points": {}, "values": {}}
    settings = {
        "zg_meta": "ANALYTICS_META_DATABASE_URL", "zg_dw": "ANALYTICS_DW_DATABASE_URL",
        "ecs": "CUSTOMER_DATABASE_URL", "zg_platform": "PLATFORM_DATABASE_URL",
    }
    for schema, variable in settings.items():
        group = {"tables": {}, "status": "passed"}
        report[schema] = group
        engine = None
        try:
            engine = create_async_engine(os.environ[variable])
            async with engine.connect() as connection:
                await connection.execute(text("SET SESSION time_zone='+00:00'"))
                actual_schema = (await connection.execute(text("SELECT DATABASE()"))).scalar_one()
                group["schema_matches"] = actual_schema == schema
                group["grants"] = [str(row[0]).split(" TO ")[0] for row in
                                   (await connection.execute(text("SHOW GRANTS"))).all()]
                if actual_schema != schema:
                    group["status"] = "failed"
                for name, expected in baseline["mysql"][schema].items():
                    rows = (await connection.execute(text("SELECT * FROM " + quoted(name)))).mappings().all()
                    records = [dict(row) for row in rows]
                    count = (await connection.execute(text("SELECT COUNT(*) FROM " + quoted(name)))).scalar_one()
                    digest = fingerprint(records)
                    columns = (await connection.execute(text("SHOW COLUMNS FROM " + quoted(name)))).mappings().all()
                    passed = count == expected["rows"] and digest == expected["sha256"]
                    group["tables"][name] = {
                        "rows": count, "expected_rows": expected["rows"], "sha256": digest,
                        "fingerprint_matches": digest == expected["sha256"],
                        "columns": [{"name": row["Field"], "type": row["Type"], "key": row["Key"]} for row in columns],
                        "status": "passed" if passed else "failed",
                    }
                    if not passed:
                        group["status"] = "failed"
                    if schema == "zg_meta" and name in ("column_info", "metric_info"):
                        identifiers["column" if name == "column_info" else "metric"] = {str(row["id"]) for row in records}
                if schema == "ecs":
                    foreign_keys = (await connection.execute(text(
                        "SELECT COUNT(*) FROM information_schema.REFERENTIAL_CONSTRAINTS WHERE CONSTRAINT_SCHEMA=DATABASE()"
                    ))).scalar_one()
                    group["foreign_keys"] = foreign_keys
                    if foreign_keys != 18:
                        group["status"] = "failed"
                if schema == "zg_meta":
                    from zhanggui.analytics.indexing import _column_points, _metric_points
                    from zhanggui.analytics.repository import MetaRepository

                    meta = MetaRepository(connection)
                    columns = await meta.list_columns()
                    metrics = await meta.list_metrics()
                    for kind, objects, builder in (("column", columns, _column_points), ("metric", metrics, _metric_points)):
                        identifiers["points"][kind] = {point.point_id: {"business_id": point.business_id, "kind": point.kind, "text": point.text}
                                                       for item in objects for point in builder(item)}
                    for column in columns:
                        for example in column.examples:
                            value = str(example).strip()
                            if value:
                                identifier = column.id + "." + value
                                identifiers["values"][identifier] = {"id": identifier, "value": value, "column_id": column.id}
                if schema == "zg_platform":
                    group["ingestion_states"] = [dict(row) for row in (await connection.execute(text(
                        "SELECT status,COUNT(*) AS count FROM knowledge_ingest_revisions GROUP BY status"
                    ))).mappings().all()]
                if schema == "zg_dw":
                    group["reference_aggregate"] = normalized([dict(row) for row in (await connection.execute(text(
                        "SELECT r.region_name AS region_name, SUM(f.order_amount) AS sales_total "
                        "FROM fact_order f JOIN dim_region r ON f.region_id=r.region_id "
                        "JOIN dim_date d ON f.date_id=d.date_id WHERE d.year=2025 AND d.quarter='Q1' "
                        "GROUP BY r.region_name ORDER BY r.region_name"
                    ))).mappings().all()])
        except Exception as error:
            group.update(status="failed", error_type=type(error).__name__)
        finally:
            if engine is not None:
                await engine.dispose()
    return report, identifiers


def field_signature(description):
    return sorted((field["name"], int(field["type"]), bool(field.get("is_primary")),
                   {str(key): str(value) for key, value in field.get("params", {}).items()})
                  for field in description["fields"])


def milvus_audit(baseline, source_schemas, identifiers):
    report = {}
    client = MilvusClient(uri=os.environ["MILVUS_URI"], timeout=45)
    try:
        available = set(client.list_collections(timeout=30))
        for name, expected in baseline["milvus"].items():
            group = {"status": "failed", "exists": name in available}
            report[name] = group
            if name not in available:
                continue
            try:
                description = client.describe_collection(name, timeout=30)
                source = source_schemas[name]
                schema_matches = (field_signature(description) == field_signature(source["schema"])
                                  and not description.get("auto_id")
                                  and bool(description.get("enable_dynamic_field")) == bool(source["schema"].get("enable_dynamic_field")))
                indexes = [client.describe_index(name, index_name=index, timeout=30)
                           for index in client.list_indexes(name, timeout=30)]
                signature = lambda index: tuple(index.get(key) for key in ("field_name", "index_type", "metric_type"))
                index_matches = sorted(map(signature, indexes)) == sorted(map(signature, source["indexes"]))
                client.load_collection(name, timeout=45)
                iterator = client.query_iterator(collection_name=name, batch_size=100, output_fields=["*"],
                                                 consistency_level="Strong", timeout=45)
                rows = []
                try:
                    while True:
                        batch = iterator.next()
                        if not batch:
                            break
                        rows.extend(normalized(row) for row in batch)
                finally:
                    iterator.close()
                digest = fingerprint(rows)
                primary = next(field["name"] for field in description["fields"] if field.get("is_primary"))
                vector_field = next(field["name"] for field in description["fields"] if field["type"] == DataType.FLOAT_VECTOR)
                hits = client.search(collection_name=name, data=[rows[0][vector_field]], anns_field=vector_field,
                                     limit=min(10, len(rows)), search_params={"metric_type": "COSINE"},
                                     output_fields=[primary], timeout=30) if rows else []
                self_match = bool(hits) and any(str(hit["id"]) == str(rows[0][primary]) for hit in hits[0])
                group.update(rows=len(rows), expected_rows=expected["rows"], sha256=digest,
                             fingerprint_matches=digest == expected["sha256"], schema_matches=schema_matches,
                             schema=normalized(description), indexes=normalized(indexes), indexes_match=index_matches,
                             self_search_matches=self_match)
                coverage = True
                kind = {"zg_analytics_columns_v1": "column", "zg_analytics_metrics_v1": "metric"}.get(name)
                if kind:
                    retrieved_ids = {str(row["business_id"]) for row in rows}
                    coverage = retrieved_ids == identifiers[kind]
                    group.update(business_id_count=len(retrieved_ids), coverage_matches=coverage)
                    expected_points = identifiers["points"].get(kind, {})
                    actual_points = {str(row["point_id"]): {key: row[key] for key in ("business_id", "kind", "text")} for row in rows}
                    group["semantic_points_match"] = actual_points == expected_points
                    group["expected_semantic_points"] = len(expected_points)
                if name == "kb_chunks" and rows:
                    candidate = next((row for row in rows if len(str(row.get("content", ""))) > 80), rows[0])
                    group["question"] = "请介绍" + str(candidate.get("item_name") or candidate.get("title") or "知识库中的产品") + "的主要功能，并给出资料依据。"
                    group["chunk_ids"] = [str(row[primary]) for row in rows]
                group["status"] = "passed" if (schema_matches and index_matches and coverage and self_match
                                                 and len(rows) == expected["rows"] and digest == expected["sha256"]) else "failed"
                group["migration_status"] = group["status"]
                if kind and not group["semantic_points_match"]:
                    group.update(status="failed", query_readiness="needs_rebuild_after_json_fix")
            except Exception as error:
                group["error_type"] = type(error).__name__
        ingest_name = os.environ.get("KNOWLEDGE_INGEST_COLLECTION", "zg_knowledge_chunks_v2")
        report[ingest_name] = {"exists": ingest_name in available, "status": "not_initialized" if ingest_name not in available else "present",
                               "required_for_legacy_query": False}
    finally:
        client.close()
    return report


def es_audit(baseline, source_mappings, expected_values):
    report = {}
    with httpx.Client(base_url=os.environ["ELASTICSEARCH_URL"], timeout=30, trust_env=False) as client:
        health = client.get("/_cluster/health").raise_for_status().json()
        report["cluster"] = {"status": health["status"], "unassigned_shards": health["unassigned_shards"]}
        for name, expected in baseline["elasticsearch"].items():
            group = {"status": "failed"}
            report[name] = group
            try:
                description = client.get("/" + name).raise_for_status().json()[name]
                mappings = description["mappings"]
                count = client.get("/" + name + "/_count").raise_for_status().json()["count"]
                payload = client.post("/" + name + "/_search", params={"scroll": "1m"},
                                      json={"size": 100, "sort": ["_doc"], "query": {"match_all": {}}}).raise_for_status().json()
                rows = []
                scroll_id = None
                try:
                    while True:
                        scroll_id = payload.get("_scroll_id", scroll_id)
                        batch = payload["hits"]["hits"]
                        if not batch:
                            break
                        rows.extend({"_id": row["_id"], "_source": row["_source"]} for row in batch)
                        payload = client.post("/_search/scroll", json={"scroll": "1m", "scroll_id": scroll_id}).raise_for_status().json()
                finally:
                    if scroll_id:
                        client.request("DELETE", "/_search/scroll", json={"scroll_id": [scroll_id]}).raise_for_status()
                digest = fingerprint(rows)
                analysis = client.post("/" + name + "/_analyze", json={"analyzer": "ik_max_word", "text": "华东地区销售金额"}).raise_for_status().json()
                sample = max(expected_values.values(), key=lambda row: len(row["value"]))
                search = client.post("/" + name + "/_search", json={"query": {"match": {"value": sample["value"]}}, "size": 10}).raise_for_status().json()
                mapping_matches = mappings == source_mappings[name]
                matched = bool(search["hits"]["hits"])
                group.update(rows=count, expected_rows=expected["rows"], sha256=digest,
                             fingerprint_matches=digest == expected["sha256"], mappings=mappings,
                             mapping_matches=mapping_matches, ik_tokens=len(analysis["tokens"]), value_search_matches=matched,
                             replicas=description["settings"]["index"]["number_of_replicas"])
                group["status"] = "passed" if (count == expected["rows"] and digest == expected["sha256"]
                                                and mapping_matches and analysis["tokens"] and matched) else "failed"
                group["migration_status"] = "passed" if count == expected["rows"] and digest == expected["sha256"] and mapping_matches else "failed"
                if name == os.environ.get("ELASTICSEARCH_VALUE_INDEX", "zg-analytics-value"):
                    group["semantic_values_match"] = {row["_id"]: row["_source"] for row in rows} == expected_values
                    group["expected_semantic_values"] = len(expected_values)
                    if not group["semantic_values_match"]:
                        group.update(status="failed", query_readiness="needs_rebuild_after_json_fix")
            except Exception as error:
                group["error_type"] = type(error).__name__
    return report


def main(baseline, schemas, mappings):
    mysql, identifiers = asyncio.run(mysql_audit(baseline))
    report = {"mysql": mysql}
    try:
        report["milvus"] = milvus_audit(baseline, schemas, identifiers)
    except Exception as error:
        report["milvus"] = {"status": "failed", "error_type": type(error).__name__}
    try:
        report["elasticsearch"] = es_audit(baseline, mappings, identifiers["values"])
    except Exception as error:
        report["elasticsearch"] = {"status": "failed", "error_type": type(error).__name__}
    print("AUDIT_JSON=" + json.dumps(normalized(report), ensure_ascii=False, allow_nan=False))
