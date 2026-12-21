"""Upload only confirmed local product documents and wait for publication."""

from __future__ import annotations

import argparse
import hashlib
import json
import mimetypes
import os
import sys
import time
from datetime import datetime
from pathlib import Path

import requests


ROOT = Path(__file__).resolve().parents[1]
KB = ROOT / "知识库"


def digest(path: Path) -> str:
    value = hashlib.sha256()
    with path.open("rb") as stream:
        for block in iter(lambda: stream.read(1024 * 1024), b""):
            value.update(block)
    return value.hexdigest()


def load_rows() -> list[dict]:
    web_manifest = json.loads((KB / "official-web-import-draft.json").read_text(encoding="utf-8"))
    web_records = {
        item["product_id"]: item for item in web_manifest.get("records", []) if item.get("status") == "confirmed"
    }
    rows = []
    demo_manifest = KB / "demo-generated-manifest.json"
    if demo_manifest.is_file():
        for item in json.loads(demo_manifest.read_text(encoding="utf-8")):
            path = ROOT / item["path"]
            if path.is_file():
                rows.append({**item, "path": path, "source_url": None})
    for source_path in sorted(KB.glob("*/*/source.json")):
        source = json.loads(source_path.read_text(encoding="utf-8"))
        directory = source_path.parent
        manual = directory / "manual.pdf"
        supplement_manifest = directory / "official-supplement.json"
        if manual.is_file():
            rows.append({
                "product_id": source["product_id"], "sku_id": "sku-" + source["product_id"],
                "title": f"{source['brand']} {source['name']} 官方资料",
                "path": manual, "source_url": source.get("official_manual_url") or source.get("official_product_url"),
                "basis": "本地目录中的精确型号官方 PDF；不将系列 review PDF 纳入本批次。",
                "kind": "official_manual_pdf",
            })
        elif supplement_manifest.is_file():
            supplement = json.loads(supplement_manifest.read_text(encoding="utf-8"))
            supplement_path = ROOT / supplement["local_path"]
            if supplement_path.is_file():
                rows.append({
                    "product_id": source["product_id"], "sku_id": "sku-" + source["product_id"],
                    "title": f"{source['brand']} {source['name']} 官方补充资料",
                    "path": supplement_path, "source_url": supplement.get("source_url"),
                    "basis": "精确型号官方补充 PDF；保留原始文件名，不将其声明为完整用户手册。",
                    "kind": "official_supplement_pdf",
                })
        if source["product_id"] in web_records:
            web_path = directory / "official-web.md"
            if web_path.is_file():
                rows.append({
                    "product_id": source["product_id"], "sku_id": "sku-" + source["product_id"],
                    "title": f"{source['brand']} {source['name']} 官方网页资料",
                    "path": web_path, "source_url": web_records[source["product_id"]].get("source_url"),
                    "basis": "官方网页整理的精确型号 Markdown；不是厂商原版 PDF。",
                    "kind": "official_web_markdown",
                })
    return rows


