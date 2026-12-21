from __future__ import annotations

import json
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
KB = ROOT / "知识库"
MISSING = json.loads((KB / "missing.json").read_text(encoding="utf-8"))
OUT = KB / "demo-generated"
INDEX = {}
for line in (KB / "all-220-catalog-index.csv").read_text(encoding="utf-8-sig").splitlines()[1:]:
    fields = line.split(",")
    if len(fields) >= 4:
        INDEX[(fields[0], fields[2], fields[3])] = fields[1]

def main() -> None:
    manifest = []
    for item in MISSING:
        category = item.get("category_id")
        if category not in {"books", "clothing"}:
            continue
        product_id = item.get("product_id") or INDEX.get((category, item.get("brand", ""), item["name"]))
        if not product_id:
            continue
        directory = OUT / category / product_id
        directory.mkdir(parents=True, exist_ok=True)
        if category == "books":
            body = f"""# {item['name']}\n\n- 资料类型：演示知识资料\n- 书名：{item['name']}\n- 出版社：{item.get('brand') or '待核验'}\n- 作者：待网络书目核验，本资料不填入推测作者\n- 来源边界：本文件依据目录中的书名和出版社生成，用于毕业设计检索演示，不是出版社原版资料。\n\n## 内容简介\n\n本条目围绕《{item['name']}》建立检索入口。详细情节、人物、章节和作者信息应以正式出版物或可靠书目页面为准。\n\n## 读后感（演示文本）\n\n阅读《{item['name']}》时，可以从书名所指向的主题、人物处境和叙事视角展开理解。读者可结合自身经历思考作品如何呈现选择、关系、社会环境或个人成长。以上文字是用于 RAG 问答演示的概括性读后感，不应当当作原书摘录或权威评论。\n\n## 使用边界\n\n作者、ISBN、出版时间、定价和具体情节暂不作为事实回答；回答这些问题时应提示用户补充或核验来源。\n"""
        else:
            name = item["name"]
            material = "聚酯纤维/锦纶等常见功能面料（演示推断，需以吊牌为准）"
            body = f"""# {name}\n\n- 资料类型：演示知识资料\n- 品牌/商家：{item.get('brand') or '待核验'}\n- 商品名称：{name}\n- 材质：{material}\n- 来源边界：根据商品名称生成的演示推断，不是品牌官方说明，不代表真实成分或性能。\n\n## 商品描述（演示）\n\n{name}可作为服装商品检索样例。建议在问答中关注款式、季节、穿着场景、尺码和洗护信息。实际材质、填充物、克重、防水等级、UPF 值和尺码表必须以商家页面或服装吊牌为准。\n\n## 适用场景（演示）\n\n可按名称推测其适合日常通勤、休闲或户外等场景，但这是演示标签，不是质量或功能承诺。\n\n## 购买与售后\n\n商家信息、价格、库存、退换货规则和生产批次未核验。\n"""
        path = directory / "demo-knowledge.md"
        path.write_text(body, encoding="utf-8")
        manifest.append({"product_id": product_id, "sku_id": "sku-" + product_id, "category_id": category,
                         "title": f"{item.get('brand','')} {item['name']} 演示知识资料".strip(),
                         "path": str(path.relative_to(ROOT)).replace("\\", "/"),
                         "basis": "毕业设计演示资料；内容明确标注为演示或推断，不是官方资料。",
                         "kind": "demo_generated_markdown"})
    (KB / "demo-generated-manifest.json").write_text(json.dumps(manifest, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    print(f"generated={len(manifest)}")

if __name__ == "__main__":
    main()
