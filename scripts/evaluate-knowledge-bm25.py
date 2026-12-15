"""在独立 Milvus 集合中构建客户端 BM25 稀疏向量并与 dense-only 双读对照。"""

import argparse
import asyncio
from collections import Counter
import hashlib
import importlib.util
import json
import math
import os
from pathlib import Path
import re
import time
import unicodedata

os.environ["LANGSMITH_TRACING"] = "false"
os.environ["LANGCHAIN_TRACING_V2"] = "false"

from pymilvus import AnnSearchRequest, DataType, MilvusClient, RRFRanker

from zhanggui.analytics.providers import SiliconFlowEmbeddings
from zhanggui.core.async_io import blocking_io
from zhanggui.core.config import load_settings
from zhanggui.core.database import create_database_engine, create_session_factory
from zhanggui.knowledge.capability import KnowledgeExecutor
from zhanggui.knowledge.scope import resolve_scope, semantic_query


def read(path):
    return json.loads(path.read_text(encoding="utf-8"))


def digest(value):
    return hashlib.sha256(json.dumps(value, ensure_ascii=False, sort_keys=True).encode()).hexdigest()


def load_calibration_tools():
    spec = importlib.util.spec_from_file_location("knowledge_calibration", Path(__file__).with_name("prepare-knowledge-calibration.py"))
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def tokenize(text):
    value = unicodedata.normalize("NFKC", str(text)).casefold()
    tokens = []
    for match in re.finditer(r"[a-z0-9]+(?:[-_./][a-z0-9]+)*|[\u3400-\u9fff]+", value):
        term = match.group(0)
        if "\u3400" <= term[0] <= "\u9fff":
            tokens.extend(term[index:index + 2] for index in range(len(term) - 1))
            if len(term) == 1:
                tokens.append(term)
        else:
            tokens.append(term)
            tokens.extend(part for part in re.split(r"[-_./]", term) if part and part != term)
    return tokens


def make_bm25_vectors(documents, *, k1=1.2, b=0.75):
    token_rows = [tokenize(row["text"]) for row in documents]
    document_frequency = Counter(token for row in token_rows for token in set(row))
    vocabulary = {token: index for index, token in enumerate(sorted(document_frequency))}
    count = len(token_rows)
    average_length = sum(map(len, token_rows)) / max(count, 1)
    idf = {token: math.log1p((count - frequency + 0.5) / (frequency + 0.5))
           for token, frequency in document_frequency.items()}
    vectors = []
    for tokens in token_rows:
        frequencies = Counter(tokens)
        length_norm = k1 * (1 - b + b * len(tokens) / max(average_length, 1))
        vectors.append({vocabulary[token]: float(idf[token] * frequency * (k1 + 1) /
                         (frequency + length_norm)) for token, frequency in frequencies.items()})
    return vectors, vocabulary, {"documents": count, "vocabulary_terms": len(vocabulary),
        "average_token_length": round(average_length, 3), "k1": k1, "b": b,
        "tokenizer": "unicode_latin_tokens_chinese_bigrams_v1"}


def query_vector(query, vocabulary):
    counts = Counter(tokenize(query))
    return {vocabulary[token]: 1.0 for token in counts if token in vocabulary}


def evidence_metrics(ids, case):
    evidence = {(row["document_id"], row["revision_id"], row["chunk_id"]) for row in case["evidence"]}
    positions = {(row["document_id"], row["revision_id"], row["chunk_id"]): index
                 for index, row in enumerate(ids, 1)}
    hits = evidence & positions.keys()
    return {"evidence_chunks": len(evidence), "hit_chunks": len(hits),
        "all_evidence_hit": evidence <= positions.keys(),
        "hit_assertions": sum(any((item["document_id"], item["revision_id"], item["chunk_id"]) == key
                                   for key in hits) for item in case["evidence"]),
        "assertions": len(case["evidence"]),
        "mrr": max((1 / positions[key] for key in hits), default=0.0),
        "ranks": {key[2]: positions[key] for key in hits},
        "missing_chunk_ids": sorted(key[2] for key in evidence - positions.keys())}


