"""Reconcile confirmed official-web records with product and catalog state."""

from __future__ import annotations

import argparse
import csv
import hashlib
import json
from datetime import date
from pathlib import Path


ROOT = Path(__file__).resolve().parents[1]
KB = ROOT / "知识库"
MANIFEST = KB / "official-web-import-draft.json"
MISSING = KB / "missing.json"
INDEX = KB / "all-220-catalog-index.csv"


def sha256(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as stream:
        for block in iter(lambda: stream.read(1024 * 1024), b""):
            digest.update(block)
    return digest.hexdigest()


def source_files() -> dict[str, Path]:
    result = {}
    for path in KB.glob("*/*/source.json"):
        source = json.loads(path.read_text(encoding="utf-8"))
        result[source["product_id"]] = path
    return result


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output", type=Path, default=ROOT / ".deploy" / "official-source-research" / "confirmed-web-reconciliation.json")
    args = parser.parse_args()

    manifest = json.loads(MANIFEST.read_text(encoding="utf-8"))
    records = {record["product_id"]: record for record in manifest.get("records", [])}
    paths = source_files()
    missing = json.loads(MISSING.read_text(encoding="utf-8"))
    catalog_rows = list(csv.DictReader(INDEX.open(encoding="utf-8-sig", newline="")))
    catalog_by_id = {row["product_id"]: row for row in catalog_rows}
    reconciled = []

    for product_id, record in sorted(records.items()):
        if record.get("status") != "confirmed" or record.get("source_type") != "official_web":
            continue
        web_path = ROOT / record["source_path"]
        source_path = paths.get(product_id)
        if source_path is None or not web_path.is_file():
            raise FileNotFoundError(f"confirmed official-web source is missing: {product_id}")
        source = json.loads(source_path.read_text(encoding="utf-8"))
        source["official_product_url"] = record["source_url"]
        source["blocked"] = False
        source["block_reason"] = None
        source_path.write_text(json.dumps(source, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
        record["sha256"] = sha256(web_path)
        record["ingest_eligible"] = True
        catalog = catalog_by_id.get(product_id)
        if catalog is not None:
            catalog["status"] = "官方网页已整理"
            catalog["note"] = "精确型号官方来源已核验；网页资料不是厂商PDF"
        before = len(missing)
        missing = [
            item for item in missing
            if not (
                item.get("category_id") == source.get("category_id")
                and item.get("brand") == source.get("brand")
                and item.get("name") == source.get("name")
            )
        ]
        reconciled.append({
            "product_id": product_id,
            "source_path": str(web_path.relative_to(ROOT)).replace("\\", "/"),
            "removed_missing_record": len(missing) != before,
        })

    manifest["research_date"] = date.today().isoformat()
    manifest["records"] = sorted(records.values(), key=lambda item: (item["category_id"], item["product_id"]))
    MANIFEST.write_text(json.dumps(manifest, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    MISSING.write_text(json.dumps(missing, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    with INDEX.open("w", encoding="utf-8-sig", newline="") as stream:
        writer = csv.DictWriter(stream, fieldnames=catalog_rows[0].keys())
        writer.writeheader()
        writer.writerows(catalog_rows)

    report = {
        "reconciled_count": len(reconciled),
        "removed_missing_count": sum(item["removed_missing_record"] for item in reconciled),
        "remaining_missing_records": len(missing),
        "items": reconciled,
    }
    args.output.parent.mkdir(parents=True, exist_ok=True)
    args.output.write_text(json.dumps(report, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    print(json.dumps(report, ensure_ascii=False))


if __name__ == "__main__":
    main()
