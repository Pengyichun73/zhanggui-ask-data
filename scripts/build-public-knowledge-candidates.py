#!/usr/bin/env python3
"""Build a traceable candidate manifest for public knowledge and media sources.

The default mode is read-only. It inventories existing local PDFs and source.json
files, and records public URLs as candidates without treating them as evidence.
Use --download explicitly to fetch URL candidates into the knowledge directory.
Downloaded files remain unreviewed and are never published or bound automatically.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import mimetypes
import re
import urllib.error
import urllib.request
from datetime import UTC, datetime
from pathlib import Path
from typing import Any


MEDIA_HINTS = {
    "structure_figure": ("structure", "diagram", "安装", "示意", "结构"),
    "specification_table": ("spec", "specification", "规格", "参数", "datasheet", "规格书"),
    "trend_or_curve": ("curve", "chart", "trend", "曲线", "趋势", "频响"),
}


def sha256_file(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as stream:
        for block in iter(lambda: stream.read(1024 * 1024), b""):
            digest.update(block)
    return digest.hexdigest()


def load_json(path: Path) -> dict[str, Any]:
    try:
        value = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError) as error:
        return {"_error": str(error)}
    return value if isinstance(value, dict) else {"_error": "root is not an object"}


def product_index(manifest: Path) -> dict[str, dict[str, Any]]:
    value = load_json(manifest)
    products = value.get("products", [])
    return {str(item.get("id")): item for item in products if isinstance(item, dict) and item.get("id")}


def infer_media_hints(name: str) -> list[str]:
    lowered = name.lower()
    return [kind for kind, hints in MEDIA_HINTS.items() if any(hint.lower() in lowered for hint in hints)]


def local_candidates(kb_root: Path, products: dict[str, dict[str, Any]]) -> list[dict[str, Any]]:
    candidates: list[dict[str, Any]] = []
    for source_path in kb_root.rglob("source.json"):
        source = load_json(source_path)
        product_id = str(source.get("product_id") or source_path.parent.name)
        product = products.get(product_id, {})
        for pdf in sorted(source_path.parent.rglob("*.pdf")):
            candidates.append({
                "candidate_id": f"local:{pdf.relative_to(kb_root).as_posix()}",
                "source_kind": "local_pdf",
                "product_id": product_id,
                "brand": source.get("brand") or product.get("brand"),
                "model": source.get("model_code") or product.get("model_code"),
                "title": pdf.stem,
                "url": source.get("official_manual_url") or source.get("official_product_url") or None,
                "path": pdf.relative_to(kb_root).as_posix(),
                "sha256": sha256_file(pdf),
                "mime_type": mimetypes.guess_type(pdf.name)[0] or "application/pdf",
                "media_hints": infer_media_hints(pdf.name),
                "source_blocked": bool(source.get("blocked")),
                "source_block_reason": source.get("block_reason"),
                "review_status": "unreviewed_local_asset",
                "publication_status": "not_published",
                "binding_status": "not_bound",
            })
    return candidates


def url_candidates(kb_root: Path, products: dict[str, dict[str, Any]]) -> list[dict[str, Any]]:
    candidates: list[dict[str, Any]] = []
    for source_path in kb_root.rglob("source.json"):
        source = load_json(source_path)
        product_id = str(source.get("product_id") or source_path.parent.name)
        product = products.get(product_id, {})
        for key in ("official_manual_url", "official_product_url"):
            url = source.get(key)
            if not isinstance(url, str) or not re.match(r"^https?://[^\s]+$", url):
                continue
            candidates.append({
                "candidate_id": f"url:{product_id}:{key}",
                "source_kind": "public_url",
                "product_id": product_id,
                "brand": source.get("brand") or product.get("brand"),
                "model": source.get("model_code") or product.get("model_code"),
                "title": source.get("name") or product.get("name"),
                "url": url,
                "path": None,
                "sha256": None,
                "mime_type": None,
                "media_hints": infer_media_hints(url),
                "source_blocked": bool(source.get("blocked")),
                "source_block_reason": source.get("block_reason"),
                "review_status": "url_candidate",
                "publication_status": "not_published",
                "binding_status": "not_bound",
            })
    return candidates


def download_candidate(candidate: dict[str, Any], destination: Path, timeout: int) -> dict[str, Any]:
    url = candidate.get("url")
    if not url or candidate.get("source_blocked"):
        candidate["download_status"] = "skipped_blocked_or_missing_url"
        return candidate
    try:
        request = urllib.request.Request(url, headers={"User-Agent": "ZhangguiKnowledgeCandidate/1.0"})
        with urllib.request.urlopen(request, timeout=timeout) as response:
            content_type = response.headers.get_content_type()
            data = response.read(50 * 1024 * 1024 + 1)
        if len(data) > 50 * 1024 * 1024:
            candidate["download_status"] = "rejected_too_large"
            return candidate
        suffix = ".pdf" if content_type == "application/pdf" or str(url).lower().endswith(".pdf") else ".html"
        safe_id = re.sub(r"[^A-Za-z0-9_.-]+", "_", str(candidate["candidate_id"]))
        target = destination / f"{safe_id}{suffix}"
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_bytes(data)
        candidate.update({
            "path": target.as_posix(),
            "sha256": hashlib.sha256(data).hexdigest(),
            "mime_type": content_type,
            "download_status": "downloaded_unreviewed",
        })
    except (OSError, urllib.error.URLError, ValueError) as error:
        candidate["download_status"] = "failed"
        candidate["download_error"] = str(error)[:500]
    return candidate


def write_outputs(output: Path, candidates: list[dict[str, Any]], generated_at: str) -> None:
    output.parent.mkdir(parents=True, exist_ok=True)
    payload = {
        "schema": "public-knowledge-candidates.v1",
        "generated_at": generated_at,
        "review_required": True,
        "publication_required": True,
        "binding_required": True,
        "candidates": candidates,
    }
    output.write_text(json.dumps(payload, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    counts: dict[str, int] = {}
    for candidate in candidates:
        key = str(candidate.get("source_kind"))
        counts[key] = counts.get(key, 0) + 1
    lines = [
        "# 公开知识与媒体候选清单",
        "",
        f"生成时间：{generated_at}",
        "",
        "本清单只记录候选来源，不代表资料已确认、发布、绑定或进入正式问答证据。",
        "",
        f"候选总数：{len(candidates)}",
    ]
    lines.extend(f"- {key}：{value}" for key, value in sorted(counts.items()))
    lines.extend(["", "## 验收规则", "", "每个候选必须经过来源指纹、商品范围、管理员确认、发布修订和商品绑定，才可计入正式证据。"])
    output.with_suffix(".md").write_text("\n".join(lines) + "\n", encoding="utf-8")


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--manifest", type=Path, default=Path("知识库/catalog-220-import-v1.json"))
    parser.add_argument("--kb-root", type=Path, default=Path("知识库"))
    parser.add_argument("--output", type=Path, default=Path(".deploy/p46-media/public-knowledge-candidates.json"))
    parser.add_argument("--download", action="store_true", help="明确启用后才下载公开 URL")
    parser.add_argument("--product-id", action="append", default=[], help="限制下载的商品 ID，可重复传入")
    parser.add_argument("--download-dir", type=Path, default=Path("知识库/source-query-seed/downloaded"))
    parser.add_argument("--timeout", type=int, default=20)
    args = parser.parse_args()
    products = product_index(args.manifest)
    candidates = local_candidates(args.kb_root, products) + url_candidates(args.kb_root, products)
    if args.download:
        url_items = [item for item in candidates if item.get("source_kind") == "public_url"]
        if args.product_id:
            allowed = set(args.product_id)
            selected = [item for item in url_items if item.get("product_id") in allowed]
            untouched = [item for item in url_items if item.get("product_id") not in allowed]
        else:
            selected, untouched = url_items, []
        local_items = [item for item in candidates if item.get("source_kind") != "public_url"]
        candidates = [download_candidate(item, args.download_dir, args.timeout) for item in selected] + untouched + local_items
    write_outputs(args.output, candidates, datetime.now(UTC).isoformat())
    print(json.dumps({"output": str(args.output), "candidates": len(candidates), "download_enabled": args.download}, ensure_ascii=False))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
