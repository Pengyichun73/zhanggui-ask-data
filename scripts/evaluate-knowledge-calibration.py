"""按人工冻结题集只读测 dense 召回与四组候选重排，先判断是否需要 BM25 实验。"""

import argparse
import asyncio
import hashlib
import importlib.util
import json
import os
from pathlib import Path
import random
import time
from unittest.mock import patch

os.environ["LANGSMITH_TRACING"] = "false"
os.environ["LANGCHAIN_TRACING_V2"] = "false"

from pymilvus import MilvusClient

from zhanggui.core.async_io import blocking_io
from zhanggui.core.config import load_settings
from zhanggui.core.database import create_database_engine, create_session_factory
from zhanggui.core.errors import PlatformError
from zhanggui.knowledge.capability import KnowledgeExecutor, _truncate_context
from zhanggui.knowledge.repository import KnowledgeVectorStore
from zhanggui.knowledge.retrieval import fuse_candidates, lexical_rank
from zhanggui.knowledge.scope import evidence_targets_in_scope, resolve_scope, semantic_query


def read(path):
    return json.loads(path.read_text(encoding="utf-8"))


def digest(value):
    return hashlib.sha256(json.dumps(value, ensure_ascii=False, sort_keys=True).encode()).hexdigest()


def save(path, report):
    temporary = path.with_suffix(".tmp")
    temporary.write_text(json.dumps(report, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    temporary.replace(path)


def calibration_tools():
    spec = importlib.util.spec_from_file_location("knowledge_calibration", Path(__file__).with_name("prepare-knowledge-calibration.py"))
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def measure(chunks, evidence):
    references = {(row["document_id"], row["revision_id"], row["chunk_id"]) for row in evidence}
    ranks = {(chunk.document_id, chunk.revision_id, chunk.chunk_id): index for index, chunk in reversed(list(enumerate(chunks, 1)))}
    hit = references & ranks.keys()
    supported = sum(any((chunk.document_id, chunk.revision_id, chunk.chunk_id) ==
                        (row["document_id"], row["revision_id"], row["chunk_id"]) and row["quote"] in chunk.content
                        for chunk in chunks) for row in evidence)
    return {"reference_chunks": len(references), "hit_chunks": len(hit), "all_reference_chunks": references <= ranks.keys(),
            "missing_chunks": sorted(key[2] for key in references - ranks.keys()),
            "first_reference_reciprocal_rank": max((1 / ranks[key] for key in hit), default=0),
            "supported_assertions": supported, "reference_assertions": len(evidence)}


def decide(report, gate):
    positives = [row for row in report["cases"] if row["has_evidence"]]
    errors = [row["id"] for row in report["cases"] if row.get("error") or not row["scope_match"]]
    if errors or any(len(row["dense"]) != gate["dense_repetitions"] for row in positives):
        return {"decision": "blocked_incomplete_evaluation", "errors": errors, "create_experiment_collection": False}
    missed = [row for row in positives if all(not sample["raw"]["all_reference_chunks"] for sample in row["dense"])]
    stable_missing = set()
    for row in missed:
        stable_missing.update(set.intersection(*(set(sample["raw"]["missing_chunks"]) for sample in row["dense"])))
    exact = [row for row in missed if row["category"] in gate["exact_term_categories"]]
    fraction = len(missed) / len(positives) if positives else 0
    proceed = (len(missed) >= gate["minimum_stable_missed_cases"] and
               fraction >= gate["minimum_stable_missed_case_fraction"] and
               len(stable_missing) >= gate["minimum_distinct_missed_chunks"] and
               len(exact) >= gate["minimum_exact_term_missed_cases"])
    score_gate_drops = [row["id"] for row in positives if any(
        sample["raw"]["all_reference_chunks"] and not sample["admitted"]["all_reference_chunks"] for sample in row["dense"])]
    return {"decision": "go_isolated_bm25_experiment" if proceed else "no_go_keep_dense",
            "positive_cases": len(positives), "stable_missed_cases": [row["id"] for row in missed],
            "stable_missed_case_fraction": fraction, "distinct_stable_missed_chunks": len(stable_missing),
            "exact_term_missed_cases": len(exact), "score_gate_drops": score_gate_drops,
            "create_experiment_collection": proceed,
            "production_enablement": False}


def verify_corpus(settings, corpus):
    client = MilvusClient(uri=settings.milvus_uri, timeout=30)
    try:
        for document in corpus["documents"]:
            expected = [row for row in corpus["chunks"] if row["revision_id"] == document["revision_id"]]
            iterator = client.query_iterator(collection_name=settings.knowledge_ingest_collection,
                filter="revision_id == " + json.dumps(document["revision_id"]), batch_size=100,
                output_fields=sorted(expected[0]), consistency_level="Strong", timeout=30)
            actual = []
            try:
                while batch := iterator.next():
                    actual.extend(batch)
            finally:
                iterator.close()
            if digest(sorted(actual, key=lambda row: row["chunk_id"])) != digest(sorted(expected, key=lambda row: row["chunk_id"])):
                raise ValueError("冻结切片与当前 Milvus 内容不一致")
        return {"milvus_version": client.get_server_version(), "verified_chunks": len(corpus["chunks"])}
    finally:
        client.close()


class ObservedExecutor(KnowledgeExecutor):
    async def _rerank(self, query, chunks, **kwargs):
        self.observed = list(chunks)
        return chunks[:self._settings.knowledge_top_k]


async def evaluate(args):
    dataset, reviews, corpus, gate = (read(path) for path in (args.dataset, args.reviews, args.corpus, args.gate))
    tools = calibration_tools()
    summary = tools.review_summary(dataset, reviews)
    if not summary["human_gold_ready"] or gate["dataset_hash"] != dataset["dataset_hash"]:
        raise ValueError("人工签核或门槛题集指纹不匹配")
    if not tools.check_scope(dataset, corpus)["all_passed"]:
        raise ValueError("冻结目录范围校验失败")
    if args.output.exists():
        raise ValueError("报告已存在，请选择新路径保留原始实验")
    args.output.parent.mkdir(parents=True, exist_ok=True)
    settings = load_settings().model_copy(update={"knowledge_hybrid_retrieval_enabled": False,
        "knowledge_rerank_budget_enabled": False, "knowledge_embedding_cache_ttl_seconds": 0})
    engine = create_database_engine(settings)
    sessions = create_session_factory(engine)
    observer = ObservedExecutor(settings, sessions)
    report = {"version": "knowledge-calibration-runtime.v1", "dataset_hash": dataset["dataset_hash"],
        "review_hash": digest(reviews), "gate": gate, "human_review": summary, "cases": [],
        "settings": {key: getattr(settings, key) for key in ("knowledge_candidate_k", "knowledge_top_k",
            "knowledge_min_score", "knowledge_min_chunk_chars", "knowledge_embedding_model", "rerank_model",
            "knowledge_rerank_max_windows", "knowledge_rerank_windows_per_chunk", "knowledge_rerank_timeout_seconds")},
        "generation_called": False, "production_enablement": False, "collection_written": False}
    try:
        report["corpus_before"] = await blocking_io(verify_corpus, settings, corpus)
        catalog = await observer.catalog()
        report["catalog_hash"] = digest(catalog)
        report["catalog_documents"] = len(catalog)
        current = {(row["document_id"], row["revision_id"]) for row in catalog}
        if any((row["id"], row["revision_id"]) not in current for row in corpus["documents"]):
            raise ValueError("资料已不在当前发布范围")
        original_search = KnowledgeVectorStore.search
        for case in dataset["cases"]:
            scope = resolve_scope(case["question"], catalog)
            expected = {(row["document_id"], row["revision_id"]) for row in case["allowed_documents"]}
            actual = {(row["document_id"], row["revision_id"]) for row in scope.documents}
            row = {"id": case["id"], "category": case["category"], "has_evidence": bool(case["evidence"]),
                "scope": scope.status, "scope_match": scope.status == case["expected_scope"] and
                (scope.status != "specific" or actual == expected), "dense": [], "profiles": []}
            report["cases"].append(row)
            if not row["scope_match"]:
                save(args.output, report)
                continue
            if not case["evidence"]:
                row["boundary_scope_only"] = True
                save(args.output, report)
                continue
            try:
                frozen_candidates = None
                for repeat in range(gate["dense_repetitions"]):
                    raw = []
                    def observed_search(store, *values, **filters):
                        result = original_search(store, *values, **filters)
                        raw.extend(result)
                        return result
                    observer.observed = []
                    started = time.perf_counter()
                    with patch.object(KnowledgeVectorStore, "search", observed_search):
                        await observer.retrieve(case["question"], catalog=catalog)
                    candidates = observer.observed
                    if candidates and not evidence_targets_in_scope(candidates, scope.documents):
                        raise ValueError("候选资料越出已确认范围或为空")
                    row["dense"].append({"repeat": repeat + 1, "elapsed_ms": round((time.perf_counter() - started) * 1000, 2),
                        "raw": measure(raw, case["evidence"]), "admitted": measure(candidates, case["evidence"]),
                        "raw_ids": [chunk.chunk_id for chunk in raw], "admitted_ids": [chunk.chunk_id for chunk in candidates]})
                    if frozen_candidates is None:
                        frozen_candidates = list(candidates)
                if args.rerank:
                    profiles = [(False, False), (False, True), (True, False), (True, True)]
                    random.Random(case["id"]).shuffle(profiles)
                    search_query = semantic_query(case["question"], scope)
                    for lexical, budget in profiles:
                        configured = settings.model_copy(update={"knowledge_rerank_budget_enabled": budget})
                        executor = KnowledgeExecutor(configured, sessions)
                        candidates = list(frozen_candidates)
                        fused = False
                        if lexical and 0 < len(scope.revision_ids) <= 4:
                            ranked = lexical_rank(search_query, candidates)
                            if ranked:
                                candidates = fuse_candidates(candidates, ranked, settings.knowledge_candidate_k)
                                fused = True
                        started = time.perf_counter()
                        selected = await executor._rerank(search_query, candidates, retrieval_order=fused)
                        context = _truncate_context(selected, settings.knowledge_max_context_chars)
                        if context and not evidence_targets_in_scope(context, scope.documents):
                            raise ValueError("重排结果越出资料范围")
                        row["profiles"].append({"lexical": lexical, "budget": budget, "fused": fused,
                            "elapsed_ms": round((time.perf_counter() - started) * 1000, 2),
                            "selected": measure(selected, case["evidence"]), "context": measure(context, case["evidence"]),
                            "selected_ids": [chunk.chunk_id for chunk in selected]})
            except (PlatformError, ValueError) as error:
                row["error"] = error.code if isinstance(error, PlatformError) else "EVALUATION_INVARIANT_FAILED"
            save(args.output, report)
            print(json.dumps({"case": case["id"], "dense_repeats": len(row["dense"]), "error": row.get("error")}), flush=True)
        report["corpus_after"] = await blocking_io(verify_corpus, settings, corpus)
        report["catalog_unchanged"] = catalog == await observer.catalog()
        if not report["catalog_unchanged"]:
            raise ValueError("实验期间发布目录变化")
        report["bm25_gate"] = decide(report, gate)
        save(args.output, report)
        return report["bm25_gate"]
    finally:
        if engine is not None:
            await engine.dispose()


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    for name in ("dataset", "reviews", "corpus", "gate", "output"):
        parser.add_argument("--" + name, type=Path, required=True)
    parser.add_argument("--execute", action="store_true")
    parser.add_argument("--rerank", action="store_true", help="在冻结 dense 候选上追加四种生产重排配置")
    arguments = parser.parse_args()
    if not arguments.execute:
        parser.error("真实 embedding/向量/重排调用需要 --execute")
    print(json.dumps(asyncio.run(evaluate(arguments)), ensure_ascii=False))
