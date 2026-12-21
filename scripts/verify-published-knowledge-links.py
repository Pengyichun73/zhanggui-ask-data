"""Verify published document revisions and SKU links for completed upload reports."""

from __future__ import annotations

import argparse
import json
import os
from collections import Counter
from datetime import datetime
from pathlib import Path

import requests


ROOT = Path(__file__).resolve().parents[1]


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--report", action="append", type=Path, required=True)
    parser.add_argument("--base-url", default=os.environ.get("ZG_API_BASE_URL", "http://127.0.0.1:18080"))
    parser.add_argument("--origin", default=os.environ.get("ZG_APP_ORIGIN", "http://127.0.0.1:5190"))
    parser.add_argument("--output", type=Path, default=ROOT / ".deploy" / "knowledge-upload" / "published-links.json")
    args = parser.parse_args()
    gateway = os.environ["ZG_GATEWAY_SECRET"]
    password = os.environ["ZG_ADMIN_PASSWORD"]
    headers = {"X-Zhanggui-Gateway-Key": gateway, "X-Zhanggui-Subject": os.environ.get("ZG_GATEWAY_SUBJECT", "local-user"), "Origin": args.origin}
    session = requests.Session()
    login = session.post(args.base_url + "/api/v1/auth/login", headers=headers,
                         json={"username": os.environ.get("ZG_ADMIN_USERNAME", "admin"), "password": password}, timeout=30)
    login.raise_for_status()
    session.headers.update(headers)
    session.headers["Cookie"] = login.headers["Set-Cookie"].split(";", 1)[0]

    upload_items = []
    for report_path in args.report:
        report = json.loads(report_path.read_text(encoding="utf-8"))
        upload_items.extend(item for item in report.get("items", []) if item.get("status") == "published" and item.get("result_doc_id"))
    results = []
    for item in upload_items:
        sku_id = "sku-" + item["product_id"]
        links_response = session.get(args.base_url + f"/api/v1/catalog/skus/{sku_id}/documents", timeout=30)
        links_response.raise_for_status()
        links = links_response.json().get("items", [])
        detail_response = session.get(args.base_url + f"/api/v1/knowledge/documents/{item['result_doc_id']}", timeout=30)
        detail_response.raise_for_status()
        detail = detail_response.json()
        expected_title = Path(item.get("path", "")).name
        matching = [link for link in links if link.get("title") == expected_title and link.get("confirmed") is True]
        results.append({
            "product_id": item["product_id"], "sku_id": sku_id, "path": item.get("path"),
            "document_id": item["result_doc_id"], "revision_id": detail.get("published_revision_id"),
            "status": detail.get("status"), "chunk_count": detail.get("chunk_count", 0),
            "embedded_chunks": detail.get("embedded_chunks", 0), "indexed_chunks": detail.get("indexed_chunks", 0),
            "confirmed_link_count": len(matching), "link_titles": [link.get("title") for link in matching],
            "source_missing": detail.get("source_missing"),
        })
    payload = {
        "verified_at": datetime.now().astimezone().isoformat(),
        "source_reports": [str(path.resolve().relative_to(ROOT)).replace("\\", "/") for path in args.report],
        "selection_count": len(results),
        "published_count": sum(item["status"] == "published" for item in results),
        "linked_count": sum(item["confirmed_link_count"] > 0 for item in results),
        "chunked_count": sum(item["chunk_count"] > 0 for item in results),
        "embedded_count": sum(item["embedded_chunks"] > 0 for item in results),
        "indexed_count": sum(item["indexed_chunks"] > 0 for item in results),
        "statuses": dict(Counter(item["status"] for item in results)),
        "missing_links": [item for item in results if item["confirmed_link_count"] == 0],
        "not_published": [item for item in results if item["status"] != "published"],
        "items": results,
    }
    args.output.parent.mkdir(parents=True, exist_ok=True)
    args.output.write_text(json.dumps(payload, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    print(json.dumps({key: payload[key] for key in ("selection_count", "published_count", "linked_count", "chunked_count", "embedded_count", "indexed_count", "statuses")}, ensure_ascii=False))


if __name__ == "__main__":
    main()
