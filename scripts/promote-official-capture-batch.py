"""Promote reviewed official HTML captures into attributed product Markdown."""

from __future__ import annotations

import hashlib
import json
import argparse
from datetime import datetime
from pathlib import Path


ROOT = Path(__file__).resolve().parents[1]
KB = ROOT / "知识库"
MANIFEST_PATH = KB / "official-web-import-draft.json"
PHASE13_CAPTURE_DIR = ROOT / ".deploy" / "official-source-research" / "phase13-mother-baby"
PHASE14_CAPTURE_DIR = ROOT / ".deploy" / "official-source-research" / "phase14-mother-baby"
PHASE17_CAPTURE_DIR = ROOT / ".deploy" / "official-source-research" / "phase12-hardware"

PHASE13_BATCH = [
    {
        "capture_id": "pigeon-peach-leaf-lotion-ia171",
        "product_id": "pigeon-peach-leaf-lotion-200ml",
        "category_id": "mother-baby",
        "title": "贝亲 婴儿桃叶精华爽身露 200ml",
        "url": "https://pigeon.cn/productalbum/index.php?a=detail&code=IA171",
        "status": "confirmed",
        "facts": [
            "官方页面标出货号 IA171。",
            "页面标题和正文均标出婴儿爽身露 200ml。",
            "页面描述含桃叶和芦荟精华、弱酸性、低刺激、清爽不粘腻。",
            "页面给出浴后或出汗后涂抹使用说明。",
        ],
        "boundary": "资料只对应贝亲货号 IA171 的 200ml 商品；页面没有提供完整成分比例、包装图片原文件或独立 PDF 手册。",
    },
    {
        "capture_id": "pigeon-ppsu-bottle-aa273",
        "product_id": "pigeon-ppsu-bottle-240ml",
        "category_id": "mother-baby",
        "title": "贝亲 自然实感第3代宽口径 PPSU 奶瓶 240ml",
        "url": "https://www.pigeon.cn/product/detail.html?c=hot&code=AA273",
        "status": "partial",
        "facts": [
            "官方页面标出货号 AA273。",
            "页面标题明确为自然实感第3代宽口径 PPSU 奶瓶 240ml，并标出 M 号奶嘴。",
            "页面正文描述防胀气系统、易握瓶身和食品接触用硅橡胶等信息。",
        ],
        "boundary": "官方页面明确对应 AA273 双把手彩绘款；当前目录名称没有登记双把手和彩绘变体，因此只能作为部分匹配资料，不能泛化到所有 240ml 无柄款。",
    },
]

PHASE14_BATCH = [
    {
        "capture_id": "purcotton-baby-tissue-100-official",
        "product_id": "purcotton-baby-tissue-100",
        "category_id": "mother-baby",
        "title": "全棉时代 婴儿纯棉柔巾 100抽/包",
        "url": "https://www.purcotton.com/yingerchunmianroujin/297.html",
        "status": "confirmed",
        "facts": [
            "官方页面标题对应婴儿纯棉柔巾袋装。",
            "页面规格为 11×20cm、100抽/包、6包/套。",
            "页面适用人群标为新生儿，并给出物料号 800-001874-01。",
        ],
        "boundary": "资料对应全棉时代物料号 800-001874-01 的袋装商品；页面展示 6包/套组合，不将规格泛化到其他包装数量或其他柔巾型号。",
    },
    {
        "capture_id": "kao-merries-diaper-m-64-official",
        "product_id": "kao-merries-diaper-m",
        "category_id": "mother-baby",
        "title": "花王妙而舒 婴儿纸尿裤 M号",
        "url": "https://www.kao.com/cn/products/merries/mrs_airthrew_ml_01/",
        "status": "confirmed",
        "facts": [
            "花王中国官方产品页标题对应进口花王妙而舒婴儿纸尿裤 M号64片。",
            "页面明确标出 M号和64片包装。",
            "页面介绍三层透气设计、柔软贴合和吸收芯体等产品特点。",
        ],
        "boundary": "资料只对应该官方页面的进口妙而舒 M号64片包装；不外推到其他片数、尺码、系列或国产版本。",
    },
    {
        "capture_id": "songda-camellia-cream-official",
        "product_id": "songda-camellia-cream-50g",
        "category_id": "mother-baby",
        "title": "松达 婴儿山茶油霜",
        "url": "https://www.51songda.com/product/detail/28.html",
        "status": "partial",
        "facts": [
            "松达官方页面对应婴儿山茶油霜。",
            "页面描述山茶油霜的日常护理、温和低刺激和易推开等信息。",
        ],
        "boundary": "页面没有确认目录商品的 50g 包装或具体 SKU，因此不能把该页面当作 50g 精确规格证据。",
    },
]

