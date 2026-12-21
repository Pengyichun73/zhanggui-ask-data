"""Promote manually reviewed exact official product pages to confirmed status."""

from __future__ import annotations

import csv
import hashlib
import json
from pathlib import Path


ROOT = Path(__file__).resolve().parents[1]
KB = ROOT / "知识库"
MANIFEST_PATH = KB / "official-web-import-draft.json"
CATALOG_INDEX_PATH = KB / "all-220-catalog-index.csv"

REVIEWED = {
    "lululemon-align-pant-25": {
        "marker": "官方产品名为 lululemon Align High-Rise Pant 25。",
        "note": "官方页面明确 Align High-Rise Pant 25；不同颜色和面料版本保留页面边界",
    },
    "tnf-1996-retro-nuptse": {
        "marker": "Style NF0A3C8D",
        "note": "官方页面明确 Men's 1996 Retro Nuptse Jacket 和 Style NF0A3C8D",
    },
    "uniqlo-airism-cotton-tee": {
        "marker": "产品代码 E465185-000",
        "note": "官方页面明确 AIRism Cotton Oversized T-Shirt 和产品代码 E465185-000",
    },
}


def sha256(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as stream:
        for block in iter(lambda: stream.read(1024 * 1024), b""):
            digest.update(block)
    return digest.hexdigest()


def find_source(product_id: str) -> Path:
    for path in KB.glob("*/*/source.json"):
        source = json.loads(path.read_text(encoding="utf-8"))
        if source.get("product_id") == product_id:
            return path
    raise FileNotFoundError(product_id)


def main() -> None:
    manifest = json.loads(MANIFEST_PATH.read_text(encoding="utf-8"))
    records = {record["product_id"]: record for record in manifest.get("records", [])}
    catalog_rows = list(csv.DictReader(CATALOG_INDEX_PATH.open(encoding="utf-8-sig", newline="")))
    promoted = []
    for product_id, review in REVIEWED.items():
        record = records.get(product_id)
        if not record or record.get("status") not in {"found", "confirmed"}:
            raise RuntimeError(f"expected web record is unavailable: {product_id}")
        web_path = ROOT / record["source_path"].replace("/", "\\")
        body = web_path.read_text(encoding="utf-8")
        if review["marker"] not in body:
            raise RuntimeError(f"review marker is missing: {product_id}")
        body = body.replace("- 研究状态: `found`", "- 研究状态: `confirmed`", 1)
        web_path.write_text(body, encoding="utf-8")
        record["status"] = "confirmed"
        record["ingest_eligible"] = True
        record["sha256"] = sha256(web_path)
        source_path = find_source(product_id)
        source = json.loads(source_path.read_text(encoding="utf-8"))
        source["official_product_url"] = record["source_url"]
        source_path.write_text(json.dumps(source, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
        for row in catalog_rows:
            if row["product_id"] == product_id:
                row["status"] = "官方网页已整理"
                row["note"] = review["note"]
        promoted.append(product_id)
    manifest["records"] = sorted(records.values(), key=lambda item: (item["category_id"], item["product_id"]))
    MANIFEST_PATH.write_text(json.dumps(manifest, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    with CATALOG_INDEX_PATH.open("w", encoding="utf-8-sig", newline="") as stream:
        writer = csv.DictWriter(stream, fieldnames=catalog_rows[0].keys())
        writer.writeheader()
        writer.writerows(catalog_rows)
    print(json.dumps({"promoted": promoted, "manifest_records": len(records)}, ensure_ascii=False))


if __name__ == "__main__":
    main()
