"""Convert confirmed official web Markdown into clearly labelled PDF derivatives."""

from __future__ import annotations

import argparse
import html
import hashlib
import json
import shutil
import subprocess
import tempfile
from datetime import datetime, timezone
from pathlib import Path
from urllib.parse import urlparse


ROOT = Path(__file__).resolve().parents[1]
KB = ROOT / "知识库"
DEFAULT_OUTPUT = ROOT / ".deploy" / "knowledge-derived-pdfs"
CHROME_CANDIDATES = (
    Path("C:/Program Files/Google/Chrome/Application/chrome.exe"),
    Path("C:/Program Files/Microsoft/Edge/Application/msedge.exe"),
)


def sha256(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as stream:
        for block in iter(lambda: stream.read(1024 * 1024), b""):
            digest.update(block)
    return digest.hexdigest()


def find_command(name: str, candidates: tuple[Path, ...] = ()) -> str:
    command = shutil.which(name)
    if command:
        return command
    for candidate in candidates:
        if candidate.is_file():
            return str(candidate)
    raise SystemExit(f"找不到转换工具: {name}")


def load_records(status: str) -> list[dict]:
    manifest_path = KB / "official-web-import-draft.json"
    if not manifest_path.is_file():
        raise SystemExit(f"缺少官方网页登记文件: {manifest_path}")
    manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
    records = []
    for record in manifest.get("records", []):
        if status != "all" and record.get("status") != status:
            continue
        category_id = record.get("category_id")
        product_id = record.get("product_id")
        if not category_id or not product_id:
            continue
        source_path = KB / category_id / product_id / "official-web.md"
        if source_path.is_file():
            records.append({**record, "source_path": source_path})
    return records


def convert(record: dict, output_root: Path, pandoc: str, browser: str) -> dict:
    source_path = record["source_path"]
    output_dir = output_root / record["category_id"] / record["product_id"]
    output_dir.mkdir(parents=True, exist_ok=True)
    output_path = output_dir / "official-web-derived.pdf"
    source_url = record.get("url") or load_source_url(source_path)
    with tempfile.TemporaryDirectory(prefix="knowledge-web-pdf-") as temp_dir:
        html_path = Path(temp_dir) / "source.html"
        subprocess.run(
            [
                pandoc,
                str(source_path),
                "-f",
                "gfm",
                "-t",
                "html5",
                "-s",
                "-o",
                str(html_path),
                "--metadata",
                "title=官方网页资料派生打印件",
            ],
            check=True,
            capture_output=True,
            text=True,
            encoding="utf-8",
            errors="replace",
        )
        rendered_html = html_path.read_text(encoding="utf-8")
        base_tag = ""
        if source_url and urlparse(source_url).scheme in {"http", "https"}:
            base_tag = f'<base href="{html.escape(source_url, quote=True)}">'
        style_tag = (
            '<style>body { font-family: "Noto Sans CJK SC", "SimSun", sans-serif; } '
            'img { max-width: 100%; height: auto; }</style>'
        )
        html_path.write_text(
            rendered_html.replace("<head>", f"<head>{base_tag}{style_tag}", 1),
            encoding="utf-8",
        )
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
    return {
        "category_id": record["category_id"],
        "product_id": record["product_id"],
        "status": record.get("status"),
        "source_path": str(source_path.relative_to(ROOT)).replace("\\", "/"),
        "source_sha256": sha256(source_path),
        "output_path": str(output_path.relative_to(ROOT)).replace("\\", "/"),
        "output_sha256": sha256(output_path),
        "source_url": source_url or None,
        "derivation": "Pandoc Markdown to HTML, then Chrome headless print to PDF",
        "is_official_vendor_pdf": False,
        "is_manual_pdf": False,
    }


def load_source_url(source_path: Path) -> str | None:
    source_json = source_path.parent / "source.json"
    if not source_json.is_file():
        return None
    source = json.loads(source_json.read_text(encoding="utf-8"))
    return source.get("official_product_url") or source.get("official_manual_url") or None


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--status", choices=("confirmed", "partial", "all"), default="confirmed")
    parser.add_argument("--output-root", type=Path, default=DEFAULT_OUTPUT)
    args = parser.parse_args()
    args.output_root = args.output_root.resolve()
    pandoc = find_command("pandoc")
    browser = find_command("chrome", CHROME_CANDIDATES)
    records = load_records(args.status)
    args.output_root.mkdir(parents=True, exist_ok=True)
    converted = []
    for record in records:
        converted.append(convert(record, args.output_root, pandoc, browser))
        print(f"CONVERTED {record['category_id']}/{record['product_id']}", flush=True)
    report = {
        "schema_version": "official-web-pdf-derivative.v1",
        "generated_at": datetime.now(timezone.utc).astimezone().isoformat(),
        "selection_status": args.status,
        "selection_count": len(records),
        "converted_count": len(converted),
        "policy": (
            "These PDFs are local print derivatives of official-web.md. They are not vendor originals "
            "and must not be renamed to manual.pdf or used to claim an official manual exists."
        ),
        "items": converted,
    }
    report_path = args.output_root / "manifest.json"
    report_path.write_text(json.dumps(report, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    print(json.dumps({"selection_count": len(records), "converted_count": len(converted), "manifest": str(report_path)}, ensure_ascii=False))


if __name__ == "__main__":
    main()
