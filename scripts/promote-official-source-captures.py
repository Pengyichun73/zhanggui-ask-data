"""Promote reviewed official source captures into product knowledge records."""

from __future__ import annotations

import argparse
import csv
import hashlib
import json
import shutil
import subprocess
from datetime import date
from pathlib import Path


ROOT = Path(__file__).resolve().parents[1]
KB = ROOT / "知识库"


def sha256(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as stream:
        for block in iter(lambda: stream.read(1024 * 1024), b""):
            digest.update(block)
    return digest.hexdigest()


def pages(path: Path) -> int:
    result = subprocess.run(
        ["pdfinfo", "-enc", "UTF-8", str(path)],
        capture_output=True,
        encoding="utf-8",
        errors="replace",
        check=True,
    )
    for line in result.stdout.splitlines():
        if line.startswith("Pages:"):
            return int(line.split(":", 1)[1].strip())
    raise RuntimeError(f"PDF page count unavailable: {path}")


def source_path(product_id: str) -> Path:
    for path in KB.rglob("source.json"):
        if json.loads(path.read_text(encoding="utf-8")).get("product_id") == product_id:
            return path
    raise FileNotFoundError(product_id)


def write_web(path: Path, title: str, url: str, accessed: str, body: str, scope: str) -> None:
    path.write_text(
        f"# {title}\n\n"
        "- 研究状态: `confirmed`\n"
        "- 来源类型: `official_web`\n"
        f"- 官方来源: {url}\n"
        f"- 访问日期: {accessed}\n"
        "- 资料边界: 本文件由官方网页正文整理为 Markdown，不是厂商原版 PDF。\n\n"
        "## 官方网页正文\n\n"
        f"{body.rstrip()}\n\n"
        "## 型号边界\n\n"
        f"{scope}\n",
        encoding="utf-8",
    )


def update_catalog_index(product_id: str, status: str, metadata: dict) -> None:
    index_path = KB / "all-220-catalog-index.csv"
    with index_path.open(encoding="utf-8-sig", newline="") as stream:
        rows = list(csv.DictReader(stream))
    for row in rows:
        if row["product_id"] != product_id:
            continue
        row["status"] = status
        if status == "官方网页已整理":
            row["note"] = "精确型号官方来源已核验；网页资料不是厂商PDF"
        elif status == "官方补充PDF已整理":
            row["note"] = "精确型号官方升级/说明资料；不是完整 manual.pdf"
        else:
            row["note"] = "精确型号官方用户指南"
        if status == "PDF已下载":
            row["sha256"] = metadata["manual_sha256"]
            row["pages"] = str(metadata["manual_pages"])
            row["manual_url"] = metadata["official_manual_url"]
    with index_path.open("w", encoding="utf-8-sig", newline="") as stream:
        writer = csv.DictWriter(stream, fieldnames=rows[0].keys())
        writer.writeheader()
        writer.writerows(rows)


def remove_missing(source: dict) -> None:
    path = KB / "missing.json"
    records = json.loads(path.read_text(encoding="utf-8"))
    records = [
        record for record in records
        if not (
            record.get("category_id") == source.get("category_id")
            and record.get("brand") == source.get("brand")
            and record.get("name") == source.get("name")
        )
    ]
    path.write_text(json.dumps(records, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")


def update_web_manifest(source: dict, directory: Path, url: str, accessed: str) -> None:
    path = KB / "official-web-import-draft.json"
    manifest = json.loads(path.read_text(encoding="utf-8"))
    records = {record["product_id"]: record for record in manifest.get("records", [])}
    web_path = directory / "official-web.md"
    records[source["product_id"]] = {
        "product_id": source["product_id"],
        "category_id": source["category_id"],
        "status": "confirmed",
        "source_type": "official_web",
        "source_path": str(web_path.relative_to(ROOT)).replace("\\", "/"),
        "source_url": url,
        "accessed_date": accessed,
        "sha256": sha256(web_path),
        "ingest_eligible": True,
    }
    manifest["research_date"] = accessed
    manifest["records"] = sorted(records.values(), key=lambda record: (record["category_id"], record["product_id"]))
    path.write_text(json.dumps(manifest, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")


def write_supplement_manifest(
    directory: Path,
    source: dict,
    entry: dict,
    accessed: str,
    target: Path,
    digest: str,
    page_count: int,
) -> None:
    payload = {
        "product_id": source["product_id"],
        "category_id": source["category_id"],
        "source_type": "official_supplement_pdf",
        "source_url": entry["source_url"],
        "accessed_date": accessed,
        "local_path": str(target.relative_to(ROOT)).replace("\\", "/"),
        "original_filename": Path(entry["pdf_capture"]).name,
        "sha256": digest,
        "pages": page_count,
        "scope": entry["scope"],
    }
    (directory / "official-supplement.json").write_text(
        json.dumps(payload, ensure_ascii=False, indent=2) + "\n", encoding="utf-8"
    )


def promote(entry: dict, research_root: Path, accessed: str) -> dict:
    source_file = source_path(entry["product_id"])
    source = json.loads(source_file.read_text(encoding="utf-8"))
    directory = source_file.parent
    source["official_product_url"] = entry["source_url"]
    if entry["kind"] != "official_supplement_pdf":
        source["blocked"] = False
        source["block_reason"] = None
    body = ""
    if entry["kind"] != "official_supplement_pdf":
        text_capture = research_root / entry["text_capture"]
        body = text_capture.read_text(encoding="utf-8") if text_capture.is_file() else ""
        write_web(directory / "official-web.md", entry["title"], entry["source_url"], accessed, body, entry["scope"])
    if entry["kind"] == "official_manual_pdf":
        capture = research_root / entry["pdf_capture"]
        if not capture.is_file() or not capture.read_bytes().startswith(b"%PDF-"):
            raise ValueError(f"official PDF capture unavailable: {capture}")
        target = directory / "manual.pdf"
        shutil.copyfile(capture, target)
        digest = sha256(target)
        source.update(official_manual_url=entry["manual_url"], manual_sha256=digest, manual_pages=pages(target))
        (directory / "manual.sha256.txt").write_text(digest + "\n", encoding="utf-8")
        notes = (
            f"# {source['brand']} {source['name']}\n\n"
            "- 状态: 已取得精确型号官方 PDF\n"
            f"- 官方来源: {entry['manual_url']}\n"
            f"- 来源页面: {entry['source_url']}\n"
            f"- 访问日期: {accessed}\n"
            f"- 页数: {source['manual_pages']}\n"
            f"- SHA-256: {digest}\n"
            f"- 型号边界: {entry['scope']}\n"
        )
        status = "PDF已下载"
        result = {"product_id": source["product_id"], "kind": entry["kind"], "pages": source["manual_pages"], "sha256": digest}
    elif entry["kind"] == "official_supplement_pdf":
        capture = research_root / entry["pdf_capture"]
        if not capture.is_file() or not capture.read_bytes().startswith(b"%PDF-"):
            raise ValueError(f"official supplement PDF capture unavailable: {capture}")
        target = directory / entry.get("target_filename", "official-supplement.pdf")
        shutil.copyfile(capture, target)
        digest = sha256(target)
        page_count = pages(target)
        write_supplement_manifest(directory, source, entry, accessed, target, digest, page_count)
        notes = (
            f"# {source['brand']} {source['name']}\n\n"
            "- 状态: 已取得精确型号官方补充 PDF\n"
            f"- 官方来源: {entry['source_url']}\n"
            f"- 访问日期: {accessed}\n"
            f"- 原始文件: {entry.get('target_filename', 'official-supplement.pdf')}\n"
            f"- 页数: {page_count}\n"
            f"- SHA-256: {digest}\n"
            f"- 型号边界: {entry['scope']}\n"
            "- 资料边界: 这是官方升级/说明资料，不是完整用户手册，不能改名为 manual.pdf。\n"
        )
        status = "官方补充PDF已整理"
        result = {"product_id": source["product_id"], "kind": entry["kind"], "pages": page_count, "sha256": digest}
    else:
        notes = (
            f"# {source['brand']} {source['name']}\n\n"
            "- 状态: 已取得精确型号官方规格或说明网页\n"
            f"- 官方来源: {entry['source_url']}\n"
            f"- 访问日期: {accessed}\n"
            "- 来源类型: `official_web`\n"
            f"- 型号边界: {entry['scope']}\n"
        )
        status = "官方网页已整理"
        result = {"product_id": source["product_id"], "kind": entry["kind"], "characters": len(body)}
    source_file.write_text(json.dumps(source, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    (directory / "notes.md").write_text(notes, encoding="utf-8")
    update_catalog_index(source["product_id"], status, source)
    if entry["kind"] != "official_supplement_pdf":
        update_web_manifest(source, directory, entry["source_url"], accessed)
        remove_missing(source)
    return result


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--plan", type=Path, required=True)
    parser.add_argument("--research-root", type=Path, required=True)
    args = parser.parse_args()
    accessed = date.today().isoformat()
    entries = json.loads(args.plan.read_text(encoding="utf-8"))
    results = [promote(entry, args.research_root, accessed) for entry in entries]
    print(json.dumps({"promoted": results, "remaining_missing_records": len(json.loads((KB / "missing.json").read_text(encoding="utf-8")))}, ensure_ascii=False))


if __name__ == "__main__":
    main()
