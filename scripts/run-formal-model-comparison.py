"""Run the formal two-arm knowledge experiment against the current API runtime."""
from __future__ import annotations

import asyncio
import hashlib
import json
import logging
import os
import runpy
import time
import uuid
from pathlib import Path

from sqlalchemy import select

from zhanggui.api.app import create_app
from zhanggui.catalog.service import CatalogService
from zhanggui.catalog.models import Sku
from zhanggui.knowledge.capability import KnowledgeExecutor, _truncate_context
from zhanggui.knowledge.repository import KnowledgeVectorStore
from zhanggui.knowledge.sufficiency import assess, citation_numbers
from zhanggui.unified.repository import ScopeRepository


hybrid = runpy.run_path(str(Path(__file__).with_name('run-thesis-hybrid-ablation.py')))
ROOT = Path(__file__).resolve().parents[1]
DATASET = Path(os.environ.get("FORMAL_DATASET", str(ROOT / "evaluation/thesis/formal-comparison-v2.json")))
OUTPUT = Path(os.environ.get("FORMAL_MODEL_OUTPUT", str(ROOT / ".deploy/p32-formal-model/runs.json")))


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


async def scoped_comparison(row, case, executor, store, catalog, scopes, details, scope_repo):
    items = [details[key] for key in row['selectors']]
    row['items'] = []
    row['evidence'] = []
    row['citations'] = []
    answers = []
    for item in items:
        sku = item['sku_id']
        question = hybrid['manual_question_for_item'](case['question'], item, items)
        allowed = {(doc['document_id'], doc['revision_id']) for doc in scopes[sku]['documents']}
        docs = [doc for doc in catalog if (doc['document_id'], doc['revision_id']) in allowed]
        part = dict(sku_id=sku, question=question, status='short_circuit', evidence=[], citation_checks=[])
        row['items'].append(part)
        hits = []
        if docs:
            part['diagnostics'] = await hybrid['retrieve'](executor, store, {**case, 'question': question},
                                                           'E', docs, allowed, {}, selected=hits)
            if part['diagnostics']['status'] == 'failed':
                raise RuntimeError('retrieval failed')
        hits = _truncate_context(hits, executor._settings.knowledge_max_context_chars)
        decision = assess(question, hits, docs, model_code=item['model_code'],
                          specifications=hybrid['mentioned_specifications'](question, item['specifications']))
        part['assessment'] = decision.summary()
        offset = len(row['evidence'])
        for number, hit in enumerate(hits, 1):
            source = dict(hybrid['source'](hit), number=number, excerpt=hybrid['redact'](hit.content))
            part['evidence'].append(source)
            row['evidence'].append({**source, 'number': offset + number, 'sku_id': sku})
        if decision.status not in {'supported', 'partially_supported'}:
            answers.append(f"{item['model_code']}：未取得足够的适用证据。")
            continue

        async def guard():
            settings = executor._settings
            current = await scope_repo.catalog_knowledge_scope(sku, settings.knowledge_ingest_collection,
                                                               settings.knowledge_embedding_model)
            if current != scopes[sku] or not hybrid['evidence_targets_in_scope'](hits, await executor.catalog()):
                raise hybrid['PlatformError']('KNOWLEDGE_SCOPE_CHANGED', 'Publication changed', 409)
            await executor.check_relations(hits)

        trace = hybrid['CitationTrace']()
        logger = logging.getLogger('zhanggui.knowledge.capability')
        previous_level = logger.level
        logger.setLevel(logging.INFO)
        logger.addHandler(trace)
        try:
            answer, fallback = await executor.answer_with_fallback(
                hybrid['product_manual_prompt'](question, item), hits, guard=guard,
                task_guidance=decision.guidance(), assessment=decision)
            await guard()
        finally:
            logger.removeHandler(trace)
            logger.setLevel(previous_level)
            part['citation_checks'] = trace.attempts
        part.update(status='model_answer', answer_kind='extractive_fallback' if fallback else 'model',
                    answer=hybrid['redact'](answer))
        cited = set(citation_numbers(answer))
        for source in part['evidence']:
            if source['number'] in cited:
                row['citations'].append(dict(source, id=source['chunk_id'], number=offset + source['number'], sku_id=sku))
        answers.append(f"{item['model_code']}：" + renumber(part['answer'], offset))
    kinds = {part['answer_kind'] for part in row['items'] if 'answer_kind' in part}
    if not kinds:
        row.update(status='short_circuit', reason='insufficient')
    else:
        row.update(status='model_answer', answer_kind=next(iter(kinds)) if len(kinds) == 1 else 'mixed',
                   answer='\n'.join(answers))


