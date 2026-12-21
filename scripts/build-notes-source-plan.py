"""Build an official-source research plan from URLs recorded in product notes."""

from __future__ import annotations

import argparse
import json
import re
from pathlib import Path


ROOT = Path(__file__).resolve().parents[1]
KB = ROOT / "知识库"


def first_url(text: str) -> str | None:
    matches = re.findall(r"https?://[^\s)]+", text)
    for value in matches:
        if "{{SECRET" not in value and re.fullmatch(r"https?://[^\s]+", value):
            return value
    return None


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output", type=Path, required=True)
    args = parser.parse_args()
    entries = []
    seen_urls: set[str] = set()
    for category_dir in sorted(path for path in KB.iterdir() if path.is_dir()):
        for product_dir in sorted(path for path in category_dir.iterdir() if path.is_dir()):
            files = {path.name for path in product_dir.iterdir() if path.is_file()}
            if "manual.pdf" in files or "official-web.md" in files or any(
                name.endswith(".pdf") for name in files
            ):
                continue
            notes_path = product_dir / "notes.md"
            source_path = product_dir / "source.json"
            if not notes_path.exists() or not source_path.exists():
                continue
            url = first_url(notes_path.read_text(encoding="utf-8", errors="replace"))
            if not url or url in seen_urls:
                continue
            source = json.loads(source_path.read_text(encoding="utf-8"))
            product_id = source.get("product_id", product_dir.name)
            if not re.fullmatch(r"[a-z0-9-]+", product_id):
                continue
            seen_urls.add(url)
            markers = [value for value in [source.get("brand"), source.get("name"), source.get("model_code")] if value]
            entries.append({"id": f"{product_id}-notes-source", "url": url, "markers": markers[:3]})
    args.output.parent.mkdir(parents=True, exist_ok=True)
    args.output.write_text(json.dumps(entries, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    print(json.dumps({"count": len(entries), "output": str(args.output)}, ensure_ascii=False))


if __name__ == "__main__":
    main()