def api_error(response: requests.Response) -> str:
    try:
        return json.dumps(response.json(), ensure_ascii=False)
    except ValueError:
        return response.text[:500]


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--base-url", default=os.environ.get("ZG_API_BASE_URL", "http://127.0.0.1:18080"))
    parser.add_argument("--origin", default=os.environ.get("ZG_APP_ORIGIN", "http://127.0.0.1:5190"))
    parser.add_argument("--subject", default=os.environ.get("ZG_GATEWAY_SUBJECT", "local-user"))
    parser.add_argument("--poll-seconds", type=int, default=1800)
    parser.add_argument("--only", help="Comma-separated product IDs to upload instead of the whole confirmed selection")
    parser.add_argument("--demo-only", action="store_true", help="只上传 demo-generated-manifest.json 中的演示资料")
    parser.add_argument("--extra", type=Path, help="Additional explicitly attributed PDF derivative to upload")
    parser.add_argument("--output", type=Path, default=ROOT / ".deploy" / "knowledge-upload" / "confirmed-batch.json")
    args = parser.parse_args()
    password = os.environ.get("ZG_ADMIN_PASSWORD")
    gateway = os.environ.get("ZG_GATEWAY_SECRET")
    username = os.environ.get("ZG_ADMIN_USERNAME", "admin")
    if not password or not gateway:
        raise SystemExit("需要通过环境变量提供 ZG_ADMIN_PASSWORD 和 ZG_GATEWAY_SECRET；不会从文件读取或输出密码。")

    args.output.parent.mkdir(parents=True, exist_ok=True)
    rows = load_rows()
    if args.demo_only:
        demo_ids = {item["product_id"] for item in json.loads((KB / "demo-generated-manifest.json").read_text(encoding="utf-8"))}
        rows = [row for row in rows if row["product_id"] in demo_ids]
    if args.only:
        selected = {value.strip() for value in args.only.split(",") if value.strip()}
        rows = [row for row in rows if row["product_id"] in selected]
        missing = selected - {row["product_id"] for row in rows}
        if args.extra and args.extra.exists():
            source_path = next(KB.rglob(f"{args.extra.parent.name}/source.json"))
            source = json.loads(source_path.read_text(encoding="utf-8"))
            rows = [row for row in rows if row["product_id"] != source["product_id"]]
            rows.append({
                "product_id": source["product_id"], "sku_id": "sku-" + source["product_id"],
                "title": f"{source['brand']} {source['name']} 官方 PDF 文本抽取",
                "path": args.extra, "source_url": source.get("official_manual_url") or source.get("official_product_url"),
                "basis": "官方 PDF 的 Poppler 文本抽取副本；原始 PDF 保留在商品目录，抽取文件不冒充厂商 PDF。",
                "kind": "official_pdf_text_derivative",
            })
            missing -= {source["product_id"]}
        if missing:
            raise SystemExit(f"找不到指定商品或商品不在可上传选择中: {sorted(missing)}")
    session = requests.Session()
    gateway_headers = {
        "X-Zhanggui-Gateway-Key": gateway,
        "X-Zhanggui-Subject": args.subject,
        "Origin": args.origin,
    }
    login = session.post(args.base_url + "/api/v1/auth/login", headers=gateway_headers,
                         json={"username": username, "password": password}, timeout=30)
    login.raise_for_status()
    set_cookie = login.headers.get("Set-Cookie", "")
    if not set_cookie:
        raise RuntimeError("登录响应没有会话 Cookie")
    session.headers.update(gateway_headers)
    session.headers["Cookie"] = set_cookie.split(";", 1)[0]
    access = session.get(args.base_url + "/api/v1/knowledge/access", timeout=30)
    access.raise_for_status()
    if not access.json().get("can_manage"):
        raise RuntimeError("当前管理员会话没有 knowledge.manage 权限")
    session.headers["X-Knowledge-Intent"] = "knowledge-admin.v1"

    report = {"started_at": datetime.now().astimezone().isoformat(), "selection_count": len(rows), "items": []}
    for index, row in enumerate(rows, 1):
        path = row["path"].resolve()
        item = {key: value for key, value in row.items() if key != "path"}
        item["path"] = str(path.relative_to(ROOT)).replace("\\", "/")
        item["sha256"] = digest(path)
        item["size_bytes"] = path.stat().st_size
        preflight = session.post(args.base_url + "/api/v1/admin/knowledge/uploads/preflight", json={
            "upload_mode": "new", "linked_sku_id": row["sku_id"], "filename": path.name,
            "sha256": item["sha256"], "size_bytes": item["size_bytes"],
        }, timeout=30)
        if preflight.status_code >= 400:
            item.update(status="preflight_failed", error=api_error(preflight))
            report["items"].append(item)
            print(f"[{index}/{len(rows)}] PREFLIGHT_FAILED {item['path']}", flush=True)
            continue
        preflight_body = preflight.json()
        item["preflight"] = preflight_body
        if preflight_body.get("deduplicated"):
            item.update(status="deduplicated", result_doc_id=preflight_body.get("existing_document", {}).get("id"))
            report["items"].append(item)
            print(f"[{index}/{len(rows)}] DEDUPLICATED {item['path']}", flush=True)
            continue
        media_type = mimetypes.guess_type(path.name)[0] or "application/octet-stream"
        with path.open("rb") as stream:
            response = session.post(
                args.base_url + "/api/v1/admin/knowledge/uploads",
                data={"upload_mode": "new", "linked_sku_id": row["sku_id"],
                      "effective_scope": row["title"][:255], "summary": row["basis"][:512]},
                files={"file": (path.name, stream, media_type)}, timeout=180,
            )
        if response.status_code >= 400:
            item.update(status="upload_failed", error=api_error(response))
        else:
            body = response.json()
            item.update(status=body.get("status", "accepted"), job_id=body.get("job_id"), result_doc_id=body.get("sha256"))
        report["items"].append(item)
        print(f"[{index}/{len(rows)}] {item['status'].upper()} {item['path']}", flush=True)

    args.output.write_text(json.dumps(report, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    deadline = time.monotonic() + args.poll_seconds
    pending = {item["job_id"]: item for item in report["items"] if item.get("job_id")}
    while pending and time.monotonic() < deadline:
        for job_id in list(pending):
            response = session.get(args.base_url + f"/api/v1/admin/knowledge/uploads/{job_id}", timeout=30)
            if response.status_code >= 400:
                pending[job_id].update(status="receipt_failed", error=api_error(response))
                pending.pop(job_id)
                continue
            body = response.json()
            pending[job_id].update(status=body.get("status"), result_doc_id=body.get("result_doc_id"), error_code=body.get("error_code"))
            if body.get("status") in {"published", "failed", "deduplicated"}:
                print(f"POLL {body.get('status').upper()} {job_id}", flush=True)
                pending.pop(job_id)
        args.output.write_text(json.dumps(report, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
        if pending:
            time.sleep(5)
    for item in pending.values():
        item["status"] = "poll_timeout"
    report["finished_at"] = datetime.now().astimezone().isoformat()
    report["published"] = sum(item.get("status") == "published" for item in report["items"])
    report["failed"] = sum(item.get("status") in {"failed", "upload_failed", "preflight_failed", "receipt_failed"} for item in report["items"])
    report["pending"] = sum(item.get("status") == "poll_timeout" for item in report["items"])
    args.output.write_text(json.dumps(report, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    print(json.dumps({key: report[key] for key in ("selection_count", "published", "failed", "pending")}, ensure_ascii=False))


if __name__ == "__main__":
    try:
        main()
    except requests.RequestException as error:
        print(f"HTTP_ERROR: {error}", file=sys.stderr)
        raise
