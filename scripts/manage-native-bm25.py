"""从已有切片与向量建立原生 BM25 旁路；不读取 PDF 或调用 embedding。"""

import argparse
import hashlib
import json
import os
from pathlib import Path
import struct

from pymilvus import DataType, Function, FunctionType, MilvusClient
import pymilvus


FIELDS = ["chunk_id", "revision_id", "document_id", "content", "title", "parent_title", "item_name",
          "page_start", "page_end", "dense_vector"]


def normalized(value):
    if hasattr(value, "tolist"):
        return normalized(value.tolist())
    if isinstance(value, dict):
        return {str(key): normalized(item) for key, item in sorted(value.items())}
    if isinstance(value, (list, tuple)):
        return [normalized(item) for item in value]
    if isinstance(value, float):
        return struct.pack("!f", value).hex()
    return value


def fingerprint(rows):
    return hashlib.sha256(json.dumps(normalized(sorted(rows, key=lambda row: row["chunk_id"])),
                                    sort_keys=True, ensure_ascii=False).encode()).hexdigest()


def read_rows(client, name):
    iterator = client.query_iterator(collection_name=name, filter="", output_fields=FIELDS,
                                     batch_size=128, consistency_level="Strong", timeout=60)
    rows = []
    try:
        while batch := iterator.next():
            rows.extend(batch)
    finally:
        iterator.close()
    return rows


def build(client, source, target):
    if source == target or client.has_collection(collection_name=target):
        raise ValueError("Target must be a new sibling collection")
    if not client.get_server_version().startswith("2.5.") and not client.get_server_version().startswith("v2.5."):
        raise ValueError("This migration requires the verified Milvus 2.5 server")
    rows = read_rows(client, source)
    if not rows or len({row["chunk_id"] for row in rows}) != len(rows):
        raise ValueError("Source is empty or contains duplicate keys")
    dimensions = len(rows[0]["dense_vector"])
    schema = client.create_schema(auto_id=False, enable_dynamic_field=False)
    for field in client.describe_collection(collection_name=source)["fields"]:
        if field["name"] not in FIELDS:
            raise ValueError("Unexpected source schema")
        schema.add_field(field["name"], DataType(field["type"]),
                         **field.get("params", {}), is_primary=bool(field.get("is_primary")))
    schema.add_field("bm25_text", DataType.VARCHAR, max_length=16384, enable_analyzer=True,
                     analyzer_params={"tokenizer": "jieba", "filter": ["lowercase"]})
    schema.add_field("sparse_vector", DataType.SPARSE_FLOAT_VECTOR)
    schema.add_function(Function(name="knowledge_bm25", function_type=FunctionType.BM25,
                                input_field_names=["bm25_text"], output_field_names=["sparse_vector"]))
    indexes = client.prepare_index_params()
    indexes.add_index(field_name="dense_vector", index_type="HNSW", metric_type="COSINE",
                      params={"M": 16, "efConstruction": 200})
    indexes.add_index(field_name="sparse_vector", index_type="SPARSE_INVERTED_INDEX", metric_type="BM25",
                      params={"inverted_index_algo": "DAAT_MAXSCORE", "bm25_k1": 1.2, "bm25_b": 0.75})
    client.create_collection(collection_name=target, schema=schema, index_params=indexes,
                             consistency_level="Strong", timeout=60)
    for offset in range(0, len(rows), 100):
        payload = [{**row, "bm25_text": "\n".join(row.get(key) or "" for key in
                    ("title", "parent_title", "item_name", "content"))} for row in rows[offset:offset + 100]]
        if any(len(row["dense_vector"]) != dimensions or len(row["bm25_text"].encode()) > 16384 for row in payload):
            raise ValueError("Invalid source row; target retained for inspection")
        client.insert(collection_name=target, data=payload, timeout=60)
    client.flush(collection_name=target, timeout=60)
    client.load_collection(collection_name=target, timeout=120)
    result = check(client, source, target)
    result["dimensions"] = dimensions
    return result


def check(client, source, target):
    expected = read_rows(client, source)
    actual = read_rows(client, target)
    if fingerprint(expected) != fingerprint(actual):
        raise ValueError("Sibling fields or vectors differ from source")
    description = client.describe_collection(collection_name=target)
    indexes = [client.describe_index(collection_name=target, index_name=name)
               for name in client.list_indexes(collection_name=target)]
    functions = description.get("functions", [])
    if not functions or not any(index.get("metric_type") == "BM25" for index in indexes):
        raise ValueError("BM25 function or index missing")
    return {"source": source, "target": target, "rows": len(actual), "source_payload_sha256": fingerprint(expected),
            "all_source_fields_and_vectors_match": True, "server": client.get_server_version(),
            "sdk": pymilvus.__version__, "functions": functions, "indexes": indexes,
            "source_modified": False, "embedding_calls": 0}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("operation", choices=["build", "check"])
    parser.add_argument("--uri", default=os.environ.get("MILVUS_URI"))
    parser.add_argument("--source", default="zg_knowledge_chunks_v2")
    parser.add_argument("--target", required=True)
    parser.add_argument("--output", type=Path, required=True)
    parser.add_argument("--execute", action="store_true")
    args = parser.parse_args()
    if not args.uri or (args.operation == "build" and not args.execute):
        parser.error("An explicit URI and --execute for build are required")
    client = MilvusClient(uri=args.uri, timeout=30)
    try:
        result = build(client, args.source, args.target) if args.operation == "build" else check(client, args.source, args.target)
        args.output.write_text(json.dumps(result, ensure_ascii=False, indent=2, default=str) + "\n", encoding="utf-8")
        print(json.dumps({key: result[key] for key in ("source", "target", "rows", "all_source_fields_and_vectors_match", "server", "sdk")}))
    finally:
        client.close()


if __name__ == "__main__":
    main()
