"""Convert approved product Markdown files into independent PDF documents."""

from __future__ import annotations

import argparse
import hashlib
import html
import json
import shutil
import subprocess
import tempfile
from datetime import datetime, timezone
from pathlib import Path


ROOT = Path(__file__).resolve().parents[1]
SOURCE_ROOT = ROOT / "知识库" / "demo-generated"
DEFAULT_OUTPUT = ROOT / ".deploy" / "knowledge-derived-pdfs" / "products"
PANDOC_CANDIDATES = (
    Path("C:/Users/ASUS/AppData/Local/Pandoc/pandoc.exe"),
)
CHROME_CANDIDATES = (
    Path("C:/Program Files/Google/Chrome/Application/chrome.exe"),
    Path("C:/Program Files (x86)/Google/Chrome/Application/chrome.exe"),
    Path("C:/Program Files/Microsoft/Edge/Application/msedge.exe"),
)


def command(name: str, candidates: tuple[Path, ...]) -> str:
    found = shutil.which(name)
    if found:
        return found
    for candidate in candidates:
        if candidate.is_file():
            return str(candidate)
    raise SystemExit(f"找不到转换工具: {name}")


def sha256(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as stream:
        for block in iter(lambda: stream.read(1024 * 1024), b""):
            digest.update(block)
    return digest.hexdigest()


def convert(source: Path, output_root: Path, pandoc: str, browser: str) -> dict:
    relative = source.relative_to(SOURCE_ROOT)
    category_id = relative.parts[0]
    product_id = relative.parts[1]
    output_dir = output_root / category_id / product_id
    output_dir.mkdir(parents=True, exist_ok=True)
    output_path = output_dir / "product.pdf"
    base_uri = source.parent.resolve().as_uri().rstrip("/") + "/"

    with tempfile.TemporaryDirectory(prefix="product-md-pdf-") as temp_dir:
        html_path = Path(temp_dir) / "product.html"
        subprocess.run(
            [
                pandoc,
                str(source),
                "-f",
                "gfm",
                "-t",
                "html5",
                "-s",
                "-o",
                str(html_path),
                "--resource-path",
                str(source.parent),
                "--metadata",
                "title=商品知识资料",
            ],
            check=True,
            capture_output=True,
            text=True,
            encoding="utf-8",
            errors="replace",
        )
        rendered = html_path.read_text(encoding="utf-8")
        style = """
<style>
@page { size: A4; margin: 18mm 16mm 18mm 16mm; }
body { font-family: "Microsoft YaHei", "SimSun", sans-serif; color: #1f2937; line-height: 1.65; font-size: 11pt; }
h1 { color: #0f172a; font-size: 23pt; border-bottom: 2px solid #0ea5e9; padding-bottom: 6pt; }
h2 { color: #0f4c5c; font-size: 15pt; margin-top: 18pt; border-left: 4px solid #14b8a6; padding-left: 7pt; }
h3 { color: #334155; font-size: 12pt; }
img { display: block; max-width: 165mm; max-height: 115mm; object-fit: contain; margin: 10pt auto 14pt; }
blockquote { background: #f1f5f9; border-left: 4px solid #94a3b8; margin: 10pt 0; padding: 7pt 10pt; color: #475569; }
code { font-family: Consolas, monospace; font-size: 9pt; }
li { margin: 3pt 0; }
a { color: #0369a1; text-decoration: none; }
</style>
"""
        injected = rendered.replace(
            "<head>",
            f'<head><base href="{html.escape(base_uri, quote=True)}">{style}',
            1,
        )
        html_path.write_text(injected, encoding="utf-8")
        subprocess.run(
            [
                browser,
                "--headless=new",
                "--disable-gpu",
                "--allow-file-access-from-files",
                "--no-pdf-header-footer",
                f"--print-to-pdf={output_path}",
                html_path.as_uri(),
            ],
            check=True,
            capture_output=True,
            text=True,
            encoding="utf-8",
            errors="replace",
        )

    if not output_path.is_file() or output_path.stat().st_size == 0:
        raise RuntimeError(f"PDF 未生成: {output_path}")
    image_refs = []
    for line in source.read_text(encoding="utf-8").splitlines():
        if line.startswith("![") and "](" in line and line.endswith(")"):
            image_refs.append(line.rsplit("](", 1)[1][:-1])
    return {
        "category_id": category_id,
        "product_id": product_id,
        "source_path": str(source.relative_to(ROOT)).replace("\\", "/"),
        "source_sha256": sha256(source),
        "output_path": str(output_path.relative_to(ROOT)).replace("\\", "/"),
        "output_sha256": sha256(output_path),
        "size_bytes": output_path.stat().st_size,
        "image_refs": image_refs,
        "derivation": "approved product.md -> Pandoc HTML -> Chrome headless PDF",
        "catalog_hard_binding": False,
    }


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output-root", type=Path, default=DEFAULT_OUTPUT)
    args = parser.parse_args()
    output_root = args.output_root.resolve()
    pandoc = command("pandoc", PANDOC_CANDIDATES)
    browser = command("chrome", CHROME_CANDIDATES)
    sources = sorted(SOURCE_ROOT.glob("*/*/product.md"))
    if not sources:
        raise SystemExit(f"没有找到商品 Markdown: {SOURCE_ROOT}")
    items = [convert(source, output_root, pandoc, browser) for source in sources]
    manifest = {
        "schema_version": "approved-product-pdf.v1",
        "generated_at": datetime.now(timezone.utc).astimezone().isoformat(),
        "source_root": str(SOURCE_ROOT.relative_to(ROOT)).replace("\\", "/"),
        "output_root": str(output_root.relative_to(ROOT)).replace("\\", "/"),
        "selection_count": len(sources),
        "catalog_hard_binding": False,
        "items": items,
    }
    output_root.mkdir(parents=True, exist_ok=True)
    manifest_path = output_root / "manifest.json"
    manifest_path.write_text(json.dumps(manifest, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    print(json.dumps({"selection_count": len(items), "manifest": str(manifest_path)}, ensure_ascii=False))


if __name__ == "__main__":
    main()
