"""Build a name-and-model-only catalog increment for the 220 local candidates."""

from __future__ import annotations

import json
from pathlib import Path


ROOT = Path(__file__).resolve().parents[1]
KB = ROOT / "知识库"
OUTPUT = KB / "catalog-220-import-v1.json"
EXCLUDED_PRODUCT_IDS = {
    "medela-harmony",
    "medela-solo",
    "medela-solo-hands-free",
    "medela-swing-maxi",
    "medela-swing-maxi-hands-free",
}

CATEGORY_NAMES = {
    "beauty": "美妆",
    "books": "图书",
    "clothing": "服装",
    "digital": "数码",
    "food": "食品",
    "furniture": "家具",
    "laptops": "笔记本电脑",
    "monitors": "显示器",
    "mother-baby": "母婴",
    "routers": "路由器",
    "sports": "运动户外",
}


def main() -> None:
    rows = []
    for source_path in sorted(KB.glob("*/*/source.json")):
        source = json.loads(source_path.read_text(encoding="utf-8"))
        if source["product_id"] in EXCLUDED_PRODUCT_IDS:
            continue
        rows.append({
            "product_id": source["product_id"],
            "category_id": source["category_id"],
            "brand": source["brand"],
            "name": source["name"],
            "model_code": source.get("model_code") or source["name"],
            "status": (
                "PDF已下载"
                if (source_path.parent / "manual.pdf").is_file()
                else "官方网页已整理"
                if (source_path.parent / "official-web.md").is_file()
                else "待补资料"
            ),
            "sha256": source.get("manual_sha256") or "",
        })
    categories = [
        {"id": category_id, "parent_id": None, "name": name, "slug": category_id}
        for category_id, name in CATEGORY_NAMES.items()
    ]
    products = []
    skus = []
    for row in rows:
        product_id = row["product_id"]
        category_id = row["category_id"]
        status = row["status"] or "待补资料"
        local_dir = f"知识库/{category_id}/{product_id}"
        products.append(
            {
                "id": product_id,
                "category_id": category_id,
                "brand": row["brand"],
                "name": row["name"],
                "series": None,
                "description": f"本地知识库目录登记；资料状态：{status}。规格、图片和型号边界以已核验来源为准。",
            }
        )
        model_code = row["model_code"] or row["name"]
        source_note = (
            f"来源于 all-220-catalog-index.csv；目录路径：{local_dir}；"
            f"当前资料状态：{status}；本批次只登记商品名称和型号，不推断规格。"
        )
        if row["sha256"]:
            source_note += f" 已有本地资料 SHA-256：{row['sha256']}。"
        skus.append(
            {
                "id": f"sku-{product_id}",
                "product_id": product_id,
                "model_code": model_code,
                "variant_label": None,
                "catalog_version": 1,
                "source_title": "本地知识库商品索引 2026-12-20",
                "source_url": None,
                "source_note": source_note,
                "image_path": None,
                "image_source_url": None,
                "image_license": None,
            }
        )
    payload = {
        "schema_version": "catalog-import.v1",
        "batch_id": "kb-catalog-220-20261221",
        "categories": categories,
        "products": products,
        "skus": skus,
        "attributes": [],
        "values": [],
        "documents": [],
        "legacy_links": [],
    }
    OUTPUT.write_text(json.dumps(payload, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    print(json.dumps({"output": str(OUTPUT), "categories": len(categories), "products": len(products), "skus": len(skus)}, ensure_ascii=False))


if __name__ == "__main__":
    main()
