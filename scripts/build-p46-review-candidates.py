#!/usr/bin/env python3
"""Build a review-only media candidate list from acquired public PDFs.

The output is an administrator review aid. It never confirms a source, publishes a
revision, creates a product relation, or writes application database records.
"""

from __future__ import annotations

import argparse
import json
from datetime import UTC, datetime
from pathlib import Path
from typing import Any


def read_object(path: Path) -> dict[str, Any]:
    value = json.loads(path.read_text(encoding="utf-8"))
    if not isinstance(value, dict):
        raise ValueError(f"JSON 根节点必须是对象: {path}")
    return value


def build_record(record: dict[str, Any]) -> dict[str, Any]:
    assets = [item for item in record.get("media_assets", []) if isinstance(item, dict)]
    by_page: dict[int, list[dict[str, Any]]] = {}
    for asset in assets:
        try:
            page = int(asset["page"])
        except (KeyError, TypeError, ValueError):
            continue
        by_page.setdefault(page, []).append({
            "asset_id": asset.get("asset_id"),
            "asset_kind": asset.get("asset_kind"),
            "path": asset.get("path"),
            "sha256": asset.get("sha256"),
            "mime_type": asset.get("mime_type"),
            "review_status": asset.get("review_status", "unreviewed"),
        })

    pages = []
    for page in record.get("page_inspection", []):
        if not isinstance(page, dict):
            continue
        page_number = page.get("page")
        hints = [str(item) for item in page.get("media_hints", []) if item]
        page_assets = by_page.get(int(page_number), []) if isinstance(page_number, int) else []
        if not hints and not page_assets:
            continue
        candidate_kinds = []
        if "figure_candidate" in hints or page_assets:
            candidate_kinds.append("figure_candidate")
        if "table_candidate" in hints:
            candidate_kinds.append("table_candidate")
        if "trend_or_curve_candidate" in hints:
            candidate_kinds.append("trend_or_curve_candidate")
        pages.append({
            "page": page_number,
            "text_chars": page.get("text_chars", 0),
            "text_excerpt": page.get("text_excerpt", ""),
            "image_objects": page.get("image_objects", 0),
            "hints": hints,
            "candidate_kinds": candidate_kinds,
            "assets": page_assets,
            "review_status": "unreviewed",
        })

    return {
        "candidate_id": record.get("candidate_id"),
        "product_id": record.get("product_id"),
        "brand": record.get("brand"),
        "model": record.get("model"),
        "title": record.get("title"),
        "source_url": record.get("source_url"),
        "source_path": record.get("path"),
        "source_sha256": record.get("sha256"),
        "pages": record.get("pages"),
        "review_status": record.get("review_status", "unreviewed"),
        "publication_status": record.get("publication_status", "not_published"),
        "binding_status": record.get("binding_status", "not_bound"),
        "pages_for_review": pages,
    }


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--input", type=Path, default=Path(".deploy/p46-media/acquired-media-manifest.json"))
    parser.add_argument("--output", type=Path, default=Path(".deploy/p46-media/review-candidates.json"))
    args = parser.parse_args()

    payload = read_object(args.input)
    records = [build_record(item) for item in payload.get("records", []) if isinstance(item, dict)]
    args.output.parent.mkdir(parents=True, exist_ok=True)
    args.output.write_text(json.dumps({
        "schema": "p46-media-review-candidates.v1",
        "generated_at": datetime.now(UTC).isoformat(),
        "review_required": True,
        "publication_required": True,
        "binding_required": True,
        "records": records,
        "source_errors": payload.get("errors", []),
    }, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    print(json.dumps({"output": str(args.output), "records": len(records),
                      "pages_for_review": sum(len(item["pages_for_review"]) for item in records)},
                     ensure_ascii=False))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
