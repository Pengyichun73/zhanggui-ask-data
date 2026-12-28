"""Capture paired retrieval, evidence and citation-repair evidence without business writes."""
from __future__ import annotations

import argparse
import asyncio
import hashlib
import json
import logging
import math
import re
import time
from pathlib import Path

from zhanggui.api.app import create_app
from zhanggui.catalog.capability import comparison_answer, manual_question_for_item, mentioned_specifications, product_manual_prompt
from zhanggui.catalog.service import CatalogService
from zhanggui.core.errors import PlatformError
from zhanggui.knowledge.capability import KnowledgeExecutor
from zhanggui.knowledge.repository import KnowledgeVectorStore
from zhanggui.knowledge.retrieval import expand_technical_query, fuse_candidate_union, sparse_weight_multiplier
from zhanggui.knowledge.scope import evidence_in_scope, evidence_targets_in_scope
from zhanggui.knowledge.sufficiency import assess, citation_numbers
from zhanggui.unified.repository import ScopeRepository


ROOT = Path(__file__).resolve().parents[1]


def write_report(path, report):
    temporary = path.with_suffix(".tmp")
    temporary.write_text(json.dumps(report, ensure_ascii=False, indent=2), encoding="utf-8")
    temporary.replace(path)


def source(chunk):
    return {"document_id": chunk.document_id, "revision_id": chunk.revision_id, "chunk_id": chunk.chunk_id,
            "title": chunk.title, "page_start": chunk.page_start, "page_end": chunk.page_end}


def redact(text):
    text = re.sub(r"(?im)\b(?:authorization|(?:set-)?cookie)\s*[:=：][^\n]*", "[redacted-header]", text)
    text = re.sub(r"(?i)(?:mysql|postgresql|redis)(?:\+\w+)?://[^\s]+", "[redacted-url]", text)
    return re.sub(r"(?im)(\bbearer\s+|(?:token|password|api[_ -]?key|密码|密钥)\s*[:=：]\s*)[^\s,，;；]+",
                  r"\1[redacted]", text)


class CitationTrace(logging.Handler):
    def __init__(self):
        super().__init__()
        self.attempts = []

    def emit(self, record):
        if record.msg == "knowledge.answer.citation_check":
            self.attempts.append({"attempt": record.attempt, "reason": record.reason,
                                  "detail": getattr(record, "citation_detail", {})})


class FocusedKnowledgeExecutor(KnowledgeExecutor):
    def __init__(self, settings, sessions):
        super().__init__(settings, sessions)
        self.candidates = []

    async def answer(self, *args, **kwargs):
        text = await super().answer(*args, **kwargs)
        self.candidates.append({"citation_numbers": citation_numbers(text), "answer_sha256": hashlib.sha256(text.encode()).hexdigest(),
                                "answer_excerpt": redact(text[:4000])})
        return text


def summarize(runs):
    summary = {}
    for arm in "ABCDE":
        rows = [row for row in runs if row["arm"] == arm]
        times = sorted(row["elapsed_ms"] for row in rows if row["status"] != "short_circuit")
        scoped = [row for row in rows if row.get("all_in_scope") is not None]
        summary[arm] = {"runs": len(rows), "p95_ms": times[math.ceil(len(times) * .95) - 1] if times else None,
                        "scope_pass": sum(row["all_in_scope"] for row in scoped), "scope_applicable": len(scoped),
                        "statuses": {status: sum(row["status"] == status for row in rows)
                                     for status in sorted({row["status"] for row in rows})},
                        "calls": {key: sum(row["calls"][key] for row in rows) for key in ("embedding", "bm25", "reranker")}}
    return summary


