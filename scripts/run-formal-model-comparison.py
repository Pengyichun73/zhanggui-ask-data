"""Run the formal two-arm knowledge experiment against the current API runtime."""
from __future__ import annotations

import asyncio
import hashlib
import json
import os
import time
import uuid
from pathlib import Path

from sqlalchemy import select

from zhanggui.api.app import create_app
from zhanggui.catalog.models import Sku
from zhanggui.knowledge.capability import KnowledgeExecutor
from zhanggui.knowledge.repository import KnowledgeVectorStore
from zhanggui.knowledge.sufficiency import assess, citation_numbers
from zhanggui.unified.repository import ScopeRepository


ROOT = Path(__file__).resolve().parents[1]
DATASET = Path(os.environ.get("FORMAL_DATASET", str(ROOT / "evaluation/thesis/formal-comparison-v2.json")))
OUTPUT = Path(os.environ.get("FORMAL_MODEL_OUTPUT", str(ROOT / ".deploy/p11-formal-model/runs.json")))


def load_existing() -> dict:
    if not OUTPUT.exists():
        return {"schema_version": "thesis-formal-model-comparison.v1", "runs": []}
    return json.loads(OUTPUT.read_text(encoding="utf-8"))


def write_report(report: dict) -> None:
    OUTPUT.parent.mkdir(parents=True, exist_ok=True)
    temporary = OUTPUT.with_suffix(OUTPUT.suffix + ".tmp")
    temporary.write_text(json.dumps(report, ensure_ascii=False, indent=2), encoding="utf-8")
    temporary.replace(OUTPUT)


def stable_run_id(case_id: str, arm: str) -> str:
    return str(uuid.uuid5(uuid.NAMESPACE_URL, f"zhanggui-formal-v2:{case_id}:{arm}"))


