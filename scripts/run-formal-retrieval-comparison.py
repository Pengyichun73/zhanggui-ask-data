"""Run the 60-case retrieval comparison against the current API runtime."""
from __future__ import annotations

import asyncio
import json
import logging
import os
import hashlib
from time import perf_counter
from zhanggui.knowledge.repository import KnowledgeVectorStore
from pathlib import Path

from zhanggui.api.app import create_app
from zhanggui.unified.repository import ScopeRepository

ROOT = Path(__file__).resolve().parents[1]
DATASET = Path(os.environ.get("FORMAL_DATASET", str(ROOT / "evaluation/thesis/formal-comparison-v2.json")))

async def main() -> None:
    logging.disable(logging.CRITICAL)
    dataset = json.loads(DATASET.read_text(encoding="utf-8"))
    app = create_app()
    executor = app.state.capabilities.executor_for("knowledge.query")
    if executor is None or app.state.session_factory is None:
        raise RuntimeError("knowledge executor or platform database is unavailable")
    settings = app.state.settings
    scopes = ScopeRepository(app.state.session_factory)
    catalog = await executor.catalog()
    products = {}
    for case in dataset["cases"]:
        for selector in (case.get("product_selector"), case.get("comparison_selector")):
            if selector and selector not in products:
                products[selector] = await scopes.catalog_knowledge_scope(
                    selector, settings.knowledge_ingest_collection, settings.knowledge_embedding_model
                )
    published = sorted({item["revision_id"] for item in catalog})
    if not published or len(set(case["question"] for case in dataset["cases"])) != 60:
        raise ValueError("Invalid experiment input")
    store = KnowledgeVectorStore(settings, ingestion=True)
    results = []
    try:
        for case in dataset["cases"]:
            selectors = list(filter(None, (case["product_selector"], case["comparison_selector"])))
            allowed = {(doc["document_id"], doc["revision_id"]) for key in selectors for doc in products[key]["documents"]}
            selected = sorted({revision for _, revision in allowed})
            if not set(selected).issubset(published) or bool(selected) != (case["group"] not in {"ambiguous_model", "unbound_material"}):
                raise ValueError(case["id"] + " scope drift")
            query = case["question"]
            vector = await executor._embed(query)
            row = {"case_id": case["id"], "group": case["group"], "question": query, "selectors": selectors, "selected_revision_ids": selected}
            for arm, revisions in (("unconstrained", published), ("constrained", selected)):
                start = perf_counter()
                hits = await asyncio.to_thread(store.search, vector, limit=5, revision_ids=revisions) if revisions else []
                row[arm] = {
                    "status": "searched" if revisions else ("ambiguous" if not selectors else "withheld"),
                    "search_ms": round((perf_counter() - start) * 1000, 2) if revisions else None,
                    "count": len(hits),
                    "all_in_selected_scope": all((hit.document_id, hit.revision_id) in allowed for hit in hits) if hits and selected else None,
                    "documents": [{"document_id": hit.document_id, "revision_id": hit.revision_id, "chunk_id": hit.chunk_id, "score": hit.score} for hit in hits],
                }
            results.append(row)
    finally:
        store.close()
    if published != sorted({item["revision_id"] for item in await executor.catalog()}):
        raise ValueError("Publication snapshot changed")
    for key, before in products.items():
        if before != await scopes.catalog_knowledge_scope(key, settings.knowledge_ingest_collection, settings.knowledge_embedding_model):
            raise ValueError("Product scope changed")
    output = {
        "schema_version": "thesis-formal-retrieval-comparison.v2",
        "dataset": "evaluation/thesis/formal-comparison-v2.json",
        "case_count": len(results),
        "run_count": len(results) * 2,
        "experiment_level": "retrieval_only",
        "dataset_sha256": hashlib.sha256(DATASET.read_bytes()).hexdigest(),
        "published_revision_ids": published,
        "embedding_model": settings.knowledge_embedding_model,
        "conditions": {
            "unconstrained_retrieval": "相同问题向量，全体当前发布修订",
            "constrained_retrieval": "使用题目商品对应的已发布关联 revision_id 作为硬过滤范围",
        },
        "summary": {
            "search_count": sum(row[arm]["status"] == "searched" for row in results for arm in ("constrained", "unconstrained")),
            "constrained_scope_pass": sum(bool(x["constrained"]["all_in_selected_scope"]) for x in results),
            "constrained_nonempty": sum(bool(x["constrained"]["count"]) for x in results),
            "unconstrained_nonempty": sum(bool(x["unconstrained"]["count"]) for x in results),
        },
        "results": results,
        "limitations": [
            "本批是检索层对照，不包含模型生成回答和人工四维评分。",
            "固定向量 Top 5，未执行 BM25、重排或生成。空范围按策略短路，不计入范围命中。",
            "结果不能直接表述为事实正确率或模型准确率。"
        ],
    }
    print(json.dumps(output, ensure_ascii=False, default=str))

if __name__ == "__main__":
    asyncio.run(main())