async def retrieve(engine, store, case, arm, documents, allowed, pool, *, selected=None):
    settings = engine._settings
    query = expand_technical_query(case["question"])
    row = {"case_id": case["id"], "arm": arm, "status": "short_circuit", "hits": [],
           "calls": dict.fromkeys(("embedding", "bm25", "reranker"), 0)}
    started = time.perf_counter()
    revisions = sorted({doc["revision_id"] for doc in documents})
    dense, sparse = [], []
    if not revisions:
        row["reason"] = "ambiguous" if not case.get("product_selector") else "withheld"
    else:
        def accept(chunks):
            return [chunk for chunk in chunks if len(chunk.content) >= settings.knowledge_min_chunk_chars
                    and evidence_in_scope([chunk], documents)]

        async def dense_search():
            row["calls"]["embedding"] = 1
            vector = await engine._embed(query)
            return await asyncio.to_thread(store.search, vector, revision_ids=revisions, limit=settings.knowledge_candidate_k)

        async def sparse_search():
            row["calls"]["bm25"] = 1
            return await asyncio.to_thread(store.search_bm25, query, revision_ids=revisions, limit=settings.knowledge_candidate_k)

        try:
            if arm in "AB":
                hits = accept(await (dense_search() if arm == "A" else sparse_search()))
                if arm == "A":
                    hits = [chunk for chunk in hits if chunk.score >= settings.knowledge_min_score]
            else:
                dense_result, sparse_result = await asyncio.gather(dense_search(), sparse_search(), return_exceptions=True)
                if isinstance(dense_result, BaseException):
                    raise dense_result
                dense = [chunk for chunk in accept(dense_result) if chunk.score >= settings.knowledge_min_score]
                if isinstance(sparse_result, Exception):
                    row["reason"] = "bm25_" + type(sparse_result).__name__
                else:
                    sparse = accept(sparse_result)
                hits = fuse_candidate_union(dense, sparse,
                    limit=settings.knowledge_candidate_k + settings.knowledge_hybrid_sparse_additions,
                    max_sparse_additions=settings.knowledge_hybrid_sparse_additions, rrf_k=settings.knowledge_rrf_k,
                    sparse_weight=settings.knowledge_rrf_sparse_weight * sparse_weight_multiplier(case["question"]))
                if arm in "DE" and len(hits) > 1:
                    row["calls"]["reranker"] = 1
                    try:
                        async with asyncio.timeout(settings.knowledge_rerank_timeout_seconds):
                            hits = await engine._rank_chunks(query, hits)
                    except (PlatformError, TimeoutError) as error:
                        row["reason"] = ",".join(filter(None, (row.get("reason"), "reranker_" + type(error).__name__)))
            hits = hits[:settings.knowledge_top_k]
            row.update(status="degraded" if row.get("reason") else "retrieved" if hits else "empty",
                       hits=[source(chunk) for chunk in hits],
                       all_in_scope=all((chunk.document_id, chunk.revision_id) in allowed for chunk in hits) if hits and allowed else None)
            if selected is not None:
                selected.extend(hits)
            for chunk in hits:
                key = (case["id"], chunk.document_id, chunk.revision_id, chunk.chunk_id)
                pool[key] = {"case_id": case["id"], "question": case["question"], **source(chunk),
                             "excerpt": redact(chunk.content), "grade": None}
        except Exception as error:
            row.update(status="failed", reason=error.code if isinstance(error, PlatformError) else type(error).__name__)
    row["elapsed_ms"] = round((time.perf_counter() - started) * 1000, 2)
    return row


