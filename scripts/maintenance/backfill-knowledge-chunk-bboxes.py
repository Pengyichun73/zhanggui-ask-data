#!/usr/bin/env python3
"""Backfill normalized PyPDFium2 BBox coordinates into existing chunks.json artifacts.

Usage:
    python scripts/maintenance/backfill-knowledge-chunk-bboxes.py --dry-run
    python scripts/maintenance/backfill-knowledge-chunk-bboxes.py --limit 20
"""
from __future__ import annotations

import argparse
import asyncio
import json
import sys
from pathlib import Path

_p = Path(__file__).resolve()
ROOT = _p.parents[2] if len(_p.parents) > 2 else Path("/app")
sys.path.insert(0, str(ROOT / "backend" / "src"))

from zhanggui.core.config import load_settings
from zhanggui.knowledge.ingestion.artifacts import Artifacts
from zhanggui.knowledge.retrieval import entity_tokens_from_titles
from zhanggui.knowledge.visual_evidence import enrich_chunks_with_bboxes


def _load_doc_entity_map(settings) -> dict[str, list[str]]:
    async def _query() -> dict[str, list[str]]:
        from sqlalchemy import text
        from sqlalchemy.ext.asyncio import create_async_engine

        eng = create_async_engine(settings.platform_database_url.get_secret_value())
        mapping: dict[str, list[str]] = {}
        try:
            async with eng.connect() as conn:
                rows = (await conn.execute(text(
                    "SELECT d.id, d.title, s.model_code "
                    "FROM knowledge_ingest_documents d "
                    "LEFT JOIN catalog_document_links l ON l.document_id = d.id AND l.confirmed = 1 "
                    "LEFT JOIN catalog_skus s ON s.id = l.sku_id"
                ))).fetchall()
                for doc_id, title, model_code in rows:
                    if not doc_id:
                        continue
                    bucket = mapping.setdefault(str(doc_id), [])
                    for val in (title, model_code):
                        if val and str(val).strip() not in bucket:
                            bucket.append(str(val).strip())
        finally:
            await eng.dispose()
        return mapping

    try:
        return asyncio.run(_query())
    except Exception as exc:
        print(f"[warn] entity_map load failed: {exc}", file=sys.stderr)
        return {}


def main() -> int:
    parser = argparse.ArgumentParser(description="Backfill BBox coordinates into chunks.json")
    parser.add_argument("--dry-run", action="store_true", help="Inspect only without writing")
    parser.add_argument("--limit", type=int, default=0, help="Max revisions to process (0 = all)")
    parser.add_argument("--force", action="store_true", help="Recompute even if bboxes already exist")
    parser.add_argument("--doc-ids", type=str, default="", help="Comma-separated doc IDs or prefixes to backfill")
    args = parser.parse_args()
    id_filters = [x.strip().lower() for x in args.doc_ids.split(",") if x.strip()]

    settings = load_settings()
    artifacts_dir = Path(settings.knowledge_artifacts_dir)
    originals_dir = Path(settings.knowledge_original_dir)
    artifacts = Artifacts(artifacts_dir)
    doc_entity_map = _load_doc_entity_map(settings)

    report = {
        "scanned": 0,
        "updated": 0,
        "bbox_chunks": 0,
        "skipped_no_pdf": 0,
        "skipped_existing": 0,
        "errors": 0,
        "dry_run": args.dry_run,
    }

    if not artifacts_dir.is_dir():
        print(json.dumps({"error": f"artifacts dir missing: {artifacts_dir}"}, ensure_ascii=False))
        return 1

    for chunks_file in sorted(artifacts_dir.glob("*/*/chunks.json")):
        if args.limit and report["updated"] >= args.limit:
            break
        parts = chunks_file.relative_to(artifacts_dir).parts
        if len(parts) != 3:
            continue
        doc_id, rev_id, _ = parts
        if len(doc_id) != 64 or len(rev_id) != 64:
            continue
        if id_filters and not any(doc_id.lower().startswith(pref) for pref in id_filters):
            continue
        report["scanned"] += 1

        pdf_path = originals_dir / doc_id / "original.pdf"
        if not pdf_path.is_file():
            report["skipped_no_pdf"] += 1
            continue

        try:
            chunks = artifacts.read(doc_id, rev_id, "chunks.json")
            if not isinstance(chunks, list) or not chunks:
                report["skipped_existing"] += 1
                continue
            if not args.force and any(isinstance(c, dict) and c.get("bboxes") for c in chunks):
                report["skipped_existing"] += 1
                continue
            titles = list(doc_entity_map.get(doc_id, []))
            for ch in chunks[:3]:
                if not isinstance(ch, dict):
                    continue
                for key in ("parent_title", "title"):
                    val = str(ch.get(key) or "").strip()
                    if val and val not in titles:
                        titles.append(val)
                first_line = str(ch.get("content") or "").strip().splitlines()
                if first_line and len(first_line[0]) <= 80 and first_line[0] not in titles:
                    titles.append(first_line[0])
            entity_tokens = entity_tokens_from_titles(titles)
            updated_chunks, hits = enrich_chunks_with_bboxes(pdf_path, chunks, entity_tokens=entity_tokens)
            report["bbox_chunks"] += hits
            if not args.dry_run and hits > 0:
                artifacts.write(doc_id, rev_id, "chunks.json", updated_chunks)
            report["updated"] += 1
        except Exception as exc:
            report["errors"] += 1
            print(f"[warn] {doc_id[:12]}/{rev_id[:12]}: {exc}", file=sys.stderr)

    print(json.dumps(report, ensure_ascii=False, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
