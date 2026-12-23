"""Build a reproducible catalog-to-published-knowledge evidence manifest."""

from __future__ import annotations

import json
from datetime import datetime
from pathlib import Path


ROOT = Path(__file__).resolve().parents[1]
KB = ROOT / "知识库"
EXCLUDED_PRODUCT_IDS = {
    "medela-harmony",
    "medela-solo",
    "medela-solo-hands-free",
    "medela-swing-maxi",
    "medela-swing-maxi-hands-free",
}


def source_for(product_id: str) -> dict:
    for path in KB.glob("*/*/source.json"):
        source = json.loads(path.read_text(encoding="utf-8"))
        if source.get("product_id") == product_id:
            return source
    raise FileNotFoundError(product_id)


def main() -> None:
    links = json.loads((ROOT / ".deploy" / "knowledge-upload" / "published-links.json").read_text(encoding="utf-8"))
    items = []
    for item in links["items"]:
        if item["product_id"] in EXCLUDED_PRODUCT_IDS:
            continue
        source = source_for(item["product_id"])
        items.append({
            "link_id": f"sku-{item['product_id']}-{item['document_id'][:8]}",
            "sku_id": item["sku_id"],
            "product_id": item["product_id"],
            "local_path": item["path"],
            "title": item["link_titles"][0] if item["link_titles"] else Path(item["path"]).name,
            "source_type": "official_pdf" if item["path"].endswith(".pdf") else "official_web_markdown",
            "source_url": source.get("official_manual_url") or source.get("official_product_url"),
            "document_id": item["document_id"],
            "revision_id": item["revision_id"],
            "status": item["status"],
            "chunk_count": item["chunk_count"],
            "embedded_chunks": item["embedded_chunks"],
            "indexed_chunks": item["indexed_chunks"],
            "confirmed_link": item["confirmed_link_count"] > 0,
            "basis": "以当前发布 revision、向量分块和 SKU 关联回读结果为准；商品原始来源边界保留在 local_path 的 source.json/notes.md 中。",
        })
    product_ids = {item["product_id"] for item in items}
    catalog = json.loads((KB / "catalog-220-import-v1.json").read_text(encoding="utf-8"))
    payload = {
        "schema_version": "catalog-knowledge-links.v1",
        "generated_at": datetime.now().astimezone().isoformat(),
        "catalog_batch_id": catalog["batch_id"],
        "catalog_scope": {"categories": len(catalog["categories"]), "products": len(catalog["products"]), "skus": len(catalog["skus"])},
        "evidence_scope": "只收录已确认并回读为 published 的资料；不收录 partial/found 网页、系列/组合 PDF 或失败资料。",
        "document_count": len(items),
        "linked_sku_count": len(product_ids),
        "published_count": sum(item["status"] == "published" for item in items),
        "chunked_count": sum(item["chunk_count"] > 0 for item in items),
        "embedded_count": sum(item["embedded_chunks"] > 0 for item in items),
        "indexed_count": sum(item["indexed_chunks"] > 0 for item in items),
        "links": items,
    }
    output = KB / "catalog-220-knowledge-links-v1.json"
    output.write_text(json.dumps(payload, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    summary = {key: payload[key] for key in ("catalog_scope", "document_count", "linked_sku_count", "published_count", "chunked_count", "embedded_count", "indexed_count")}
    summary["output"] = str(output)
    print(json.dumps(summary, ensure_ascii=False))


if __name__ == "__main__":
    main()