async def focus(engine, case, documents, details, previous, scope_repo):
    selectors = [case[key] for key in ("product_selector", "comparison_selector") if case.get(key)]
    items = [details[key] for key in selectors]
    question = case["question"]
    row = {"case_id": case["id"], "question": question, "expected_behavior": case.get("expected_behavior"),
           "previous_status": previous, "items": []}
    if len(items) > 1:
        row["comparison"] = comparison_answer(question, items)
    for selector, item in zip(selectors, items, strict=True):
        allowed = documents[selector]
        item_question = manual_question_for_item(question, item, items) if len(items) > 1 else question
        revisions = sorted({doc["revision_id"] for doc in allowed})
        started = time.perf_counter()
        result = {"sku_id": selector, "brand": item["brand"], "model_code": item["model_code"], "question": item_question,
                  "allowed_sources": [{"document_id": doc["document_id"], "revision_id": doc["revision_id"]} for doc in allowed],
                  "runs": []}
        row["items"].append(result)
        try:
            chunks = await engine.retrieve(item_question, revision_ids=revisions, catalog=allowed, model_code=item["model_code"])
            decision = assess(item_question, chunks, allowed, model_code=item["model_code"],
                              specifications=mentioned_specifications(item_question, item["specifications"]))
            result.update(assessment=decision.summary(), evidence=[{"number": index, **source(chunk), "excerpt": redact(chunk.content)}
                          for index, chunk in enumerate(chunks, 1)], retrieval_ms=round((time.perf_counter() - started) * 1000, 2))
            if decision.status not in {"supported", "partially_supported"}:
                result["status"] = "short_circuit"
                continue

            async def guard():
                current = await engine.catalog()
                settings = engine._settings
                current_scope = await scope_repo.catalog_knowledge_scope(selector, settings.knowledge_ingest_collection,
                                                                          settings.knowledge_embedding_model)
                if (current_scope["documents"] != allowed or not current_scope["product"]
                    or current_scope["product"]["model_code"] != item["model_code"]
                    or not evidence_targets_in_scope(chunks, current)):
                    raise PlatformError("KNOWLEDGE_SCOPE_CHANGED", "Publication changed", 409)
                await engine.check_relations(chunks)

            for repair in (False, True):
                started = time.perf_counter()
                trace = CitationTrace()
                engine.candidates.clear()
                logger = logging.getLogger("zhanggui.knowledge.capability")
                logger.addHandler(trace)
                try:
                    answer, fallback = await engine.answer_with_fallback(product_manual_prompt(item_question, item), chunks, guard=guard, assessment=decision,
                        task_guidance=decision.guidance(), repair_citations=repair)
                    outcome = {"status": "extractive_fallback" if fallback else "model_answer",
                               "citation_numbers": citation_numbers(answer), "answer_sha256": hashlib.sha256(answer.encode()).hexdigest(),
                               "answer": redact(answer), "human_review": dict.fromkeys(("factual_correctness", "evidence_support",
                                                                                    "scope_correctness", "refusal_and_boundary"))}
                except PlatformError as error:
                    outcome = {"status": "failed", "error_code": error.code}
                finally:
                    logger.removeHandler(trace)
                result["runs"].append({**outcome, "repair_enabled": repair,
                                      "attempts": trace.attempts,
                                      "candidate_diagnostics": list(engine.candidates),
                                      "elapsed_ms": round((time.perf_counter() - started) * 1000, 2)})
        except PlatformError as error:
            result.update(status="failed", error_code=error.code)
    return row


