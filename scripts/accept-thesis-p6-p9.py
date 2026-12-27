"""Read-only executor acceptance with an existing demo order and published documents."""
import asyncio
import json
import logging
import os
import time
from types import SimpleNamespace

from sqlalchemy import select

from zhanggui.api.app import create_app
from zhanggui.catalog.capability import CatalogExecutor
from zhanggui.catalog.context import CatalogContext, resolve_snapshot
from zhanggui.core.errors import PlatformError
from zhanggui.knowledge.capability import KnowledgeExecutor
from zhanggui.knowledge.scope import evidence_targets_in_scope
from zhanggui.service.flow_executor import CustomerFlowExecutor
from zhanggui.storage.models import PlatformRun
from zhanggui.unified.repository import ScopeRepository


class Trace(logging.Handler):
    def __init__(self):
        super().__init__()
        self.events = []

    def emit(self, record):
        if record.msg in ("knowledge.retrieval.fused", "knowledge.bm25.dense_fallback",
                          "knowledge.rerank.prepared", "knowledge.rerank.fallback"):
            self.events.append({"event": record.msg, **{key: getattr(record, key) for key in (
                "dense_candidates", "lexical_candidates", "fusion", "error_type", "window_count", "fallback",
                "rrf_k", "sparse_weight", "secondary_additions"
            ) if hasattr(record, key)}})


async def main():
    state = create_app().state
    sessions = state.session_factory
    settings = state.settings
    trace = Trace()
    logger = logging.getLogger("zhanggui.knowledge.capability")
    logger.setLevel(logging.INFO)
    logger.addHandler(trace)
    async with sessions() as session:
        owner, thread = (await session.execute(select(PlatformRun.owner_id, PlatformRun.session_id).where(
            PlatformRun.id == os.environ["DEMO_SOURCE_RUN"], PlatformRun.mode == "service"))).one()
    grants = await ScopeRepository(sessions).grants(owner)
    if len(grants) != 1 or not grants[0]["demo"]:
        raise RuntimeError("Single demo grant required")
    context = SimpleNamespace(owner_id=owner, session_id=thread)
    service = CustomerFlowExecutor(settings, state.customer_session_factory, sessions)
    report = {"level": "executor_only", "products": [], "paired": [],
              "streaming": settings.knowledge_model_streaming_enabled,
              "timeout_seconds": settings.knowledge_first_text_timeout_seconds}
    first = await service.execute({"query": "查询订单状态、物流进度和售后资格。"}, context)
    pending = first["pending_action"]
    choice = next(option for option in pending["options"] if option["entity_value"].startswith("ORD-ACC-"))
    resumed = await service.execute({"pending_action": pending, "answer": choice["value"]}, context)
    report["service"] = {"initial": first["status"], "goals": {item["goal"]: item["status"] for item in resumed["outcomes"]}}
    executor = CatalogExecutor(settings, sessions)
    for sku, question in [("sku-decathlon-nbr-yoga-mat-10mm", "厚度是多少？"),
                          ("sku-asus-rt-ac68u", "当前库存是多少？"),
                          ("sku-asus-rt-ac68u", "手册中 WAN 口和 LAN 口各有几个？"),
                          ("sku-asus-rt-ac68u", "如何设置访客网络？请标注手册引用编号。")]:
        trace.events.clear()
        binding = CatalogContext(schema_version="catalog-context.v1", context_id="demo_acceptance_p6_p9",
                                 context_version=1, binding="pinned", view="product", sku_ids=[sku])
        async with sessions() as session:
            snapshot = await resolve_snapshot(session, binding)
        row = {"sku": sku, "question": question}
        try:
            result = await executor.execute({"catalog_snapshot": snapshot, "query": question}, None)
            row.update(kind=result["answer_kind"], assessment=result["evidence_assessments"][sku],
                       answer=[block["text"] for block in result["blocks"] if block["type"] == "text"],
                       citations=[block["citation"] for block in result["blocks"] if block["type"] == "citation"])
        except PlatformError as error:
            row["error"] = error.code
        row["retrieval"] = list(trace.events)
        report["products"].append(row)
    documents = [doc for doc in await executor.knowledge.catalog() if any(
        link["confirmed"] and (link["document_id"], link["revision_id"]) == (doc["document_id"], doc["revision_id"])
        for link in snapshot["items"][0]["documents"])]
    for order, product in enumerate(report["products"][2:]):
        for hybrid in ((False, True) if not order else (True, False)):
            trace.events.clear()
            engine = KnowledgeExecutor(settings.model_copy(update={"knowledge_hybrid_retrieval_enabled": hybrid}), sessions)
            started = time.monotonic()
            chunks = await engine.retrieve(product["question"], catalog=documents,
                model_code=snapshot["items"][0]["model_code"], revision_ids=[doc["revision_id"] for doc in documents])
            report["paired"].append({"hybrid": hybrid, "question": product["question"],
                "elapsed_ms": round(1000 * (time.monotonic() - started)), "retrieval": list(trace.events),
                "revisions": [doc["revision_id"] for doc in documents],
                "in_scope": evidence_targets_in_scope(chunks, documents), "chunks": [chunk.chunk_id for chunk in chunks]})
    report["checks"] = {
        "service": first["status"] == "awaiting_input" and report["service"]["goals"] == dict.fromkeys(
            ["order", "logistics", "eligibility"], "succeeded"),
        "scope": all(pair["in_scope"] for pair in report["paired"]),
        "fusion": all(any(event.get("fusion") == "dense_native_bm25_union_rrf" and event["lexical_candidates"] > 0
                           for event in pair["retrieval"]) for pair in report["paired"] if pair["hybrid"]),
        "boundary": all(row.get("kind") == "catalog_facts" for row in report["products"][:3]),
        "answer": report["products"][-1].get("kind") == "model" and bool(report["products"][-1]["citations"]),
    }
    print(json.dumps(report, ensure_ascii=False))
    await state.customer_engine.dispose()
    await state.engine.dispose()
    if not all(report["checks"].values()):
        raise SystemExit(1)


if __name__ == "__main__":
    asyncio.run(main())
