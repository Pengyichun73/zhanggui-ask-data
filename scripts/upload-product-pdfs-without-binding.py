"""Upload approved product PDFs without creating SKU-document relations."""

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
DEFAULT_MANIFEST = ROOT / ".deploy" / "knowledge-derived-pdfs" / "products" / "manifest.json"
DEFAULT_OUTPUT = ROOT / ".deploy" / "knowledge-upload" / "product-pdfs-without-binding.json"
TERMINAL_STATUSES = {"published", "failed", "deduplicated"}


def digest(path: Path) -> str:
    value = hashlib.sha256()
    with path.open("rb") as stream:
        for block in iter(lambda: stream.read(1024 * 1024), b""):
            value.update(block)
    return value.hexdigest()


def api_error(response: requests.Response) -> str:
    try:
        return json.dumps(response.json(), ensure_ascii=False)
    except ValueError:
        return response.text[:500]


def title_for(item: dict) -> str:
    source = ROOT / item["source_path"]
    if source.is_file():
        for line in source.read_text(encoding="utf-8").splitlines():
            if line.startswith("# "):
                return line[2:].strip()[:255]
    return f"商品知识资料 {item['product_id']}"


def load_items(manifest_path: Path, selected: set[str] | None) -> list[dict]:
    manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
    if manifest.get("catalog_hard_binding") is not False:
        raise SystemExit("PDF manifest 未明确声明 catalog_hard_binding=false，已停止上传。")
    items = manifest.get("items", [])
    if selected:
        items = [item for item in items if item.get("product_id") in selected]
        missing = selected - {item.get("product_id") for item in items}
        if missing:
            raise SystemExit(f"PDF 清单缺少商品: {sorted(missing)}")
    if not items:
        raise SystemExit("没有可上传的 PDF。")
    return items


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--manifest", type=Path, default=DEFAULT_MANIFEST)
    parser.add_argument("--output", type=Path, default=DEFAULT_OUTPUT)
    parser.add_argument("--base-url", default=os.environ.get("ZG_API_BASE_URL", "http://127.0.0.1:18080"))
    parser.add_argument("--origin", default=os.environ.get("ZG_APP_ORIGIN", "http://127.0.0.1:5190"))
    parser.add_argument("--subject", default=os.environ.get("ZG_GATEWAY_SUBJECT", "local-user"))
    parser.add_argument("--poll-seconds", type=int, default=1800)
    parser.add_argument("--only", help="Comma-separated product IDs")
    args = parser.parse_args()

    password = os.environ.get("ZG_ADMIN_PASSWORD")
    gateway = os.environ.get("ZG_GATEWAY_SECRET")
    username = os.environ.get("ZG_ADMIN_USERNAME", "admin")
    if not password or not gateway:
        raise SystemExit("需要通过环境变量提供 ZG_ADMIN_PASSWORD 和 ZG_GATEWAY_SECRET。")

    selected = {value.strip() for value in args.only.split(",") if value.strip()} if args.only else None
    manifest_path = args.manifest.resolve()
    items = load_items(manifest_path, selected)
    args.output.parent.mkdir(parents=True, exist_ok=True)

    session = requests.Session()
    gateway_headers = {
        "X-" + "Zhanggui-Gateway-Key": gateway,
        "X-Zhanggui-Subject": args.subject,
        "Origin": args.origin,
    }
    login = session.post(
        args.base_url + "/api/v1/auth/login",
        headers=gateway_headers,
        json={"username": username, "password": password},
        timeout=30,
    )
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

    report = {
        "schema_version": "product-pdf-upload-without-binding.v1",
        "started_at": datetime.now().astimezone().isoformat(),
        "manifest": str(manifest_path.relative_to(ROOT)).replace("\\", "/"),
        "catalog_hard_binding": False,
        "selection_count": len(items),
        "items": [],
    }

    for index, entry in enumerate(items, 1):
        path = (ROOT / entry["output_path"]).resolve()
        item = {
            "product_id": entry["product_id"],
            "category_id": entry["category_id"],
            "path": str(path.relative_to(ROOT)).replace("\\", "/"),
            "catalog_hard_binding": False,
            "title": title_for(entry),
        }
        if not path.is_file() or path.stat().st_size == 0:
            item.update(status="upload_failed", error="PDF 文件不存在或为空")
            report["items"].append(item)
            print(f"[{index}/{len(items)}] FAILED {item['path']}", flush=True)
            continue
        item["sha256"] = digest(path)
        item["size_bytes"] = path.stat().st_size
        preflight = session.post(
            args.base_url + "/api/v1/admin/knowledge/uploads/preflight",
            json={
                "upload_mode": "new",
                "filename": path.name,
                "sha256": item["sha256"],
                "size_bytes": item["size_bytes"],
            },
            timeout=30,
        )
        if preflight.status_code >= 400:
            item.update(status="preflight_failed", error=api_error(preflight))
            report["items"].append(item)
            print(f"[{index}/{len(items)}] PREFLIGHT_FAILED {item['path']}", flush=True)
            continue
        preflight_body = preflight.json()
        item["preflight"] = preflight_body
        if preflight_body.get("deduplicated"):
            item.update(
                status="deduplicated",
                result_doc_id=preflight_body.get("existing_document", {}).get("id"),
            )
            report["items"].append(item)
            print(f"[{index}/{len(items)}] DEDUPLICATED {item['path']}", flush=True)
            continue
        media_type = mimetypes.guess_type(path.name)[0] or "application/pdf"
        with path.open("rb") as stream:
            response = session.post(
                args.base_url + "/api/v1/admin/knowledge/uploads",
                data={
                    "upload_mode": "new",
                    "effective_scope": item["title"],
                    "summary": "毕业设计商品知识资料；商品目录仅作业务对应，不建立 SKU 硬绑定。",
                },
                files={"file": (path.name, stream, media_type)},
                timeout=180,
            )
        if response.status_code >= 400:
            item.update(status="upload_failed", error=api_error(response))
        else:
            body = response.json()
            item.update(status=body.get("status", "accepted"), job_id=body.get("job_id"), result_doc_id=body.get("sha256"))
        report["items"].append(item)
        print(f"[{index}/{len(items)}] {item['status'].upper()} {item['path']}", flush=True)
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
            pending[job_id].update(
                status=body.get("status"),
                result_doc_id=body.get("result_doc_id"),
                error_code=body.get("error_code"),
            )
            if body.get("status") in TERMINAL_STATUSES:
                print(f"POLL {body.get('status').upper()} {job_id}", flush=True)
                pending.pop(job_id)
        args.output.write_text(json.dumps(report, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
        if pending:
            time.sleep(5)
    for item in pending.values():
        item["status"] = "poll_timeout"
    report["finished_at"] = datetime.now().astimezone().isoformat()
    report["published"] = sum(item.get("status") == "published" for item in report["items"])
    report["deduplicated"] = sum(item.get("status") == "deduplicated" for item in report["items"])
    report["failed"] = sum(item.get("status") in {"failed", "upload_failed", "preflight_failed", "receipt_failed"} for item in report["items"])
    report["pending"] = sum(item.get("status") == "poll_timeout" for item in report["items"])
    args.output.write_text(json.dumps(report, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    print(json.dumps({key: report[key] for key in ("selection_count", "published", "deduplicated", "failed", "pending")}, ensure_ascii=False))


if __name__ == "__main__":
    try:
        main()
    except requests.RequestException as error:
        print(f"HTTP_ERROR: {error}", file=sys.stderr)
        raise
