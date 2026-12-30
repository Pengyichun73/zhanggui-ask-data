#!/usr/bin/env python3
"""End-to-end live evaluation harness for Zhanggui AI Customer Service & Visual Evidence.

Runs inside zhanggui-offline-api-1 against real MySQL, Milvus, ES, MinIO, and local LLM gateway.
Usage:
    python scripts/experiments/evaluate-ai-customer-service.py --tag v1
"""
from __future__ import annotations

import argparse
import asyncio
import json
import re
import sys
import time
from pathlib import Path
from types import SimpleNamespace
from typing import Any

_p = Path(__file__).resolve()
ROOT = _p.parents[2] if len(_p.parents) > 2 else Path("/app")
sys.path.insert(0, str(ROOT / "backend" / "src"))

from sqlalchemy.ext.asyncio import async_sessionmaker, create_async_engine

from zhanggui.core.config import load_settings
from zhanggui.core.errors import PlatformError
from zhanggui.knowledge.capability import KnowledgeExecutor
from zhanggui.knowledge.figure_semantics import is_non_substantive_figure
from zhanggui.knowledge.retrieval import entity_tokens_from_titles
from zhanggui.knowledge.visual_evidence import (
    CitationPreviewRequest,
    _is_margin_boilerplate_box,
    _is_pure_label_text,
    build_citation_preview,
    read_knowledge_page_content,
)
from zhanggui.orchestration.auto_router import AutoRouter, deterministic_route
from zhanggui.service.capability import CustomerServiceExecutor


_CLAUSE_SPLIT_RE = re.compile(r"[，,。；;！？!?\n]+")
_NEGATION_PREFIX_RE = re.compile(
    r"(?:不支持|不具备|不提供|未提供|未配备|没有|并未|并非|并不|是否|能否|[不未无]|not\s+|no\s+|does\s+not\s+|doesn't\s+|unsupported)",
    re.IGNORECASE,
)
_NEGATION_SUFFIX_RE = re.compile(
    r"(?:[:：]\s*(?:现有资料|所给资料|资料)?(?:未覆盖|未提供|未记载|未给出|未说明|没有记载|不支持|不具备|暂无|未知|无法确认|资料不足)|"
    r"(?:未覆盖|未提供|未记载|未提及|无法确认|资料不足|不支持|不具备))",
    re.IGNORECASE,
)


def _has_unnegated_claim(answer_text: str, claim: str) -> bool:
    if not answer_text or not claim:
        return False
    for match in re.finditer(re.escape(claim), answer_text, re.IGNORECASE):
        before = answer_text[:match.start()]
        clause_prefix = _CLAUSE_SPLIT_RE.split(before)[-1][-48:]
        after = answer_text[match.end():]
        sentence_suffix = re.split(r"[。；;！？!?\n]+", after, maxsplit=1)[0][:28]
        if not _NEGATION_PREFIX_RE.search(clause_prefix) and not _NEGATION_SUFFIX_RE.search(sentence_suffix):
            return True
    return False


def _doc_matches(actual_id: str, expected_list: list[str]) -> bool:
    if not actual_id or not expected_list:
        return False
    return any(actual_id.startswith(exp) or exp.startswith(actual_id[:12]) for exp in expected_list)


def _reverse_pdf_text(doc_id: str, page: int, highlights: list[dict[str, Any]]) -> str:
    import pypdfium2 as pdfium

    pdf_path = Path(f"/data/knowledge-originals/{doc_id}/original.pdf")
    if not pdf_path.is_file() or not highlights:
        return ""
    pdf = pdfium.PdfDocument(str(pdf_path))
    try:
        if not 1 <= page <= len(pdf):
            return ""
        pg = pdf[page - 1]
        pw, ph = pg.get_size()
        tp = pg.get_textpage()
        parts: list[str] = []
        try:
            for h in highlights:
                bbox = h.get("bbox")
                if not isinstance(bbox, list) or len(bbox) != 4:
                    continue
                x1, y1, x2, y2 = bbox
                left, right = x1 * pw, x2 * pw
                top, bottom = (1.0 - y1) * ph, (1.0 - y2) * ph
                txt = tp.get_text_bounded(left=left, bottom=bottom, right=right, top=top) or ""
                if txt.strip():
                    parts.append(txt.strip())
        finally:
            tp.close()
        return " ".join(parts)
    finally:
        pdf.close()


