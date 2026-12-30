#!/usr/bin/env python3
"""Backfill normalized PyPDFium2 BBox coordinates into existing chunks.json artifacts.

Usage:
    python scripts/maintenance/backfill-knowledge-chunk-bboxes.py --dry-run
    python scripts/maintenance/backfill-knowledge-chunk-bboxes.py --limit 20
"""
from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "backend" / "src"))

from zhanggui.core.config import load_settings
from zhanggui.knowledge.ingestion.artifacts import Artifacts
from zhanggui.knowledge.visual_evidence import enrich_chunks_with_bboxes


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
            updated_chunks, hits = enrich_chunks_with_bboxes(pdf_path, chunks)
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
