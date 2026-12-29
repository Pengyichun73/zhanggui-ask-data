#!/usr/bin/env python3
"""Inspect downloaded PDF candidates without publishing or writing business data."""

from __future__ import annotations

import argparse
import hashlib
import json
import re
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

from pypdf import PdfReader


HINTS = {
    "structure_figure": ("structure", "diagram", "installation", "示意", "结构", "安装"),
    "specification_table": ("specification", "spec", "参数", "规格", "technical data", "尺寸"),
    "trend_or_curve": ("curve", "chart", "trend", "graph", "曲线", "趋势", "频响", "减额"),
}


def digest(path: Path) -> str:
    value = hashlib.sha256()
    with path.open("rb") as stream:
        for block in iter(lambda: stream.read(1024 * 1024), b""):
            value.update(block)
    return value.hexdigest()


def inspect_pdf(path: Path, root: Path) -> dict[str, Any]:
    reader = PdfReader(str(path))
    pages = []
    total_images = 0
    full_text = []
    for number, page in enumerate(reader.pages, start=1):
        text = page.extract_text() or ""
        full_text.append(text)
        image_count = 0
        try:
            image_count = len(page.images)
        except Exception:
            image_count = 0
        total_images += image_count
        pages.append({
            "page": number,
            "text_chars": len(text),
            "image_objects": image_count,
            "media_hints": [kind for kind, words in HINTS.items() if any(word.lower() in text.lower() for word in words)],
        })
    text = "\n".join(full_text)
    return {
        "file": path.name,
        "relative_path": path.relative_to(root).as_posix(),
        "product_id": path.parent.parent.name if path.parent.name == "media" else path.parent.name,
        "sha256": digest(path),
        "pages": len(reader.pages),
        "image_objects": total_images,
        "text_chars": len(text),
        "document_hints": [kind for kind, words in HINTS.items() if any(word.lower() in text.lower() for word in words)],
        "candidate_status": "unreviewed_media_candidate",
        "publication_status": "not_published",
        "binding_status": "not_bound",
        "page_inspection": pages,
    }


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--root", type=Path, default=Path("知识库/source-query-seed/downloaded"))
    parser.add_argument("--output", type=Path, default=Path(".deploy/p46-media/media-inspection.json"))
    args = parser.parse_args()
    records = []
    errors = []
    for path in sorted(args.root.rglob("*.pdf")):
        try:
            records.append(inspect_pdf(path, args.root))
        except Exception as error:
            errors.append({"file": path.name, "error": f"{type(error).__name__}: {error}"})
    args.output.parent.mkdir(parents=True, exist_ok=True)
    payload = {
        "schema": "public-knowledge-media-inspection.v1",
        "generated_at": datetime.now(UTC).isoformat(),
        "review_required": True,
        "records": records,
        "errors": errors,
    }
    args.output.write_text(json.dumps(payload, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    print(json.dumps({"output": str(args.output), "records": len(records), "errors": len(errors)}, ensure_ascii=False))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