def schema_for(client, dimensions):
    schema = client.create_schema(auto_id=False, enable_dynamic_field=False)
    schema.add_field("chunk_id", DataType.VARCHAR, is_primary=True, max_length=64)
    schema.add_field("revision_id", DataType.VARCHAR, max_length=64)
    schema.add_field("document_id", DataType.VARCHAR, max_length=64)
    schema.add_field("content", DataType.VARCHAR, max_length=8192)
    schema.add_field("title", DataType.VARCHAR, max_length=2048)
    schema.add_field("parent_title", DataType.VARCHAR, max_length=2048)
    schema.add_field("item_name", DataType.VARCHAR, max_length=2048)
    schema.add_field("page_start", DataType.INT64)
    schema.add_field("page_end", DataType.INT64)
    schema.add_field("dense_vector", DataType.FLOAT_VECTOR, dim=dimensions)
    schema.add_field("sparse_vector", DataType.SPARSE_FLOAT_VECTOR)
    return schema


def add_indexes(client, name, sparse_only=False):
    indexes = client.prepare_index_params()
    if not sparse_only:
        indexes.add_index(field_name="dense_vector", index_name="dense_cosine",
                          index_type="AUTOINDEX", metric_type="COSINE")
    indexes.add_index(field_name="sparse_vector", index_name="bm25_sparse_ip",
                      index_type="SPARSE_INVERTED_INDEX", metric_type="IP",
                      params={"drop_ratio_build": 0.0})
    client.create_index(collection_name=name, index_params=indexes)


def check_corpus(client, source_collection, corpus):
    for document in corpus["documents"]:
        expected = [row for row in corpus["chunks"] if row["revision_id"] == document["revision_id"]]
        iterator = client.query_iterator(collection_name=source_collection,
            filter="revision_id == " + json.dumps(document["revision_id"]), batch_size=100,
            output_fields=["chunk_id", "document_id", "revision_id", "content", "title", "parent_title",
                           "item_name", "page_start", "page_end"], consistency_level="Strong", timeout=30)
        actual = []
        try:
            while batch := iterator.next():
                actual.extend(batch)
        finally:
            iterator.close()
        projected = [{key: row[key] for key in expected[0]} for row in actual]
        if digest(sorted(projected, key=lambda row: row["chunk_id"])) != digest(sorted(expected, key=lambda row: row["chunk_id"])):
            raise ValueError("发布集合的冻结切片内容已改变")


def read_entities(client, source_collection, revisions):
    iterator = client.query_iterator(collection_name=source_collection,
        filter="revision_id in " + json.dumps(revisions), batch_size=100,
        output_fields=["chunk_id", "document_id", "revision_id", "content", "title", "parent_title",
                       "item_name", "page_start", "page_end", "dense_vector"],
        consistency_level="Strong", timeout=30)
    rows = []
    try:
        while batch := iterator.next():
            rows.extend(batch)
    finally:
        iterator.close()
    return rows


def create_rollback_probe(client, prefix):
    name = prefix + "_rollback_probe"
    if client.has_collection(collection_name=name):
        raise ValueError("回滚探针集合已存在，拒绝覆盖")
    try:
        schema = client.create_schema(auto_id=False, enable_dynamic_field=False)
        schema.add_field("chunk_id", DataType.VARCHAR, is_primary=True, max_length=64)
        schema.add_field("sparse_vector", DataType.SPARSE_FLOAT_VECTOR)
        client.create_collection(collection_name=name, schema=schema)
        indexes = client.prepare_index_params()
        indexes.add_index(field_name="sparse_vector", index_type="SPARSE_INVERTED_INDEX", metric_type="IP")
        client.create_index(collection_name=name, index_params=indexes)
        client.insert(collection_name=name, data=[{"chunk_id": "rollback-probe", "sparse_vector": {1: 1.0}}])
        raise RuntimeError("simulated_failure_after_sparse_index_and_insert")
    except Exception as error:
        if str(error) != "simulated_failure_after_sparse_index_and_insert":
            if client.has_collection(collection_name=name):
                client.drop_collection(collection_name=name)
            raise
        if client.has_collection(collection_name=name):
            client.drop_collection(collection_name=name)
    exists = client.has_collection(collection_name=name)
    if exists:
        raise RuntimeError("故障回滚未删除探针集合")
    return {"failure_injected_after_index_and_insert": True, "collection_removed": True}


