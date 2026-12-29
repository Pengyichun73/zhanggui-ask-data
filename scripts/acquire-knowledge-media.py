#!/usr/bin/env python3
"""Acquire selected public PDF sources and register review-only media candidates.

This script never publishes, binds, or writes application database records. It
downloads only candidates explicitly selected by product or candidate ID, then
records content hashes and extracts embedded PDF images into the knowledge
directory for administrator review.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import mimetypes
import re
import shutil
import subprocess
import tempfile
import urllib.error
import urllib.request
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

from pypdf import PdfReader


MAX_BYTES = 50 * 1024 * 1024
TABLE_WORDS = ("specification", "technical data", "规格", "参数", "尺寸", "接口", "重量")
FIGURE_WORDS = ("figure", "diagram", "structure", "installation", "示意", "结构", "安装", "图")
CURVE_WORDS = ("curve", "chart", "trend", "graph", "曲线", "趋势", "频响")


def sha256_bytes(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def safe_name(value: str) -> str:
    return re.sub(r"[^A-Za-z0-9_.-]+", "_", value).strip("._")[:160] or "asset"


def text_excerpt(text: str, limit: int = 800) -> str:
    compact = re.sub(r"\s+", " ", text or "").strip()
    return compact[:limit]


def read_json(path: Path) -> dict[str, Any]:
    value = json.loads(path.read_text(encoding="utf-8"))
    if not isinstance(value, dict):
        raise ValueError(f"JSON 根节点必须是对象: {path}")
    return value


def fetch_pdf(url: str, timeout: int) -> tuple[bytes, str]:
    request = urllib.request.Request(url, headers={"User-Agent": "ZhangguiKnowledgeMedia/1.0"})
    with urllib.request.urlopen(request, timeout=timeout) as response:
        content_type = response.headers.get_content_type()
        data = response.read(MAX_BYTES + 1)
    if len(data) > MAX_BYTES:
        raise ValueError("文件超过 50 MiB 限制")
    if not data.startswith(b"%PDF"):
        raise ValueError(f"下载内容不是 PDF: {content_type}")
    return data, content_type


def page_hints(text: str, image_count: int) -> list[str]:
    lowered = text.lower()
    hints = []
    if image_count:
        hints.append("embedded_image")
    if any(word.lower() in lowered for word in TABLE_WORDS):
        hints.append("table_candidate")
    if any(word.lower() in lowered for word in FIGURE_WORDS):
        hints.append("figure_candidate")
    if any(word.lower() in lowered for word in CURVE_WORDS):
        hints.append("trend_or_curve_candidate")
    return hints


def poppler_image_pages(pdf_path: Path, executable: str | None) -> dict[int, int]:
    if not executable:
        return {}
    result = subprocess.run(
        [executable, "-list", str(pdf_path)],
        check=False, capture_output=True, text=True, errors="replace",
    )
    pages: dict[int, int] = {}
    for line in result.stdout.splitlines():
        match = re.match(r"^\s*(\d+)\s+\d+\s+(?:image|smask)\b", line)
        if match:
            page = int(match.group(1))
            pages[page] = pages.get(page, 0) + 1
    return pages


def extract_with_poppler(pdf_path: Path, media_root: Path, page_records: list[dict[str, Any]],
                         candidate_id: str, root: Path, pdfimages_executable: str | None = None) -> list[dict[str, Any]]:
    """Extract page images without requiring Pillow in the application venv."""
    executable = pdfimages_executable or shutil.which("pdfimages")
    if not executable:
        return []
    media_root.mkdir(parents=True, exist_ok=True)
    assets: list[dict[str, Any]] = []
    with tempfile.TemporaryDirectory(prefix="zhanggui-pdfimages-") as temporary:
        temporary_prefix = Path(temporary) / "image"
        for page_record in page_records:
            page_number = int(page_record["page"])
            if not page_record["image_objects"]:
                continue
            subprocess.run(
                [executable, "-png", "-f", str(page_number), "-l", str(page_number),
                 str(pdf_path), str(temporary_prefix)],
                check=True, capture_output=True, text=True,
            )
            for source in sorted(Path(temporary).glob("image-*.png")):
                target = media_root / f"page-{page_number:04d}-{safe_name(source.stem)}.png"
                shutil.copy2(source, target)
                source.unlink()
                data = target.read_bytes()
                assets.append({
                    "asset_id": f"{candidate_id}:page:{page_number}:{target.stem}",
                    "asset_kind": "embedded_image_candidate",
                    "page": page_number,
                    "path": target.relative_to(root.parent).as_posix(),
                    "sha256": sha256_bytes(data),
                    "mime_type": "image/png",
                    "review_status": "unreviewed",
                })
    return assets


def acquire_candidate(candidate: dict[str, Any], root: Path, timeout: int, force: bool,
                      pdfimages_executable: str | None = None) -> dict[str, Any]:
    candidate_id = str(candidate.get("candidate_id") or "")
    product_id = str(candidate.get("product_id") or "")
    url = candidate.get("url")
    if not candidate_id or not product_id or not isinstance(url, str) or not url.startswith("https://"):
        raise ValueError("候选必须包含 HTTPS URL、candidate_id 和 product_id")

    product_root = root / product_id
    pdf_path = product_root / f"{safe_name(candidate_id)}.pdf"
    if pdf_path.exists() and not force:
        data = pdf_path.read_bytes()
        content_type = "application/pdf"
        download_status = "reused_existing"
    else:
        data, content_type = fetch_pdf(url, timeout)
        product_root.mkdir(parents=True, exist_ok=True)
        pdf_path.write_bytes(data)
        download_status = "downloaded"

    digest = sha256_bytes(data)
    reader = PdfReader(str(pdf_path))
    page_records: list[dict[str, Any]] = []
    media_records: list[dict[str, Any]] = []
    media_root = product_root / "media"
    executable = pdfimages_executable or shutil.which("pdfimages")
    poppler_pages = poppler_image_pages(pdf_path, executable)
    for page_number, page in enumerate(reader.pages, start=1):
        text = page.extract_text() or ""
        try:
            images = list(page.images)
        except Exception:
            images = []
        hints = page_hints(text, len(images))
        image_count = max(len(images), poppler_pages.get(page_number, 0))
        page_record = {
            "page": page_number,
            "text_chars": len(text),
            "text_excerpt": text_excerpt(text),
            "image_objects": image_count,
            "media_hints": page_hints(text, image_count),
        }
        page_records.append(page_record)
        if not images:
            continue
        media_root.mkdir(parents=True, exist_ok=True)
        for image_index, image in enumerate(images, start=1):
            image_data = bytes(image.data)
            image_name = safe_name(Path(str(getattr(image, "name", "image"))).stem)
            image_path = media_root / f"page-{page_number:04d}-{image_index:02d}-{image_name}.bin"
            image_path.write_bytes(image_data)
            media_records.append({
                "asset_id": f"{candidate_id}:page:{page_number}:image:{image_index}",
                "asset_kind": "embedded_image_candidate",
                "page": page_number,
                "path": image_path.relative_to(root.parent).as_posix(),
                "sha256": sha256_bytes(image_data),
                "mime_type": mimetypes.guess_type(str(getattr(image, "name", "")))[0],
                "review_status": "unreviewed",
            })

    if not media_records:
        media_records = extract_with_poppler(
            pdf_path, media_root, page_records, candidate_id, root, pdfimages_executable
        )

    return {
        "candidate_id": candidate_id,
        "product_id": product_id,
        "brand": candidate.get("brand"),
        "model": candidate.get("model"),
        "title": candidate.get("title"),
        "source_url": url,
        "path": pdf_path.relative_to(root.parent).as_posix(),
        "sha256": digest,
        "mime_type": content_type,
        "pages": len(reader.pages),
        "download_status": download_status,
        "review_status": "unreviewed",
        "publication_status": "not_published",
        "binding_status": "not_bound",
        "page_inspection": page_records,
        "media_assets": media_records,
    }


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--manifest", type=Path, default=Path(".deploy/p46-media/public-knowledge-candidates.json"))
    parser.add_argument("--product-id", action="append", default=[])
    parser.add_argument("--candidate-id", action="append", default=[])
    parser.add_argument("--output-root", type=Path, default=Path("知识库/source-query-seed/acquired"))
    parser.add_argument("--output", type=Path, default=Path(".deploy/p46-media/acquired-media-manifest.json"))
    parser.add_argument("--timeout", type=int, default=30)
    parser.add_argument("--pdfimages", type=Path, default=None,
                        help="可选的 Poppler pdfimages 可执行文件路径")
    parser.add_argument("--force", action="store_true")
    args = parser.parse_args()

    manifest = read_json(args.manifest)
    candidates = [item for item in manifest.get("candidates", []) if isinstance(item, dict)]
    selected_ids = set(args.candidate_id)
    selected_products = set(args.product_id)
    if not selected_ids and not selected_products:
        raise SystemExit("必须使用 --product-id 或 --candidate-id 明确选择资料")
    selected = [item for item in candidates if (
        item.get("candidate_id") in selected_ids or item.get("product_id") in selected_products
    ) and item.get("source_kind") == "public_url"
    and not item.get("source_blocked")
    and (str(item.get("candidate_id") or "").endswith(":official_manual_url")
         or ".pdf" in str(item.get("url") or "").lower())]
    if not selected:
        raise SystemExit("没有找到可获取的已选 HTTPS 公开 PDF 候选")

    records = []
    errors = []
    for candidate in selected:
        try:
            records.append(acquire_candidate(
                candidate, args.output_root, args.timeout, args.force,
                str(args.pdfimages) if args.pdfimages else None,
            ))
        except (OSError, ValueError, urllib.error.URLError) as error:
            errors.append({
                "candidate_id": candidate.get("candidate_id"),
                "product_id": candidate.get("product_id"),
                "error": f"{type(error).__name__}: {str(error)[:500]}",
            })

    existing_records: list[dict[str, Any]] = []
    existing_errors: list[dict[str, Any]] = []
    if args.output.exists():
        try:
            previous = read_json(args.output)
            existing_records = [item for item in previous.get("records", []) if isinstance(item, dict)]
            existing_errors = [item for item in previous.get("errors", []) if isinstance(item, dict)]
        except (OSError, ValueError):
            existing_records = []
            existing_errors = []
    selected_candidate_ids = {str(item.get("candidate_id") or "") for item in selected}
    merged_records = {
        str(item.get("candidate_id") or ""): item
        for item in existing_records
        if str(item.get("candidate_id") or "") not in selected_candidate_ids
    }
    merged_records.update({str(item.get("candidate_id") or ""): item for item in records})
    merged_errors = [
        item for item in existing_errors
        if str(item.get("candidate_id") or "") not in selected_candidate_ids
    ] + errors

    args.output.parent.mkdir(parents=True, exist_ok=True)
    payload = {
        "schema": "public-knowledge-acquired-media.v1",
        "generated_at": datetime.now(UTC).isoformat(),
        "review_required": True,
        "publication_required": True,
        "binding_required": True,
        "records": list(merged_records.values()),
        "errors": merged_errors,
    }
    args.output.write_text(json.dumps(payload, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    print(json.dumps({"output": str(args.output), "selected": len(selected), "acquired": len(records), "errors": len(errors)}, ensure_ascii=False))
    return 0 if records and not errors else 1


if __name__ == "__main__":
    raise SystemExit(main())
