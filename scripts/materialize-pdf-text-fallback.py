"""Create an explicitly attributed Markdown text derivative for a parseable official PDF."""

from __future__ import annotations

import argparse
import hashlib
import json
import subprocess
from datetime import date
from pathlib import Path


ROOT = Path(__file__).resolve().parents[1]
KB = ROOT / "知识库"


def sha256(path: Path) -> str:
    value = hashlib.sha256()
    with path.open("rb") as stream:
        for block in iter(lambda: stream.read(1024 * 1024), b""):
            value.update(block)
    return value.hexdigest()


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("product_id")
    args = parser.parse_args()
    source_path = next(KB.rglob(f"{args.product_id}/source.json"))
    source = json.loads(source_path.read_text(encoding="utf-8"))
    pdf = source_path.parent / "manual.pdf"
    if not pdf.is_file() or not pdf.read_bytes().startswith(b"%PDF-"):
        raise SystemExit(f"official manual.pdf unavailable: {pdf}")
    info = subprocess.run(["pdfinfo", "-enc", "UTF-8", str(pdf)], capture_output=True, encoding="utf-8", errors="replace", check=True).stdout
    pages = next((line.split(":", 1)[1].strip() for line in info.splitlines() if line.startswith("Pages:")), "unknown")
    extracted = subprocess.run(["pdftotext", "-enc", "UTF-8", str(pdf), "-"], capture_output=True, encoding="utf-8", errors="replace", check=True).stdout
    if not extracted.strip():
        raise SystemExit("PDF has no extractable text; use OCR instead")
    output = source_path.parent / "official-pdf-text.md"
    digest = sha256(pdf)
    output.write_text(
        f"# {source['brand']} {source['name']} 官方 PDF 文本抽取\n\n"
        "- 资料类型: `official_pdf_text_derivative`\n"
        f"- 原始官方 PDF: {source.get('official_manual_url') or ''}\n"
        f"- 原始 PDF SHA-256: `{digest}`\n"
        f"- 原始 PDF 页数: {pages}\n"
        f"- 抽取日期: {date.today().isoformat()}\n"
        "- 抽取工具: Poppler `pdftotext`\n"
        "- 重要边界: 本文件是官方 PDF 的文本抽取副本，不是厂商新发布的 PDF，也不替换原始 `manual.pdf`。排版、图片和表格布局以原始 PDF 为准。\n\n"
        "## 原始 PDF 文本\n\n"
        f"{extracted.rstrip()}\n",
        encoding="utf-8",
    )
    print(json.dumps({"product_id": args.product_id, "output": str(output), "source_sha256": digest, "pages": pages, "characters": len(extracted)}, ensure_ascii=False))


if __name__ == "__main__":
    main()
