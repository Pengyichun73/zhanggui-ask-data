import argparse
import csv
import json
from pathlib import Path

from zhanggui.knowledge.scope import model_codes, contains_code


def review(value: dict) -> list[dict]:
    documents = value["documents"]
    rows = []
    for sku in value["skus"]:
        candidates = [document for document in documents if any(contains_code(sku["sku_name"], code) for code in model_codes(document["title"]))]
        if candidates:
            status, reason = "candidate_requires_confirmation", "名称含已收录型号；仍需核对品牌、商品主体和资料适用性，不自动确认。"
        elif any(word in sku["sku_name"] for word in ("笔记本电脑", "路由器", "显示器")):
            status, reason = "needs_model", "只有通用商品类别，缺品牌及准确型号，不能关联具体手册。"
        else:
            status, reason = "no_evidence", "现有商品名称和已发布文档未提供可靠的型号关联依据。"
        rows.append({**sku, "status": status, "reason": reason,
                     "candidate_document_ids": " | ".join(document["document_id"] for document in candidates),
                     "candidate_titles": " | ".join(document["title"] for document in candidates)})
    return rows


def main():
    parser = argparse.ArgumentParser(description="只读盘点结果转为人工核对清单，不写业务映射")
    parser.add_argument("--inventory", type=Path, required=True)
    parser.add_argument("--output", type=Path, default=Path(".deploy/service-alignment-review"))
    args = parser.parse_args()
    value = json.loads(args.inventory.read_text(encoding="utf-8-sig"))
    rows = review(value)
    args.output.mkdir(parents=True, exist_ok=True)
    with (args.output / "sku-review.csv").open("w", encoding="utf-8-sig", newline="") as output:
        writer = csv.DictWriter(output, fieldnames=list(rows[0]) if rows else ["sku_id", "sku_name", "status"])
        writer.writeheader()
        writer.writerows(rows)
    with (args.output / "model-confirmation.csv").open("w", encoding="utf-8-sig", newline="") as output:
        writer = csv.DictWriter(output, fieldnames=["sku_id", "sku_name", "order_count", "brand_to_confirm", "model_to_confirm", "evidence_to_confirm"])
        writer.writeheader()
        writer.writerows({"sku_id": row["sku_id"], "sku_name": row["sku_name"], "order_count": row["order_count"],
                         "brand_to_confirm": "", "model_to_confirm": "", "evidence_to_confirm": ""}
                        for row in rows if row["status"] == "needs_model")
    catalog = [{**document, "model_codes": " | ".join(sorted(model_codes(document["title"])))} for document in value["documents"]]
    with (args.output / "document-catalog.csv").open("w", encoding="utf-8-sig", newline="") as output:
        writer = csv.DictWriter(output, fieldnames=list(catalog[0]) if catalog else ["document_id", "title"])
        writer.writeheader()
        writer.writerows(catalog)
    summary = {"sku_count": len(rows), "published_documents": len(catalog), "business_writes": 0,
               "existing_confirmed_mappings": sum(bool(row["confirmed"]) for row in value["existing_mappings"]),
               "statuses": {status: sum(row["status"] == status for row in rows) for status in ("candidate_requires_confirmation", "needs_model", "no_evidence")}}
    (args.output / "summary.json").write_text(json.dumps(summary, ensure_ascii=False, indent=2), encoding="utf-8")
    print(json.dumps(summary, ensure_ascii=False))


if __name__ == "__main__":
    main()