async def main() -> None:
    dataset_bytes = DATASET.read_bytes()
    dataset = json.loads(dataset_bytes)
    if dataset.get("case_count") != 60 or len(dataset.get("cases", [])) != 60:
        raise ValueError("formal dataset must contain exactly 60 cases")

    report = load_existing()
    if report.get("dataset_sha256") and report["dataset_sha256"] != hashlib.sha256(dataset_bytes).hexdigest():
        raise RuntimeError("existing formal report belongs to a different dataset")
    existing = {(row["case_id"], row["arm"]): row for row in report.get("runs", [])}
    app = create_app()
    settings = app.state.settings
    executor = KnowledgeExecutor(settings, app.state.session_factory)
    scopes = ScopeRepository(app.state.session_factory)
    catalog = await executor.catalog()
    published = sorted({item["revision_id"] for item in catalog})
    if not published:
        raise RuntimeError("no published knowledge revisions")

    sku_models: dict[str, str] = {}
    async with app.state.session_factory() as session:
        rows = await session.execute(select(Sku.id, Sku.model_code))
        sku_models = {sku_id: model_code for sku_id, model_code in rows.all()}

    scopes_by_selector: dict[str, dict] = {}
    for case in dataset["cases"]:
        for selector in (case.get("product_selector"), case.get("comparison_selector")):
            if selector and selector not in scopes_by_selector:
                scopes_by_selector[selector] = await scopes.catalog_knowledge_scope(
                    selector, settings.knowledge_ingest_collection, settings.knowledge_embedding_model
                )

    store = KnowledgeVectorStore(settings, ingestion=True)
    try:
        for case in dataset["cases"]:
            selectors = [value for value in (case.get("product_selector"), case.get("comparison_selector")) if value]
            allowed = {(doc["document_id"], doc["revision_id"])
                       for selector in selectors for doc in scopes_by_selector[selector]["documents"]}
            selected_revisions = sorted({revision for _, revision in allowed})
            model_code = sku_models.get(case.get("product_selector"), "")
            for arm in ("unconstrained", "constrained"):
                key = (case["id"], arm)
                if key in existing:
                    continue
                started = time.perf_counter()
                row = {
                    "run_id": stable_run_id(case["id"], arm),
                    "case_id": case["id"],
                    "group": case["group"],
                    "arm": arm,
                    "question": case["question"],
                    "selectors": selectors,
                    "selected_revision_ids": selected_revisions,
                    "status": "pending",
                }
                try:
                    revisions = published if arm == "unconstrained" else selected_revisions
                    if not revisions:
                        row["status"] = "short_circuit"
                        row["reason"] = "no_current_product_scope"
                    else:
                        vector = await executor._embed(case["question"])
                        hits = await asyncio.to_thread(store.search, vector, limit=5, revision_ids=revisions)
                        row["retrieval"] = {
                            "count": len(hits),
                            "documents": [{
                                "document_id": hit.document_id,
                                "revision_id": hit.revision_id,
                                "chunk_id": hit.chunk_id,
                                "score": hit.score,
                            } for hit in hits],
                            "all_in_selected_scope": (
                                all((hit.document_id, hit.revision_id) in allowed for hit in hits)
                                if arm == "constrained" and hits else None
                            ),
                        }
                        if not hits:
                            row["status"] = "short_circuit"
                            row["reason"] = "empty_retrieval"
                        else:
                            documents = catalog if arm == "unconstrained" else [
                                doc for doc in catalog if (doc["document_id"], doc["revision_id"]) in allowed
                            ]
                            assessment = assess(case["question"], hits, documents, model_code=model_code) if arm == "constrained" else None
                            if assessment and assessment.status in {"insufficient", "withheld", "ambiguous"}:
                                row["status"] = "short_circuit"
                                row["reason"] = assessment.status
                                row["assessment"] = assessment.summary()
                            else:
                                guidance = assessment.guidance() if assessment else ""
                                answer, fallback = await executor.answer_with_fallback(
                                    case["question"], hits, guard=None, task_guidance=guidance, assessment=assessment
                                )
                                row["status"] = "model_answer"
                                row["answer_kind"] = "extractive_fallback" if fallback else "model"
                                row["answer"] = answer
                                row["assessment"] = assessment.summary() if assessment else None
                                cited = set(citation_numbers(answer))
                                row["citations"] = [{
                                    "id": hit.chunk_id,
                                    "document_id": hit.document_id,
                                    "revision_id": hit.revision_id,
                                    "page_start": hit.page_start,
                                    "page_end": hit.page_end,
                                } for index, hit in enumerate(hits, 1) if index in cited]
                except Exception as error:
                    row["status"] = "failed"
                    row["error_type"] = type(error).__name__
                    row["error_code"] = getattr(error, "code", None)
                    row["error_message"] = "运行失败，详见脱敏错误类型和错误码。"
                row["elapsed_ms"] = round((time.perf_counter() - started) * 1000, 2)
                existing[key] = row
                report["runs"] = list(existing.values())
                write_report(report)
                print(json.dumps({"case_id": case["id"], "arm": arm, "status": row["status"]}, ensure_ascii=False), flush=True)
    finally:
        store.close()
        await app.state.engine.dispose()

    report.update({
        "dataset": str(DATASET.relative_to(ROOT)),
        "dataset_sha256": hashlib.sha256(dataset_bytes).hexdigest(),
        "case_count": 60,
        "run_count": len(report.get("runs", [])),
        "experiment_level": "model_generation",
        "published_revision_ids": published,
        "embedding_model": settings.knowledge_embedding_model,
        "llm_model": settings.knowledge_llm_model,
        "human_review": "pending",
        "run_id_scheme": "uuid5(case_id, arm)",
        "arm_order": "sha256(case_id) parity alternation",
        "limitations": [
            "两组共享同一题集、模型配置和资料快照，唯一策略变量是发布修订硬过滤范围。",
            "未完成独立人工评分前，不据运行状态计算事实正确率或引用支持率。",
            "模型短路、超时、引用失败和执行失败保留为独立终态。"
        ],
    })
    write_report(report)


if __name__ == "__main__":
    asyncio.run(main())
