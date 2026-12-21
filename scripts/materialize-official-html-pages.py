"""Materialize server-rendered official product pages as attributed Markdown."""

from __future__ import annotations

import hashlib
import json
import subprocess
import tempfile
import urllib.request
from datetime import date
from pathlib import Path


ROOT = Path(__file__).resolve().parents[1]
KB = ROOT / "知识库"
MANIFEST_PATH = KB / "official-web-import-draft.json"
ACCESS_DATE = date.today().isoformat()

PAGES = [
    {
        "category_id": "digital",
        "product_id": "huawei-matepad-11-5-2026",
        "title": "HUAWEI MatePad 11.5 2026",
        "url": "https://consumer.huawei.com/cn/tablets/matepad-11-5-2026/specs/",
        "status": "confirmed",
        "boundary": "页面标题和规格页均明确对应 HUAWEI MatePad 11.5 2026；仅记录该页面公开的版本、颜色和规格，不外推到其他 MatePad 11.5 代际。",
    },
    {
        "category_id": "digital",
        "product_id": "huawei-matepad-11-5-s",
        "title": "HUAWEI MatePad 11.5 S",
        "url": "https://consumer.huawei.com/cn/tablets/matepad-11-5-s-2025/",
        "status": "confirmed",
        "boundary": "页面标题明确对应 HUAWEI MatePad 11.5 S；不将该页面规格合并到 MatePad 11.5 2026 或其他 MatePad 11.5 型号。",
    },
    {
        "category_id": "digital",
        "product_id": "huawei-matepad-mini",
        "title": "HUAWEI MatePad Mini",
        "url": "https://consumer.huawei.com/cn/tablets/matepad-mini/",
        "status": "confirmed",
        "boundary": "页面标题明确对应 HUAWEI MatePad Mini；仅记录该型号页面内容，不推断具体销售版本之外的配置。",
    },
    {
        "category_id": "digital",
        "product_id": "huawei-matepad-pro-max",
        "title": "HUAWEI MatePad Pro Max",
        "url": "https://consumer.huawei.com/cn/tablets/matepad-pro-max/",
        "status": "confirmed",
        "boundary": "页面标题明确对应 HUAWEI MatePad Pro Max；不将页面内容泛化到 MatePad Pro 12.2 或其他 Pro 系列型号。",
    },
    {
        "category_id": "laptops",
        "product_id": "huawei-matebook-fold-ultimate",
        "title": "HUAWEI MateBook Fold 非凡大师",
        "url": "https://consumer.huawei.com/cn/harmonyos-computer/matebook-fold-ultimate-design/",
        "status": "confirmed",
        "boundary": "页面标题明确对应 HUAWEI MateBook Fold 非凡大师；仅记录该页面公开的产品与规格信息，不推断其他 MateBook Fold 版本。",
    },
    {
        "category_id": "laptops",
        "product_id": "huawei-matebook-pro-s",
        "title": "HUAWEI MateBook Pro S",
        "url": "https://consumer.huawei.com/cn/harmonyos-computer/matebook-pro-s/",
        "status": "confirmed",
        "boundary": "页面标题明确对应 HUAWEI MateBook Pro S；不将页面规格合并到 MateBook X、MateBook GT 或其他 MateBook 型号。",
    },
]


def fetch(url: str) -> bytes:
    request = urllib.request.Request(
        url,
        headers={"User-Agent": "Mozilla/5.0 (knowledge-source-materializer)"},
    )
    with urllib.request.urlopen(request, timeout=60) as response:
        if response.status != 200:
            raise RuntimeError(f"official page returned HTTP {response.status}: {url}")
        return response.read()


def html_to_markdown(html: bytes) -> str:
    with tempfile.TemporaryDirectory(prefix="zg-official-page-") as temp_dir:
        html_path = Path(temp_dir) / "page.html"
        markdown_path = Path(temp_dir) / "page.md"
        html_path.write_bytes(html)
        subprocess.run(
            ["pandoc", str(html_path), "-f", "html", "-t", "gfm", "--wrap=none", "-o", str(markdown_path)],
            check=True,
            capture_output=True,
            text=True,
        )
        return markdown_path.read_text(encoding="utf-8")


def render(page: dict[str, str], body: str) -> str:
    return (
        f"# {page['title']}\n\n"
        f"- 研究状态: `{page['status']}`\n"
        "- 来源类型: `official_web`\n"
        f"- 官方来源: {page['url']}\n"
        f"- 访问日期: {ACCESS_DATE}\n"
        "- 资料边界: 本文件由官网 HTML 页面整理为 Markdown，不是厂商原版 PDF。\n\n"
        "## 官网页面正文\n\n"
        f"{body.rstrip()}\n\n"
        "## 型号边界与缺失项\n\n"
        f"{page['boundary']}\n"
    )


def update_source_json(page: dict[str, str]) -> None:
    path = KB / page["category_id"] / page["product_id"] / "source.json"
    if not path.exists():
        return
    payload = json.loads(path.read_text(encoding="utf-8"))
    if not payload.get("official_product_url"):
        payload["official_product_url"] = page["url"]
    path.write_text(json.dumps(payload, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")


def main() -> None:
    manifest = json.loads(MANIFEST_PATH.read_text(encoding="utf-8"))
    existing = {record["product_id"]: record for record in manifest.get("records", [])}
    for page in PAGES:
        html = fetch(page["url"])
        body = html_to_markdown(html)
        output_path = KB / page["category_id"] / page["product_id"] / "official-web.md"
        output_path.write_text(render(page, body), encoding="utf-8")
        digest = hashlib.sha256(output_path.read_bytes()).hexdigest()
        existing[page["product_id"]] = {
            "product_id": page["product_id"],
            "category_id": page["category_id"],
            "status": page["status"],
            "source_type": "official_web",
            "source_path": str(output_path.relative_to(ROOT)).replace("\\", "/"),
            "source_url": page["url"],
            "accessed_date": ACCESS_DATE,
            "sha256": digest,
            "ingest_eligible": True,
        }
        update_source_json(page)

    manifest["research_date"] = ACCESS_DATE
    manifest["records"] = sorted(existing.values(), key=lambda record: (record["category_id"], record["product_id"]))
    MANIFEST_PATH.write_text(json.dumps(manifest, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    print(json.dumps({"materialized": len(PAGES), "manifest_records": len(manifest["records"])}, ensure_ascii=False))


if __name__ == "__main__":
    main()