async def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output", required=True, type=Path)
    parser.add_argument("--focus", type=Path, help="Existing formal model report used to select historical failures")
    parser.add_argument("--case", action="append", help="Limit the focused rerun to specified case IDs")
    args = parser.parse_args()
    if args.case and not args.focus:
        parser.error("--case requires --focus")
    if args.output.exists():
        raise FileExistsError(args.output)
    dataset_bytes = (ROOT / "evaluation/thesis/formal-comparison-v2.json").read_bytes()
    cases = json.loads(dataset_bytes)["cases"]
    state = create_app().state
    settings = state.settings.model_copy(update={"knowledge_embedding_cache_ttl_seconds": 0,
                                                 "knowledge_model_streaming_enabled": True})
    engine = (FocusedKnowledgeExecutor if args.focus else KnowledgeExecutor)(settings, state.session_factory)
    scope_repo = ScopeRepository(state.session_factory)
    catalog = await engine.catalog()
    selectors = sorted({case[key] for case in cases for key in ("product_selector", "comparison_selector") if case.get(key)}
                       | ({"sku-asus-rt-ac68u"} if args.focus else set()))
    documents = {selector: (await scope_repo.catalog_knowledge_scope(selector, settings.knowledge_ingest_collection,
                 settings.knowledge_embedding_model))["documents"] for selector in selectors}
    report = {"schema_version": "thesis-hybrid-ablation.v1", "dataset_sha256": hashlib.sha256(dataset_bytes).hexdigest(),
              "published_revisions": sorted({doc["revision_id"] for doc in catalog}),
              "embedding_model": settings.knowledge_embedding_model, "reranker_model": settings.rerank_model,
              "top_k": settings.knowledge_top_k, "candidate_k": settings.knowledge_candidate_k,
              "rrf_k": settings.knowledge_rrf_k, "sparse_weight": settings.knowledge_rrf_sparse_weight,
              "snapshot_verified": False, "runs": []}
    args.output.parent.mkdir(parents=True, exist_ok=True)
    store = KnowledgeVectorStore(settings, ingestion=True)
    pool = {}
    try:
        if args.focus:
            historical = json.loads(args.focus.read_bytes())
            if historical["dataset_sha256"] != report["dataset_sha256"]:
                raise ValueError("Historical runs belong to a different dataset")
            previous = {run["case_id"]: run["status"] for run in historical["runs"] if run["arm"] == "constrained"
                        and (run.get("error_code") == "KNOWLEDGE_CITATION_UNVERIFIED" or
                             (run["status"] == "short_circuit" and run["group"] in {"similar_models", "comparison"}))}
            async with state.session_factory() as session:
                details = {sku: await CatalogService(session).get_sku(sku) for sku in selectors}
            samples = [case for case in cases if case["id"] in previous]
            samples.append({"id": "visitor-network-stream", "question": "如何设置访客网络？请标注手册引用编号。",
                            "expected_behavior": "answer_with_evidence",
                            "product_selector": "sku-asus-rt-ac68u"})
            if args.case:
                if set(args.case) - {case["id"] for case in samples}:
                    parser.error("Unknown focused case ID")
                samples = [case for case in samples if case["id"] in args.case]
            for case in samples:
                report["runs"].append(await focus(engine, case, documents, details, previous.get(case["id"]), scope_repo))
                write_report(args.output, report)
        else:
            for index, case in enumerate(cases):
                keys = [case[key] for key in ("product_selector", "comparison_selector") if case.get(key)]
                selected = {(doc["document_id"], doc["revision_id"]) for key in keys for doc in documents[key]}
                narrowed = [doc for doc in catalog if (doc["document_id"], doc["revision_id"]) in selected]
                arms = "ABCDE" if index % 2 == 0 else "EDCBA"
                offset = (index // 2) % len(arms)
                for arm in arms[offset:] + arms[:offset]:
                    report["runs"].append(await retrieve(engine, store, case, arm, narrowed if arm == "E" else catalog, selected, pool))
                write_report(args.output, report)
            report["summary"] = summarize(report["runs"])
            report["relevance_review"] = [{**pool[key], "review_id": hashlib.sha256(repr(key).encode()).hexdigest()[:24]}
                                          for key in sorted(pool, key=lambda key: hashlib.sha256(repr(key).encode()).hexdigest())]
        after = await engine.catalog()
        after_documents = {selector: (await scope_repo.catalog_knowledge_scope(selector, settings.knowledge_ingest_collection,
                           settings.knowledge_embedding_model))["documents"] for selector in selectors}
        report["snapshot_verified"] = after == catalog and after_documents == documents
        write_report(args.output, report)
        if not report["snapshot_verified"]:
            raise RuntimeError("Publication or product scope changed during experiment")
    finally:
        store.close()
        await state.engine.dispose()


if __name__ == "__main__":
    asyncio.run(main())