def search(client, collection, vector, revisions, *, kind, limit):
    expr = "revision_id in " + json.dumps(revisions)
    fields = ["chunk_id", "document_id", "revision_id"]
    if kind == "dense":
        hits = client.search(collection_name=collection, data=[vector], anns_field="dense_vector", limit=limit,
            filter=expr, output_fields=fields, search_params={"metric_type": "COSINE"}, timeout=45)[0]
    elif kind == "sparse":
        hits = client.search(collection_name=collection, data=[vector], anns_field="sparse_vector", limit=limit,
            filter=expr, output_fields=fields, search_params={"metric_type": "IP"}, timeout=45)[0]
    else:
        requests = [
            AnnSearchRequest(data=[vector[0]], anns_field="dense_vector", param={"metric_type": "COSINE"},
                             expr=expr, limit=limit),
            AnnSearchRequest(data=[vector[1]], anns_field="sparse_vector", param={"metric_type": "IP"},
                             expr=expr, limit=limit),
        ]
        hits = client.hybrid_search(collection_name=collection, reqs=requests,
            ranker=RRFRanker(k=60), limit=limit,
            output_fields=fields, timeout=45)[0]
    return [{"chunk_id": str(hit["entity"].get("chunk_id") or hit.get("id")),
             "document_id": str((hit.get("entity") or {}).get("document_id") or ""),
             "revision_id": str((hit.get("entity") or {}).get("revision_id") or ""),
             "score": float(hit.get("distance") or 0)} for hit in hits]