PHASE17_BATCH = [
    {
        "capture_id": "asus-rog-strix-scar16-g635-service-page",
        "product_id": "asus-rog-strix-scar16-g635",
        "category_id": "laptops",
        "title": "ASUS ROG 枪神 9 超竞版 (G635)",
        "url": "https://rog.asus.com/laptops/rog-strix/rog-strix-scar-16-2025/helpdesk_service_guide/",
        "status": "confirmed",
        "facts": [
            "ROG 官方支持页标题明确为 ROG Strix SCAR 16 (2025) G635。",
            "页面提供该型号的 Features、Tech Specs、Awards、Gallery 和 Support 入口。",
            "页面说明注册设备后可管理保修、技术支持和维修状态。",
        ],
        "boundary": "资料只对应 ROG Strix SCAR 16 (2025) G635 官方支持页；当前抓取内容没有直接提供单独 PDF 手册，不外推到其他 SCAR 16 代际或配置。",
    },
]


def sha256(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as stream:
        for block in iter(lambda: stream.read(1024 * 1024), b""):
            digest.update(block)
    return digest.hexdigest()


def resolve_capture_path(value: str) -> Path:
    path = Path(value)
    return path if path.is_absolute() else ROOT / path


def render(record: dict[str, object], accessed_date: str, body: str) -> str:
    facts = "\n".join(f"- {fact}" for fact in record["facts"])
    return (
        f"# {record['title']}\n\n"
        f"- 研究状态: `{record['status']}`\n"
        "- 来源类型: `official_web`\n"
        f"- 官方来源: {record['url']}\n"
        f"- 访问日期: {accessed_date}\n"
        "- 资料边界: 本文件整理官方网页事实，不是厂商原版 PDF。\n\n"
        "## 已核实事实\n\n"
        f"{facts}\n\n"
        "## 官方页面抓取正文\n\n"
        f"{body.rstrip()}\n\n"
        "## 型号边界与缺失项\n\n"
        f"{record['boundary']}\n"
    )


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--phase", choices=("phase13", "phase14", "phase17"), required=True)
    args = parser.parse_args()
    batches = {"phase13": (PHASE13_BATCH, PHASE13_CAPTURE_DIR), "phase14": (PHASE14_BATCH, PHASE14_CAPTURE_DIR), "phase17": (PHASE17_BATCH, PHASE17_CAPTURE_DIR)}
    batch, capture_dir = batches[args.phase]
    manifest = json.loads(MANIFEST_PATH.read_text(encoding="utf-8"))
    records = {record["product_id"]: record for record in manifest.get("records", [])}
    promoted = []
    for record in batch:
        capture = json.loads((capture_dir / f"{record['capture_id']}.json").read_text(encoding="utf-8"))
        if capture.get("status") != 200:
            raise RuntimeError(f"official page was not fetched successfully: {record['capture_id']}")
        marker_presence = capture.get("marker_presence", {})
        if not all(marker_presence.values()):
            raise RuntimeError(f"official page markers are incomplete: {record['capture_id']}")
        text_path = resolve_capture_path(capture["text_path"])
        body = text_path.read_text(encoding="utf-8")
        accessed_date = capture["accessed_at"][:10]
        product_dir = KB / str(record["category_id"]) / str(record["product_id"])
        output_path = product_dir / "official-web.md"
        output_path.write_text(render(record, accessed_date, body), encoding="utf-8")
        metadata_path = product_dir / "source.json"
        metadata = json.loads(metadata_path.read_text(encoding="utf-8"))
        metadata["official_product_url"] = record["url"]
        metadata_path.write_text(json.dumps(metadata, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
        records[record["product_id"]] = {
            "product_id": record["product_id"],
            "category_id": record["category_id"],
            "status": record["status"],
            "source_type": "official_web",
            "source_path": str(output_path.relative_to(ROOT)).replace("\\", "/"),
            "source_url": record["url"],
            "accessed_date": accessed_date,
            "sha256": sha256(output_path),
            "ingest_eligible": record["status"] == "confirmed",
        }
        promoted.append(record["product_id"])
    manifest["research_date"] = datetime.now().astimezone().date().isoformat()
    manifest["records"] = sorted(records.values(), key=lambda item: (item["category_id"], item["product_id"]))
    MANIFEST_PATH.write_text(json.dumps(manifest, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    print(json.dumps({"promoted": promoted, "manifest_records": len(records)}, ensure_ascii=False))


if __name__ == "__main__":
    main()