def renumber(answer, offset):
    import re
    return re.sub(r'(\[\d+\]|【\d+】|［\d+］)',
                  lambda match: match[0][0] + str(int(match[0][1:-1]) + offset) + match[0][-1], answer)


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

    async with app.state.session_factory() as session:
        details = {sku: await CatalogService(session).get_sku(sku) for sku in scopes_by_selector}
    fingerprint = hashlib.sha256(dataset_bytes)
    for path in sorted((ROOT / 'src/zhanggui').rglob('*.py')) + [Path(__file__), Path(__file__).with_name('run-thesis-hybrid-ablation.py')]:
        fingerprint.update(path.read_bytes())
    config = {name: getattr(settings, name) for name in ('knowledge_embedding_model', 'knowledge_llm_model', 'llm_model',
        'rerank_model', 'knowledge_rrf_k', 'knowledge_rrf_sparse_weight', 'knowledge_candidate_k', 'knowledge_top_k',
        'knowledge_max_context_chars', 'knowledge_min_score', 'knowledge_hybrid_sparse_additions', 'inference_timeout_seconds')}
    fingerprint.update(json.dumps([config, published, scopes_by_selector, sku_models, details], sort_keys=True, default=str).encode())
    batch = fingerprint.hexdigest()
    if existing and report.get('snapshot') != batch:
        raise RuntimeError('Cannot resume with a different dataset, source or scope')
    report.update(snapshot=batch, config=config, snapshot_verified=False, dataset_sha256=hashlib.sha256(dataset_bytes).hexdigest())
    store = KnowledgeVectorStore(settings, ingestion=True)
    try:
        for index, case in enumerate(dataset["cases"]):
            selectors = [value for value in (case.get("product_selector"), case.get("comparison_selector")) if value]
            allowed = {(doc["document_id"], doc["revision_id"])
                       for selector in selectors for doc in scopes_by_selector[selector]["documents"]}
            selected_revisions = sorted({revision for _, revision in allowed})
            model_code = sku_models.get(case.get("product_selector"), "")
            for arm in ("unconstrained", "constrained")[::1 if index % 2 == 0 else -1]:
                key = (case["id"], arm)
                if key in existing:
                    continue
                started = time.perf_counter()
                row = {
                    "run_id": stable_run_id(case["id"], batch + arm),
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
                    if arm == 'constrained' and len(selectors) > 1:
                        await scoped_comparison(row, case, executor, store, catalog, scopes_by_selector, details, scopes)
                    elif not revisions:
                        row["status"] = "short_circuit"
                        row["reason"] = "no_current_product_scope"
                    else:
                        documents = [doc for doc in catalog if doc['revision_id'] in revisions]
                        hits = []
                        diagnostics = await hybrid['retrieve'](executor, store, case, 'D' if arm == 'unconstrained' else 'E',
                                                              documents, allowed, {}, selected=hits)
                        row['diagnostics'] = diagnostics
                        if diagnostics['status'] == 'failed':
                            raise RuntimeError('retrieval failed')
                        hits = _truncate_context(hits, settings.knowledge_max_context_chars)
                        row['evidence'] = [dict(hybrid['source'](hit), number=number, excerpt=hybrid['redact'](hit.content))
                                           for number, hit in enumerate(hits, 1)]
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
                            assessment = assess(case["question"], hits, documents, model_code=model_code if len(selectors) == 1 else "") if arm == "constrained" else None
                            if assessment and assessment.status in {"insufficient", "withheld", "ambiguous"}:
                                row["status"] = "short_circuit"
                                row["reason"] = assessment.status
                                row["assessment"] = assessment.summary()
                            else:
                                guidance = assessment.guidance() if assessment else ""
                                trace = hybrid['CitationTrace']()
                                logger = logging.getLogger('zhanggui.knowledge.capability')
                                previous_level = logger.level
                                logger.setLevel(logging.INFO)
                                logger.addHandler(trace)
                                try:
                                    answer, fallback = await executor.answer_with_fallback(
                                        case["question"], hits, guard=None, task_guidance=guidance, assessment=assessment
                                    )
                                finally:
                                    logger.removeHandler(trace)
                                    logger.setLevel(previous_level)
                                    row['citation_checks'] = trace.attempts
                                row["status"] = "model_answer"
                                row["answer_kind"] = "extractive_fallback" if fallback else "model"
                                row["answer"] = hybrid["redact"](answer)
                                row["assessment"] = assessment.summary() if assessment else None
                                cited = set(citation_numbers(answer))
                                row["citations"] = [{
                                    "id": hit.chunk_id, "number": index,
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
        current = {selector: await scopes.catalog_knowledge_scope(selector, settings.knowledge_ingest_collection,
                   settings.knowledge_embedding_model) for selector in scopes_by_selector}
        report['snapshot_verified'] = current == scopes_by_selector and catalog == await executor.catalog()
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
        "run_id_scheme": "uuid5(case_id, snapshot + arm)",
        "arm_order": "dataset index parity alternation",
        "limitations": [
            "两组共享同一题集、模型配置和资料快照，对比通用混合检索与商品范围约束加证据校验的整体效果。",
            "未完成独立人工评分前，不据运行状态计算事实正确率或引用支持率。",
            "模型短路、超时、引用失败和执行失败保留为独立终态。"
        ],
    })
    write_report(report)


if __name__ == "__main__":
    asyncio.run(main())