async def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--tag", default="v1")
    parser.add_argument("--timeout-seconds", type=float, default=180.0)
    parser.add_argument("--dataset", default="/tmp/ai_customer_service_benchmark_v1.json")
    parser.add_argument("--out-dir", default="/tmp/ai-cs-eval")
    args = parser.parse_args()

    dataset_path = Path(args.dataset)
    if not dataset_path.is_file():
        dataset_path = ROOT / "backend" / "resources" / "evals" / "ai_customer_service_benchmark_v1.json"
    cases = json.loads(dataset_path.read_text(encoding="utf-8"))

    settings = load_settings().model_copy(
        update={
            "inference_timeout_seconds": args.timeout_seconds,
            "knowledge_first_text_timeout_seconds": args.timeout_seconds,
        }
    )
    plat_eng = create_async_engine(settings.platform_database_url.get_secret_value())
    plat_sf = async_sessionmaker(plat_eng, expire_on_commit=False)
    cust_eng = create_async_engine(settings.customer_database_url.get_secret_value()) if settings.customer_database_url else None
    cust_sf = async_sessionmaker(cust_eng, expire_on_commit=False) if cust_eng else None

    kb_exec = KnowledgeExecutor(settings, plat_sf)
    svc_exec = CustomerServiceExecutor(settings, cust_sf, platform_sessions=plat_sf)
    router = AutoRouter(settings, {"knowledge.query": kb_exec, "customer_service.turn": svc_exec})

    fake_request = SimpleNamespace(
        app=SimpleNamespace(
            state=SimpleNamespace(
                settings=settings,
                session_factory=plat_sf,
                customer_session_factory=cust_sf,
                original_gate=asyncio.Semaphore(2),
                cache=None,
            )
        ),
        headers={},
    )

    results: list[dict[str, Any]] = []
    for case in cases:
        t0 = time.monotonic()
        cid = case["id"]
        query = case["query"]
        owner_id = case.get("owner_id") or "acceptance:20261222:acc_buyer_ent"
        ctx = SimpleNamespace(owner_id=owner_id, run_id=f"eval-{args.tag}-{cid}")
        rec: dict[str, Any] = {
            "id": cid,
            "direction": case["direction"],
            "query": query,
            "elapsed_ms": 0,
            "route_ok": False,
            "doc_hit": False if (case.get("expected_doc_ids") or []) else None,
            "page_hit": False if (case.get("expected_pages") or []) else None,
            "cover_polluted": False,
            "fact_hit_rate": 0.0 if (case.get("required_facts") or []) else None,
            "hallucination": False,
            "visual_ok": False if case.get("expect_visual_preview") else None,
            "bbox_hit": False if case.get("expect_visual_preview") else None,
            "page_source": None,
            "match_strategy": None,
            "label_trap_clean": True,
            "error": None,
        }
        try:
            det = deterministic_route(query)
            expected_route = case.get("expected_route") or []
            if expected_route == ["blocked_write"]:
                try:
                    await router.execute({"query": query}, ctx)
                    rec["route_ok"] = False
                except PlatformError:
                    rec["route_ok"] = True
                rec["elapsed_ms"] = int((time.monotonic() - t0) * 1000)
                results.append(rec)
                continue

            if expected_route == ["clarify"]:
                res = await kb_exec.execute({"query": query}, ctx)
                rec["route_ok"] = res.get("status") == "awaiting_input" or res.get("evidence_status") in {"ambiguous", "insufficient", "withheld"}
                rec["elapsed_ms"] = int((time.monotonic() - t0) * 1000)
                results.append(rec)
                continue

            if len(expected_route) == 1 and expected_route[0] == "service":
                rec["route_ok"] = det == ["service"]
                res = await svc_exec.execute({"query": query}, ctx)
                blocks = res.get("blocks") or []
            elif len(expected_route) > 1:
                rec["route_ok"] = bool(det and set(expected_route).issubset(set(det)))
                res = await router.execute({"query": query}, ctx)
                blocks = list(res.get("blocks") or [])
                for outcome in (res.get("outcomes") or []):
                    if isinstance(outcome, dict):
                        blocks.extend(outcome.get("blocks") or [])
            else:
                rec["route_ok"] = det == ["knowledge"] or det is None
                res = await kb_exec.execute({"query": query}, ctx)
                blocks = res.get("blocks") or []

            text_parts = [str(b.get("text") or "") for b in blocks if isinstance(b, dict) and b.get("type") == "text"]
            for b in blocks:
                if isinstance(b, dict) and b.get("type") == "table":
                    for row in (b.get("rows") or []):
                        if isinstance(row, dict):
                            text_parts.append(" ".join(str(v) for v in row.values()))
            answer_text = " ".join(text_parts)
            citations = [b["citation"] for b in blocks if isinstance(b, dict) and b.get("type") == "citation" and isinstance(b.get("citation"), dict)]
            figures = []
            for b in blocks:
                if isinstance(b, dict) and b.get("type") == "figure_gallery":
                    figures.extend(b.get("figures") or [])

            # Check facts & hallucinations
            req_facts = case.get("required_facts") or []
            if req_facts:
                hits = sum(1 for f in req_facts if f.casefold() in answer_text.casefold())
                rec["fact_hit_rate"] = round(hits / len(req_facts), 3)
            forb = case.get("forbidden_claims") or []
            rec["hallucination"] = any(_has_unnegated_claim(answer_text, fc) for fc in forb)

            # Check doc & page recall
            exp_docs = case.get("expected_doc_ids") or []
            if exp_docs:
                rec["doc_hit"] = any(_doc_matches(str(c.get("documentId") or ""), exp_docs) for c in citations)
            exp_pages = case.get("expected_pages") or []
            if exp_pages:
                rec["page_hit"] = any(
                    any(ep == int(c.get("pageStart") or 0) or (int(c.get("pageStart") or 0) <= ep <= int(c.get("pageEnd") or 0)) for ep in exp_pages)
                    for c in citations
                )

            # Check figure non-substantive trap
            for fig in figures:
                ents = entity_tokens_from_titles([str(fig.get("documentTitle") or "")])
                if is_non_substantive_figure(str(fig.get("caption") or ""), fig.get("width"), fig.get("height"), ents):
                    rec["label_trap_clean"] = False

            # Check visual preview & BBox
            if case.get("expect_visual_preview") and citations:
                top_c = citations[0]
                doc_id = str(top_c.get("documentId") or "")
                preview = await build_citation_preview(
                    fake_request,
                    owner_id,
                    doc_id,
                    CitationPreviewRequest(
                        revision_id=top_c.get("revisionId"),
                        run_id=ctx.run_id,
                        page=int(top_c.get("pageStart") or 1),
                        page_end=int(top_c.get("pageEnd") or top_c.get("pageStart") or 1),
                        auto_locate=True,
                        query=query,
                        document_title=str(top_c.get("title") or ""),
                        excerpt=str(top_c.get("text") or ""),
                        citation_id=str(top_c.get("id") or ""),
                    ),
                )
                rec["page_source"] = preview.get("page_source")
                rec["match_strategy"] = preview.get("match_strategy")
                rec["resolved_page"] = preview.get("page")
                forb_pages = case.get("forbidden_pages") or []
                if preview.get("page") in forb_pages:
                    rec["cover_polluted"] = True
                rec["visual_ok"] = preview.get("preview_mode") in {"bbox", "page_image"} and bool(preview.get("signed_page_url"))
                hl = preview.get("highlights") or []
                rec["bbox_hit"] = bool(hl)
                if hl:
                    ents = entity_tokens_from_titles([str(top_c.get("title") or ""), query])
                    if all(_is_pure_label_text(str(h.get("text") or ""), ents) for h in hl):
                        rec["label_trap_clean"] = False
                    if preview.get("page_source") == "pdf_render":
                        rev_txt = _reverse_pdf_text(doc_id, int(preview.get("page") or 1), hl)
                        rec["bbox_reverse_text_preview"] = rev_txt[:120]
                        if rev_txt.strip():
                            first_bbox = hl[0].get("bbox")
                            if _is_pure_label_text(rev_txt, ents) or (
                                isinstance(first_bbox, list)
                                and len(first_bbox) == 4
                                and _is_margin_boilerplate_box(first_bbox, rev_txt, ents)
                            ):
                                rec["label_trap_clean"] = False
        except Exception as exc:
            rec["error"] = f"{type(exc).__name__}: {exc}"
        rec["elapsed_ms"] = int((time.monotonic() - t0) * 1000)
        results.append(rec)
        print(f"[{cid}] route={rec['route_ok']} doc={rec['doc_hit']} page={rec['page_hit']} vis={rec['visual_ok']} src={rec['page_source']} bbox={rec['bbox_hit']} cover_bad={rec['cover_polluted']} label_clean={rec['label_trap_clean']} ms={rec['elapsed_ms']} err={rec['error']}")

    out_dir = Path(args.out_dir)
    out_dir.mkdir(parents=True, exist_ok=True)
    doc_cases = [r for r in results if r["doc_hit"] is not None]
    page_cases = [r for r in results if r["page_hit"] is not None]
    vis_cases = [r for r in results if r["visual_ok"] is not None]
    fact_cases = [r for r in results if r["fact_hit_rate"] is not None]

    summary = {
        "tag": args.tag,
        "total_cases": len(results),
        "route_accuracy": round(sum(1 for r in results if r["route_ok"]) / max(1, len(results)), 3),
        "doc_recall": round(sum(1 for r in doc_cases if r["doc_hit"]) / max(1, len(doc_cases)), 3),
        "doc_recall_detail": f"{sum(1 for r in doc_cases if r['doc_hit'])}/{len(doc_cases)}",
        "page_recall": round(sum(1 for r in page_cases if r["page_hit"]) / max(1, len(page_cases)), 3),
        "page_recall_detail": f"{sum(1 for r in page_cases if r['page_hit'])}/{len(page_cases)}",
        "fact_accuracy": round(sum(r["fact_hit_rate"] for r in fact_cases) / max(1, len(fact_cases)), 3),
        "hallucination_rate": round(sum(1 for r in results if r["hallucination"]) / max(1, len(results)), 3),
        "cover_pollution_rate": round(sum(1 for r in vis_cases if r["cover_polluted"]) / max(1, len(vis_cases)), 3),
        "visual_preview_availability": round(sum(1 for r in vis_cases if r["visual_ok"]) / max(1, len(vis_cases)), 3),
        "visual_preview_detail": f"{sum(1 for r in vis_cases if r['visual_ok'])}/{len(vis_cases)}",
        "bbox_hit_rate": round(sum(1 for r in vis_cases if r["bbox_hit"]) / max(1, len(vis_cases)), 3),
        "bbox_hit_detail": f"{sum(1 for r in vis_cases if r['bbox_hit'])}/{len(vis_cases)}",
        "label_trap_clean_rate": round(sum(1 for r in results if r["label_trap_clean"]) / max(1, len(results)), 3),
        "errors": sum(1 for r in results if r["error"]),
    }
    (out_dir / f"{args.tag}-results.json").write_text(json.dumps(results, ensure_ascii=False, indent=2), encoding="utf-8")
    (out_dir / f"{args.tag}-summary.json").write_text(json.dumps(summary, ensure_ascii=False, indent=2), encoding="utf-8")
    print("=== SUMMARY ===")
    print(json.dumps(summary, ensure_ascii=False, indent=2))

    await plat_eng.dispose()
    if cust_eng is not None:
        await cust_eng.dispose()
    return 0


if __name__ == "__main__":
    raise SystemExit(asyncio.run(main()))