async def run(args):
    dataset, reviews, corpus, gate, baseline = (read(path) for path in
        (args.dataset, args.reviews, args.corpus, args.gate, args.baseline))
    tools = load_calibration_tools()
    review_summary = tools.review_summary(dataset, reviews)
    if not review_summary["human_gold_ready"] or dataset["dataset_hash"] != gate["dataset_hash"]:
        raise ValueError("人工金标未完整签核或 gate 题集指纹不符")
    decision = baseline.get("bm25_gate", {})
    if decision.get("decision") != "go_isolated_bm25_experiment" or not decision.get("create_experiment_collection"):
        raise ValueError("dense 漏召回门槛未达到，不创建实验集合")
    if baseline.get("dataset_hash") != dataset["dataset_hash"] or not baseline.get("catalog_unchanged"):
        raise ValueError("dense 基线题集或目录指纹不符")
    if args.output.exists():
        raise ValueError("实验报告已存在，选择新输出路径")

    settings = load_settings()
    engine = create_database_engine(settings)
    sessions = create_session_factory(engine)
    executor = KnowledgeExecutor(settings, sessions)
    client = MilvusClient(uri=settings.milvus_uri, timeout=45)
    collection = "zg_kcal_bm25_" + dataset["dataset_hash"][:8]
    created = False
    args.output.parent.mkdir(parents=True, exist_ok=True)
    report = {"version": "knowledge-bm25-experiment.v1", "dataset_hash": dataset["dataset_hash"],
        "corpus_hash": corpus["snapshot_hash"], "source_collection": settings.knowledge_ingest_collection,
        "experiment_collection": collection, "milvus_version": client.get_server_version(),
        "human_review": review_summary, "dense_gate": decision, "production_enablement": False,
        "source_collection_modified": False, "searches": [], "errors": []}
    try:
        revisions = sorted({row["revision_id"] for row in corpus["documents"]})
        await blocking_io(check_corpus, client, settings.knowledge_ingest_collection, corpus)
        live_catalog = await executor.catalog()
        live_pairs = {(row["document_id"], row["revision_id"]) for row in live_catalog}
        if any((row["id"], row["revision_id"]) not in live_pairs for row in corpus["documents"]):
            raise ValueError("人工标注资料已离开当前发布目录")
        rows = await blocking_io(read_entities, client, settings.knowledge_ingest_collection, revisions)
        if len(rows) != len(corpus["chunks"]) or len({row["chunk_id"] for row in rows}) != len(rows):
            raise ValueError("发布切片计数或主键不一致")
        rows.sort(key=lambda row: (row["revision_id"], row["chunk_id"]))
        documents = [{**row, "text": "\n".join((row.get("title") or "", row.get("parent_title") or "",
                       row.get("item_name") or "", row["content"]))} for row in rows]
        sparse_vectors, vocabulary, tokenizer = make_bm25_vectors(documents)
        dimensions = len(rows[0]["dense_vector"])
        if any(len(row["dense_vector"]) != dimensions for row in rows):
            raise ValueError("Dense 向量维度不一致")
        if client.has_collection(collection_name=collection):
            raise ValueError("同题集实验集合已存在，拒绝覆盖或误删历史实验")
        client.create_collection(collection_name=collection, schema=schema_for(client, dimensions))
        created = True
        add_indexes(client, collection)
        report["tokenizer"] = tokenizer
        report["tokenizer_vocab_fingerprint"] = digest(vocabulary)
        report["indexed_rows"] = len(rows)
        report["rollback_probe"] = await blocking_io(create_rollback_probe, client, collection)
        payload = []
        for row, sparse in zip(rows, sparse_vectors, strict=True):
            payload.append({key: row.get(key) for key in ("chunk_id", "revision_id", "document_id", "content",
                "title", "parent_title", "item_name", "page_start", "page_end", "dense_vector")})
            payload[-1]["sparse_vector"] = sparse
        for offset in range(0, len(payload), 100):
            client.insert(collection_name=collection, data=payload[offset:offset + 100])
        client.flush(collection_name=collection)
        client.load_collection(collection_name=collection)
        indexed_count = client.get_collection_stats(collection_name=collection).get("row_count")
        if int(indexed_count or 0) != len(payload):
            raise ValueError("实验集合回读条数不一致")

        cases = [case for case in dataset["cases"] if case["evidence"]]
        queries = [semantic_query(case["question"], resolve_scope(case["question"], live_catalog)) for case in cases]
        embedding = SiliconFlowEmbeddings(settings.model_copy(update={"embedding_model": settings.knowledge_embedding_model}))
        vectors = await embedding.embed(queries)
        if len(vectors) != len(cases):
            raise ValueError("查询向量数量不一致")
        for case, query, vector in zip(cases, queries, vectors, strict=True):
            scope = resolve_scope(case["question"], live_catalog)
            if scope.status != case["expected_scope"]:
                raise ValueError("真实发布目录范围解析与人工标注不一致")
            row = {"id": case["id"], "category": case["category"], "repetitions": []}
            q_sparse = query_vector(query, vocabulary)
            for repeat in range(2):
                started = time.perf_counter()
                dense_hits = await blocking_io(search, client, collection, vector, scope.revision_ids,
                    kind="dense", limit=settings.knowledge_candidate_k)
                dense_ms = round((time.perf_counter() - started) * 1000, 2)
                started = time.perf_counter()
                sparse_hits = await blocking_io(search, client, collection, q_sparse, scope.revision_ids,
                    kind="sparse", limit=settings.knowledge_candidate_k)
                sparse_ms = round((time.perf_counter() - started) * 1000, 2)
                started = time.perf_counter()
                hybrid_hits = await blocking_io(search, client, collection, (vector, q_sparse), scope.revision_ids,
                    kind="hybrid", limit=settings.knowledge_candidate_k)
                hybrid_ms = round((time.perf_counter() - started) * 1000, 2)
                allowed = {(document["document_id"], document["revision_id"]) for document in scope.documents}
                if any((item["document_id"], item["revision_id"]) not in allowed
                       for item in dense_hits + sparse_hits + hybrid_hits):
                    raise ValueError("双读结果越出题目资料范围")
                row["repetitions"].append({"repeat": repeat + 1,
                    "dense": evidence_metrics(dense_hits, case), "sparse": evidence_metrics(sparse_hits, case),
                    "hybrid": evidence_metrics(hybrid_hits, case),
                    "dense_top5": evidence_metrics(dense_hits[:5], case),
                    "sparse_top5": evidence_metrics(sparse_hits[:5], case),
                    "hybrid_top5": evidence_metrics(hybrid_hits[:5], case),
                    "timing_ms": {"dense": dense_ms, "sparse": sparse_ms, "hybrid": hybrid_ms},
                    "dense_ids": [item["chunk_id"] for item in dense_hits],
                    "sparse_ids": [item["chunk_id"] for item in sparse_hits],
                    "hybrid_ids": [item["chunk_id"] for item in hybrid_hits]})
            report["searches"].append(row)
            temporary = args.output.with_suffix(".tmp")
            temporary.write_text(json.dumps(report, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
            temporary.replace(args.output)
            print(json.dumps({"case": case["id"], "repetitions": len(row["repetitions"]),
                              "hybrid_evidence": [item["hybrid"]["hit_chunks"] for item in row["repetitions"]]}), flush=True)

        await blocking_io(check_corpus, client, settings.knowledge_ingest_collection, corpus)
        report["catalog_unchanged"] = live_catalog == await executor.catalog()
        report["source_collection_unchanged"] = True
        if not report["catalog_unchanged"]:
            raise ValueError("实验期间发布目录发生变化")
        dense_pass = sum(all(item["dense"]["all_evidence_hit"] for item in row["repetitions"])
                         for row in report["searches"])
        sparse_pass = sum(all(item["sparse"]["all_evidence_hit"] for item in row["repetitions"])
                          for row in report["searches"])
        hybrid_pass = sum(all(item["hybrid"]["all_evidence_hit"] for item in row["repetitions"])
                          for row in report["searches"])
        hybrid_new = sum(any(not item["dense"]["all_evidence_hit"] and item["hybrid"]["all_evidence_hit"]
                             for item in row["repetitions"]) for row in report["searches"])
        report["summary"] = {"positive_cases": len(report["searches"]), "dense_stable_all_evidence": dense_pass,
            "sparse_stable_all_evidence": sparse_pass, "hybrid_stable_all_evidence": hybrid_pass,
            "hybrid_recovered_dense_miss_cases": hybrid_new,
            "hybrid_stable_mrr": round(sum(min(item["hybrid"]["mrr"] for item in row["repetitions"])
                for row in report["searches"]) / max(1, len(report["searches"])), 4),
            "result": "hybrid_recovery_observed" if hybrid_new else "no_stable_hybrid_recovery"}
        report["complete"] = True
        report["experiment_collection_retained"] = True
        temporary = args.output.with_suffix(".tmp")
        temporary.write_text(json.dumps(report, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
        temporary.replace(args.output)
        return report["summary"]
    except BaseException as error:
        report["errors"].append(type(error).__name__)
        if created:
            try:
                if client.has_collection(collection_name=collection):
                    client.drop_collection(collection_name=collection)
                report["failure_rollback"] = "experiment_collection_dropped"
            except BaseException as rollback_error:
                report["failure_rollback"] = "failed"
                report["errors"].append("rollback_" + type(rollback_error).__name__)
        report["complete"] = False
        report["experiment_collection_retained"] = (
            None if report.get("failure_rollback") == "failed" else False
        )
        temporary = args.output.with_suffix(".failed.tmp")
        temporary.write_text(json.dumps(report, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
        temporary.replace(args.output.with_suffix(".failed.json"))
        raise
    finally:
        client.close()
        if engine is not None:
            await engine.dispose()


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    for name in ("dataset", "reviews", "corpus", "gate", "baseline", "output"):
        parser.add_argument("--" + name, type=Path, required=True)
    parser.add_argument("--execute", action="store_true")
    args = parser.parse_args()
    if not args.execute:
        parser.error("真实 Milvus 写入/Embedding 及查询需要 --execute")
    print(json.dumps(asyncio.run(run(args)), ensure_ascii=False))
