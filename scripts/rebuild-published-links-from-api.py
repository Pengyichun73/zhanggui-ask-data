"""Rebuild the published knowledge evidence index from the live API and local source files."""

from __future__ import annotations

import argparse
import hashlib
import json
import os
from collections import Counter
from datetime import datetime
from pathlib import Path

import requests


ROOT = Path(__file__).resolve().parents[1]
KB = ROOT / "知识库"


def sha256(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as stream:
        for block in iter(lambda: stream.read(1024 * 1024), b""):
            digest.update(block)
    return digest.hexdigest()


def source_map() -> dict[str, Path]:
    return {
        json.loads(path.read_text(encoding="utf-8"))["product_id"]: path.parent
        for path in KB.glob("*/*/source.json")
    }


def local_documents(paths: dict[str, Path]) -> dict[tuple[str, str], tuple[str, Path]]:
    result = {}
    for product_id, directory in paths.items():
        for path in directory.iterdir():
            if path.is_file() and path.suffix.lower() in {".pdf", ".md"}:
                result[(product_id, path.name)] = (sha256(path), path)
    return result


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--base-url", default=os.environ.get("ZG_API_BASE_URL", "http://127.0.0.1:18080"))
    parser.add_argument("--origin", default=os.environ.get("ZG_APP_ORIGIN", "http://127.0.0.1:5190"))
    parser.add_argument("--output", type=Path, default=ROOT / ".deploy" / "knowledge-upload" / "published-links.json")
    parser.add_argument("--links-output", type=Path, default=KB / "catalog-220-knowledge-links-v1.json")
    args = parser.parse_args()
    gateway = os.environ["ZG_GATEWAY_SECRET"]
    password = os.environ["ZG_ADMIN_PASSWORD"]
    headers = {
        "X-Zhanggui-Gateway-Key": gateway,
        "X-Zhanggui-Subject": os.environ.get("ZG_GATEWAY_SUBJECT", "local-user"),
        "Origin": args.origin,
    }
    session = requests.Session()
    login = session.post(
        args.base_url + "/api/v1/auth/login",
        headers=headers,
        json={"username": os.environ.get("ZG_ADMIN_USERNAME", "admin"), "password": password},
        timeout=30,
    )
    login.raise_for_status()
    session.headers.update(headers)
    session.headers["Cookie"] = login.headers["Set-Cookie"].split(";", 1)[0]

    documents = {}
    offset = 0
    while True:
        response = session.get(args.base_url + "/api/v1/knowledge/documents", params={"limit": 100, "offset": offset, "status": "published"}, timeout=30)
        response.raise_for_status()
        body = response.json()
        for item in body.get("items", []):
            documents[item["id"]] = item
        offset += len(body.get("items", []))
        if offset >= body.get("total", 0) or not body.get("items"):
            break

    paths = source_map()
    files = local_documents(paths)
    catalog = json.loads((KB / "catalog-220-import-v1.json").read_text(encoding="utf-8"))
    items = []
    missing = []
    for sku in catalog["skus"]:
        product_id = sku["product_id"]
        response = session.get(args.base_url + f"/api/v1/catalog/skus/{sku['id']}/documents", timeout=30)
        response.raise_for_status()
        for link in response.json().get("items", []):
            if not link.get("confirmed") or link.get("archive_state") != "linked_unchecked":
                continue
            local = files.get((product_id, link["title"]))
            if local is None:
                missing.append({"product_id": product_id, "title": link["title"], "link_id": link["id"]})
                continue
            document_id, path = local
            detail = documents.get(document_id)
            if detail is None:
                missing.append({"product_id": product_id, "title": link["title"], "document_id": document_id, "reason": "not_published"})
                continue
            items.append({
                "product_id": product_id,
                "sku_id": sku["id"],
                "path": str(path.relative_to(ROOT)).replace("\\", "/"),
                "title": link["title"],
                "source_url": link.get("source_url"),
                "basis": link.get("basis"),
                "status": detail["status"],
                "document_id": document_id,
                "revision_id": detail.get("published_revision_id"),
                "chunk_count": detail.get("chunk_count", 0),
                "embedded_chunks": detail.get("embedded_chunks", 0),
                "indexed_chunks": detail.get("indexed_chunks", 0),
                "confirmed_link_count": 1,
                "link_titles": [link["title"]],
                "source_missing": detail.get("source_missing"),
            })

    items.sort(key=lambda item: (item["product_id"], item["path"]))
    payload = {
        "verified_at": datetime.now().astimezone().isoformat(),
        "source": "live API published documents and confirmed SKU links",
        "selection_count": len(items),
        "published_count": sum(item["status"] == "published" for item in items),
        "linked_count": len(items),
        "chunked_count": sum(item["chunk_count"] > 0 for item in items),
        "embedded_count": sum(item["embedded_chunks"] > 0 for item in items),
        "indexed_count": sum(item["indexed_chunks"] > 0 for item in items),
        "statuses": dict(Counter(item["status"] for item in items)),
        "missing_links": missing,
        "not_published": [item for item in items if item["status"] != "published"],
        "items": items,
    }
    args.output.parent.mkdir(parents=True, exist_ok=True)
    args.output.write_text(json.dumps(payload, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")

    links = []
    for item in items:
        source = json.loads((ROOT / item["path"]).parent.joinpath("source.json").read_text(encoding="utf-8"))
        links.append({
            "link_id": f"sku-{item['product_id']}-{item['document_id'][:8]}",
            "sku_id": item["sku_id"],
            "product_id": item["product_id"],
            "local_path": item["path"],
            "title": item["title"],
            "source_type": "official_pdf" if item["path"].lower().endswith(".pdf") else "official_web_markdown",
            "source_url": item["source_url"] or source.get("official_manual_url") or source.get("official_product_url"),
            "document_id": item["document_id"],
            "revision_id": item["revision_id"],
            "status": item["status"],
            "chunk_count": item["chunk_count"],
            "embedded_chunks": item["embedded_chunks"],
            "indexed_chunks": item["indexed_chunks"],
            "confirmed_link": True,
            "basis": item["basis"],
        })
    links_payload = {
        "schema_version": "catalog-knowledge-links.v1",
        "generated_at": datetime.now().astimezone().isoformat(),
        "catalog_batch_id": catalog["batch_id"],
        "catalog_scope": {"categories": len(catalog["categories"]), "products": len(catalog["products"]), "skus": len(catalog["skus"])},
        "evidence_scope": "只收录当前 API 回读为 published 且确认绑定到 SKU 的资料；不收录 partial/found 网页、系列/组合 PDF 或失败资料。",
        "document_count": len(links),
        "linked_sku_count": len({item["product_id"] for item in links}),
        "published_count": payload["published_count"],
        "chunked_count": payload["chunked_count"],
        "embedded_count": payload["embedded_count"],
        "indexed_count": payload["indexed_count"],
        "links": links,
    }
    args.links_output.write_text(json.dumps(links_payload, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    print(json.dumps({key: payload[key] for key in ("selection_count", "published_count", "linked_count", "chunked_count", "embedded_count", "indexed_count", "statuses", "missing_links")}, ensure_ascii=False))


if __name__ == "__main__":
    main()
