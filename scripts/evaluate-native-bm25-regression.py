"""对人工签核题集只读比较生产 dense、原生 BM25 和候选并集，不创建集合。"""

import argparse
import asyncio
import importlib.util
import hashlib
import json
import os
from pathlib import Path
import random
import time

os.environ["LANGSMITH_TRACING"] = "false"
os.environ["LANGCHAIN_TRACING_V2"] = "false"

from zhanggui.core.async_io import blocking_io
from zhanggui.core.config import load_settings
from zhanggui.core.database import create_database_engine, create_session_factory
from zhanggui.knowledge.capability import KnowledgeExecutor, multi_goal_answer_guidance
from zhanggui.knowledge.repository import KnowledgeVectorStore
from zhanggui.knowledge.retrieval import fuse_candidate_union
from zhanggui.knowledge.scope import evidence_in_scope, resolve_scope, semantic_query


def load_tools():
    spec = importlib.util.spec_from_file_location("calibration_runtime", Path(__file__).with_name("evaluate-knowledge-calibration.py"))
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def save(path, report):
    temporary = path.with_suffix(".tmp")
    temporary.write_text(json.dumps(report, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    temporary.replace(path)


async def evaluate(args):
    tools = load_tools()
    dataset, reviews, corpus = (tools.read(path) for path in (args.dataset, args.reviews, args.corpus))
    review = tools.calibration_tools()
    if not review.review_summary(dataset, reviews)["human_gold_ready"] or not review.check_scope(dataset, corpus)["all_passed"]:
        raise ValueError("人工签核或题集/切片指纹不匹配")
    if args.output.exists():
        raise ValueError("报告已存在，拒绝覆盖")
    args.output.parent.mkdir(parents=True, exist_ok=True)
    settings = load_settings()
    engine = create_database_engine(settings)
    sessions = create_session_factory(engine)
    executor = KnowledgeExecutor(settings, sessions)
    store = KnowledgeVectorStore(settings, ingestion=True)
    report = {"version": "native-bm25-regression.v1", "dataset_hash": dataset["dataset_hash"],
              "source_collection": settings.knowledge_ingest_collection, "sparse_collection": settings.knowledge_native_bm25_collection,
              "collection_written": False, "pdf_accessed": False, "cases": [], "complete": False}
    import zhanggui.knowledge.capability as capability_module
    report["executor_source_sha256"] = hashlib.sha256(Path(capability_module.__file__).read_bytes()).hexdigest()
    package = Path(capability_module.__file__).parent
    report["retrieval_source_sha256"] = {name: hashlib.sha256((package / name).read_bytes()).hexdigest()
                                        for name in ("capability.py", "scope.py", "retrieval.py", "prompts.py")}
    report["answer_timeout_seconds"] = args.answer_timeout_seconds
    try:
        report["corpus_before"] = await blocking_io(tools.verify_corpus, settings, corpus)
        catalog = await executor.catalog()
        cases = list(dataset["cases"])
        random.Random(20261216).shuffle(cases)
        for case in cases:
            scope = resolve_scope(case["question"], catalog)
            expected = {(row["document_id"], row["revision_id"]) for row in case["allowed_documents"]}
            actual = {(row["document_id"], row["revision_id"]) for row in scope.documents}
            row = {"id": case["id"], "scope": scope.status, "scope_match": scope.status == case["expected_scope"]
                   and (scope.status != "specific" or actual == expected), "samples": []}
            report["cases"].append(row)
            if not row["scope_match"]:
                save(args.output, report)
                continue
            if not case["evidence"]:
                row["boundary_scope_only"] = True
                save(args.output, report)
                continue
            query = semantic_query(case["question"], scope)
            started = time.perf_counter()
            vector = await executor._embed(query)
            row["embedding_ms"] = round((time.perf_counter() - started) * 1000, 2)
            for repeat in range(args.repeats):
                rankings = {}
                timings = {}
                modes = ["dense", "sparse"]
                random.Random(case["id"] + str(repeat)).shuffle(modes)
                for mode in modes:
                    started = time.perf_counter()
                    if mode == "dense":
                        chunks = await blocking_io(store.search, vector, revision_ids=scope.revision_ids, limit=settings.knowledge_candidate_k)
                    else:
                        chunks = await blocking_io(store.search_bm25, query, revision_ids=scope.revision_ids, limit=settings.knowledge_candidate_k)
                    timings[mode] = round((time.perf_counter() - started) * 1000, 2)
                    if chunks and not evidence_in_scope(chunks, scope.documents):
                        raise ValueError("检索越出人工确认资料范围")
                    rankings[mode] = [chunk for chunk in chunks if len(chunk.content) >= settings.knowledge_min_chunk_chars
                                      and (mode == "sparse" or chunk.score >= settings.knowledge_min_score)]
                rankings["hybrid"] = fuse_candidate_union(rankings["dense"], rankings["sparse"],
                    limit=settings.knowledge_candidate_k + settings.knowledge_hybrid_sparse_additions,
                    max_sparse_additions=settings.knowledge_hybrid_sparse_additions)
                row["samples"].append({"repeat": repeat + 1, "timings_ms": timings,
                    **{mode: {**tools.measure(chunks, case["evidence"]), "ids": [chunk.chunk_id for chunk in chunks]}
                       for mode, chunks in rankings.items()}})
            if case["id"] in args.context_cases:
                configured = settings.model_copy(update={"knowledge_hybrid_retrieval_enabled": True,
                    "knowledge_native_bm25_enabled": True})
                if args.answer_timeout_seconds is not None:
                    configured = configured.model_copy(update={"knowledge_first_text_timeout_seconds": args.answer_timeout_seconds})
                current = KnowledgeExecutor(configured, sessions)
                row["context_samples"] = []
                for context_repeat in range(args.repeats):
                    started = time.perf_counter()
                    selected = await current.retrieve(case["question"], revision_ids=scope.revision_ids, catalog=catalog)
                    row["context"] = {**tools.measure(selected, case["evidence"]),
                        "repeat": context_repeat + 1,
                        "elapsed_ms": round((time.perf_counter() - started) * 1000, 2),
                        "ids": [chunk.chunk_id for chunk in selected]}
                    row["context_samples"].append(row["context"])
                    if selected and not evidence_in_scope(selected, scope.documents):
                        raise ValueError("最终上下文越出人工确认资料范围")
                if args.answers and (args.answer_cases is None or case["id"] in args.answer_cases):
                    async def guard():
                        current_catalog = await current.catalog()
                        if current_catalog != catalog:
                            raise ValueError("生成期间发布资料变化，停止验收")
                    started = time.perf_counter()
                    answer_query = "本轮检索限定的已发布资料：" + "；".join(document["title"] for document in scope.documents) + "。文档标题仅说明本轮检索范围，不扩大原文支持的参数、接口或功能。\n原始问题：" + case["question"]
                    guidance = multi_goal_answer_guidance(case["question"], scope, catalog, selected)
                    answer, fallback = await current.answer_with_fallback(answer_query, selected, guard=guard,
                        allow_token_delivery=False, task_guidance=guidance)
                    await guard()
                    row["answer"] = {"text": answer, "fallback": fallback,
                        "elapsed_ms": round((time.perf_counter() - started) * 1000, 2),
                        "evidence": [{"chunk_id": chunk.chunk_id, "document_id": chunk.document_id,
                            "revision_id": chunk.revision_id, "page_start": chunk.page_start, "page_end": chunk.page_end,
                            "content": chunk.content} for chunk in selected]}
            save(args.output, report)
            print(json.dumps({"case": case["id"], "hybrid_hits": [sample["hybrid"]["hit_chunks"] for sample in row["samples"]],
                              "context": row.get("context", {}).get("all_reference_chunks")}), flush=True)
        report["corpus_after"] = await blocking_io(tools.verify_corpus, settings, corpus)
        report["catalog_unchanged"] = catalog == await executor.catalog()
        positives = [row for row in report["cases"] if row["samples"]]
        report["summary"] = {mode: sum(all(sample[mode]["all_reference_chunks"] for sample in row["samples"]) for row in positives)
                             for mode in ("dense", "sparse", "hybrid")}
        report["summary"]["positive_cases"] = len(positives)
        report["summary"]["scope_mismatches"] = sum(not row["scope_match"] for row in report["cases"])
        contexts = [row for row in positives if row.get("context_samples")]
        report["summary"]["executor_context_cases"] = len(contexts)
        report["summary"]["executor_complete_contexts"] = sum(all(sample["all_reference_chunks"] for sample in row["context_samples"]) for row in contexts)
        report["complete"] = report["catalog_unchanged"] and report["summary"]["scope_mismatches"] == 0
        save(args.output, report)
        return report["summary"]
    finally:
        await blocking_io(store.close)
        if engine is not None:
            await engine.dispose()


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    for name in ("dataset", "reviews", "corpus", "output"):
        parser.add_argument("--" + name, type=Path, required=True)
    parser.add_argument("--repeats", type=int, choices=range(1, 4), default=2)
    parser.add_argument("--context-cases", nargs="*", default=["tenda-long-chinese", "two-manuals", "lenovo-multi-goal"])
    parser.add_argument("--answers", action="store_true")
    parser.add_argument("--answer-cases", nargs="*", default=None)
    parser.add_argument("--answer-timeout-seconds", type=int, choices=range(6, 61), default=None,
                        help="仅评估进程的完整答案等待上限，不修改生产配置")
    parser.add_argument("--execute", action="store_true")
    arguments = parser.parse_args()
    if not arguments.execute:
        parser.error("真实只读检索/重排和可选答案生成需要 --execute")
    print(json.dumps(asyncio.run(evaluate(arguments)), ensure_ascii=False))
