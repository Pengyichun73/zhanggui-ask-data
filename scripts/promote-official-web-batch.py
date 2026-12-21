"""Promote reviewed official web captures without treating them as manuals."""

from __future__ import annotations

import argparse
import csv
import hashlib
import json
from datetime import date
from pathlib import Path


ROOT = Path(__file__).resolve().parents[1]
KB = ROOT / "知识库"
MANIFEST_PATH = KB / "official-web-import-draft.json"
INDEX_PATH = KB / "all-220-catalog-index.csv"


def sha256(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as stream:
        for block in iter(lambda: stream.read(1024 * 1024), b""):
            digest.update(block)
    return digest.hexdigest()


def source_path(product_id: str) -> Path:
    for path in KB.glob("*/*/source.json"):
        source = json.loads(path.read_text(encoding="utf-8"))
        if source.get("product_id") == product_id:
            return path
    raise FileNotFoundError(product_id)


def render(entry: dict, accessed_date: str, body: str) -> str:
    facts = "\n".join(f"- {fact}" for fact in entry.get("facts", []))
    source_type = entry.get("source_type", "official_web")
    if source_type == "official_corporate_filing":
        boundary_notice = "本文件整理官方公司文件中的相关事实，不是该商品的厂商原版用户手册。"
    else:
        boundary_notice = "本文件整理官方网页事实，不是厂商原版 PDF。"
    return (
        f"# {entry['title']}\n\n"
        f"- 研究状态: `{entry['status']}`\n"
        f"- 来源类型: `{source_type}`\n"
        f"- 官方来源: {entry['url']}\n"
        f"- 访问日期: {accessed_date}\n"
        f"- 资料边界: {boundary_notice}\n\n"
        "## 已核实事实\n\n"
        f"{facts}\n\n"
        "## 官方页面抓取正文\n\n"
        f"{body.rstrip()}\n\n"
        "## 型号边界与缺失项\n\n"
        f"{entry['boundary']}\n"
    )


def update_catalog_index(product_id: str, status: str) -> None:
    with INDEX_PATH.open(encoding="utf-8-sig", newline="") as stream:
        rows = list(csv.DictReader(stream))
    for row in rows:
        if row["product_id"] == product_id:
            row["status"] = "官方网页已整理"
            row["note"] = (
                "精确型号官方来源已核验；网页资料不是厂商PDF"
                if status == "confirmed"
                else "官方页面仅部分匹配目标型号；网页资料不是厂商PDF"
            )
    with INDEX_PATH.open("w", encoding="utf-8-sig", newline="") as stream:
        writer = csv.DictWriter(stream, fieldnames=rows[0].keys())
        writer.writeheader()
        writer.writerows(rows)


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--plan", type=Path, required=True)
    parser.add_argument("--research-root", type=Path, required=True)
    parser.add_argument("--access-date", default=date.today().isoformat())
    args = parser.parse_args()

    entries = json.loads(args.plan.read_text(encoding="utf-8"))
    manifest = json.loads(MANIFEST_PATH.read_text(encoding="utf-8"))
    records = {record["product_id"]: record for record in manifest.get("records", [])}
    promoted = []

    for entry in entries:
        capture_path = args.research_root / f"{entry['capture_id']}.json"
        capture = json.loads(capture_path.read_text(encoding="utf-8"))
        if capture.get("status") != 200:
            raise RuntimeError(f"official page was not fetched successfully: {entry['capture_id']}")
        body_path = args.research_root / entry["text_capture"]
        body = body_path.read_text(encoding="utf-8")
        product_source = source_path(entry["product_id"])
        source = json.loads(product_source.read_text(encoding="utf-8"))
        product_dir = product_source.parent
        output_path = product_dir / "official-web.md"
        output_path.write_text(render(entry, args.access_date, body), encoding="utf-8")
        source["official_product_url"] = entry["url"]
        product_source.write_text(json.dumps(source, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
        records[entry["product_id"]] = {
            "product_id": entry["product_id"],
            "category_id": entry["category_id"],
            "status": entry["status"],
            "source_type": entry.get("source_type", "official_web"),
            "source_path": str(output_path.relative_to(ROOT)).replace("\\", "/"),
            "source_url": entry["url"],
            "accessed_date": args.access_date,
            "sha256": sha256(output_path),
            "ingest_eligible": entry["status"] == "confirmed",
        }
        update_catalog_index(entry["product_id"], entry["status"])
        promoted.append(entry["product_id"])

    manifest["research_date"] = args.access_date
    manifest["records"] = sorted(records.values(), key=lambda record: (record["category_id"], record["product_id"]))
    MANIFEST_PATH.write_text(json.dumps(manifest, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    print(json.dumps({"promoted": promoted, "manifest_records": len(records)}, ensure_ascii=False))


if __name__ == "__main__":
    main()
