"""Build an evidence-bounded product manifest from the 87 core PDF records."""

from __future__ import annotations

import hashlib
import json
import subprocess
from collections import Counter
from datetime import date
from pathlib import Path


ROOT = Path(__file__).resolve().parents[1]
KB = ROOT / "知识库"
OUTPUT_JSON = KB / "catalog-pdf-87-product-data-v1.json"
OUTPUT_MD = KB / "catalog-pdf-87-product-data-v1.md"
LINKS = KB / "catalog-220-knowledge-links-v1.json"
EXCLUDED_PRODUCT_IDS = {
    "medela-harmony",
    "medela-solo",
    "medela-solo-hands-free",
    "medela-swing-maxi",
    "medela-swing-maxi-hands-free",
}


def sha256(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as stream:
        for block in iter(lambda: stream.read(1024 * 1024), b""):
            digest.update(block)
    return digest.hexdigest()


def pdf_pages(path: Path) -> int | None:
    try:
        result = subprocess.run(
            ["pdfinfo", str(path)],
            check=True,
            capture_output=True,
            text=True,
            encoding="utf-8",
            errors="replace",
        )
    except (OSError, subprocess.CalledProcessError):
        return None
    for line in result.stdout.splitlines():
        if line.startswith("Pages:"):
            try:
                return int(line.split(":", 1)[1].strip())
            except ValueError:
                return None
    return None


def read_json(path: Path) -> dict:
    return json.loads(path.read_text(encoding="utf-8"))


def source_records() -> dict[str, dict]:
    records = {}
    for source_path in sorted(KB.glob("*/*/source.json")):
        source = read_json(source_path)
        if source["product_id"] in EXCLUDED_PRODUCT_IDS:
            continue
        source["local_dir"] = source_path.parent.relative_to(ROOT).as_posix()
        records[source["product_id"]] = source
    return records


def link_map() -> dict[str, list[dict]]:
    payload = read_json(LINKS)
    result: dict[str, list[dict]] = {}
    for link in payload.get("links", []):
        result.setdefault(link["product_id"], []).append(link)
    return result


def record_for(product_id: str, source: dict, path: Path, evidence_kind: str, links: dict[str, list[dict]]) -> dict:
    product_links = links.get(product_id, [])
    current_published = [link for link in product_links if link.get("status") == "published"]
    actual_sha = sha256(path)
    declared_sha = source.get("manual_sha256") if path.name == "manual.pdf" else None
    return {
        "product_id": product_id,
        "sku_id": f"sku-{product_id}",
        "category_id": source["category_id"],
        "brand": source["brand"],
        "name": source["name"],
        "model_code": source.get("model_code") or source["name"],
        "local_path": path.relative_to(ROOT).as_posix(),
        "filename": path.name,
        "evidence_kind": evidence_kind,
        "pages": pdf_pages(path),
        "sha256": actual_sha,
        "declared_sha256": declared_sha,
        "sha256_matches_source": declared_sha is None or declared_sha == actual_sha,
        "current_published_links": [
            {
                "document_id": link.get("document_id"),
                "revision_id": link.get("revision_id"),
                "source_type": link.get("source_type"),
                "local_path": link.get("local_path"),
            }
            for link in current_published
        ],
        "binding_status": (
            "published_link_available"
            if current_published
            else "local_pdf_without_current_published_link"
            if evidence_kind == "single_product_manual"
            else "review_required_before_model_binding"
        ),
    }


def build_records(sources: dict[str, dict], links: dict[str, list[dict]]) -> tuple[list[dict], list[dict]]:
    records = []
    supplemental = []
    for product_id, source in sorted(sources.items()):
        directory = ROOT / source["local_dir"]
        manual = directory / "manual.pdf"
        if manual.is_file():
            records.append(record_for(product_id, source, manual, "single_product_manual", links))
        for path in sorted(directory.glob("series_*.pdf")):
            records.append(record_for(product_id, source, path, "series_or_combination_review", links))
        upgrade = directory / "official-upgrade-guide.pdf"
        if upgrade.is_file():
            supplemental.append(record_for(product_id, source, upgrade, "official_supplemental_upgrade_guide", links))
    return records, supplemental


def write_markdown(payload: dict) -> None:
    summary = payload["summary"]
    lines = [
        "# 87 份核心 PDF 商品数据清单",
        "",
        f"- 生成日期：{payload['generated_at']}",
        f"- 核心 PDF 总数：{summary['core_pdf_count']}",
        f"- 单型号手册：{summary['single_product_manual_count']}",
        f"- 系列/组合 review PDF：{summary['series_or_combination_review_count']}",
        f"- 范围外补充升级指南：{summary['out_of_scope_supplemental_count']}",
        f"- 已有当前发布关联的单型号商品：{summary['single_product_with_current_published_link']}",
        f"- 本地有 PDF 但缺当前发布关联的单型号商品：{summary['single_product_without_current_published_link']}",
        "",
        "## 绑定规则",
        "",
        "单型号 manual.pdf 只有在商品身份、型号和当前发布关联都明确时，才标记为 published_link_available。系列/组合 review PDF 与补充升级指南只保留为资料候选，不拆分成多个单型号商品，也不直接建立确认关联。",
        "",
        "## 单型号商品",
        "",
        "| 商品 | 品牌 | 型号 | 本地文件 | 页数 | 当前发布关联 | 状态 |",
        "| --- | --- | --- | --- | ---: | ---: | --- |",
    ]
    for row in payload["records"]:
        if row["evidence_kind"] != "single_product_manual":
            continue
        lines.append(
            f"| {row['name']} | {row['brand']} | {row['model_code']} | `{row['local_path']}` | "
            f"{row['pages'] or '?'} | {len(row['current_published_links'])} | {row['binding_status']} |"
        )
    lines.extend(["", "## 待人工复核资料", ""])
    for row in payload["records"]:
        if row["evidence_kind"] == "single_product_manual":
            continue
        lines.append(
            f"- `{row['local_path']}`：{row['brand']} {row['name']}（{row['model_code']}），"
            f"{row['evidence_kind']}，{row['binding_status']}。"
        )
    lines.append("")
    OUTPUT_MD.write_text("\n".join(lines), encoding="utf-8")


def main() -> None:
    sources = source_records()
    links = link_map()
    records, supplemental = build_records(sources, links)
    kinds = Counter(row["evidence_kind"] for row in records)
    manuals = [row for row in records if row["evidence_kind"] == "single_product_manual"]
    payload = {
        "schema_version": "catalog-pdf-product-data.v1",
        "generated_at": f"{date.today().isoformat()}T00:00:00+08:00",
        "source_scope": {
            "knowledge_root": "知识库",
            "catalog_index": "知识库/all-220-catalog-index.csv",
            "published_link_index": "知识库/catalog-220-knowledge-links-v1.json",
            "core_definition": "81 份单型号 manual.pdf、6 份 series_*.pdf；official-upgrade-guide.pdf 单独列为范围外补充资料",
        },
        "summary": {
            "core_pdf_count": len(records),
            "single_product_manual_count": kinds["single_product_manual"],
            "series_or_combination_review_count": kinds["series_or_combination_review"],
            "out_of_scope_supplemental_count": len(supplemental),
            "single_product_catalog_count": len(manuals),
            "single_product_with_current_published_link": sum(bool(row["current_published_links"]) for row in manuals),
            "single_product_without_current_published_link": sum(not row["current_published_links"] for row in manuals),
            "sha256_mismatch_count": sum(not row["sha256_matches_source"] for row in manuals),
        },
        "records": records,
        "out_of_scope_supplemental_records": supplemental,
    }
    OUTPUT_JSON.write_text(json.dumps(payload, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    write_markdown(payload)
    print(json.dumps({"json": str(OUTPUT_JSON), "markdown": str(OUTPUT_MD), **payload["summary"]}, ensure_ascii=False))


if __name__ == "__main__":
    main()
