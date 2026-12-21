"""Save official-source research snapshots without publishing product claims."""

from __future__ import annotations

import argparse
import gzip
import hashlib
import json
import re
import urllib.request
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime
from pathlib import Path
from urllib.parse import urljoin

from lxml import html


def capture(entry: dict, output: Path) -> dict:
    identifier = entry["id"]
    if not re.fullmatch(r"[a-z0-9-]+", identifier):
        raise ValueError("Research identifiers must be lowercase ASCII slugs")
    result = {"id": identifier, "requested_url": entry["url"], "accessed_at": datetime.now().astimezone().isoformat()}
    try:
        request = urllib.request.Request(entry["url"], headers={"User-Agent": "Mozilla/5.0 (official-product-source-research)"})
        with urllib.request.urlopen(request, timeout=60) as response:
            content_type = response.headers.get("Content-Type", "")
            content_encoding = response.headers.get("Content-Encoding", "")
            result.update(status=response.status, final_url=response.url, content_type=content_type,
                          content_encoding=content_encoding)
            body = response.read(12 * 1024 * 1024 + 1)
            if len(body) > 12 * 1024 * 1024:
                raise ValueError("Source exceeds the 12 MiB research limit")
            if "gzip" in content_encoding.casefold():
                body = gzip.decompress(body)
        result["sha256"] = hashlib.sha256(body).hexdigest()
        if body.startswith(b"%PDF-"):
            original = output / f"{identifier}.pdf"
            original.write_bytes(body)
            result.update(original_path=str(original), kind="pdf_candidate")
        else:
            original = output / f"{identifier}.html"
            original.write_bytes(body)
            charset = response.headers.get_content_charset() or "utf-8"
            decoded_body = body.decode(charset, errors="replace")
            document = html.fromstring(decoded_body, base_url=result["final_url"])
            result["title"] = " ".join(document.xpath("//title/text()"))
            result["links"] = [
                {"text": " ".join(anchor.itertext()).strip(), "url": urljoin(result["final_url"], anchor.get("href"))}
                for anchor in document.xpath("//a[@href]")
                if re.search(r"\.pdf|\.docx|download|下载|用户指南|使用手册", anchor.get("href", "") + " ".join(anchor.itertext()), re.IGNORECASE)
            ]
            for element in document.xpath("//script|//style|//noscript|//nav|//header|//footer|//form|//svg"):
                element.drop_tree()
            text = "\n".join(line.strip() for line in document.text_content().splitlines() if line.strip())
            text_path = output / f"{identifier}.txt"
            text_path.write_text(text + "\n", encoding="utf-8")
            result.update(original_path=str(original), text_path=str(text_path), kind="html_candidate", text_characters=len(text))
            result["marker_presence"] = {marker: marker.casefold() in text.casefold() for marker in entry.get("markers", [])}
        result["review_status"] = "not_reviewed_not_ingested"
    except Exception as error:
        result.update(review_status="fetch_failed", error=f"{type(error).__name__}: {error}")
    (output / f"{identifier}.json").write_text(json.dumps(result, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    return {key: value for key, value in result.items() if key not in {"links", "original_path", "text_path"}}


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--plan", type=Path, required=True)
    parser.add_argument("--output", type=Path, required=True)
    args = parser.parse_args()
    entries = json.loads(args.plan.read_text(encoding="utf-8"))
    args.output.mkdir(parents=True, exist_ok=True)
    with ThreadPoolExecutor(max_workers=4) as executor:
        results = list(executor.map(lambda entry: capture(entry, args.output), entries))
    print(json.dumps(results, ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()
