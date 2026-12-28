"""Upload the confirmed AC10 Datasheet and T27i-30 PSREF only."""

from __future__ import annotations

import hashlib
import json
import mimetypes
import os
import sys
import time
from datetime import datetime, timezone
from pathlib import Path

import requests


ROOT = Path(__file__).resolve().parents[1]
SEED = ROOT / "知识库" / "source-query-seed"
REPORT = SEED / "upload-report.json"

DOCUMENTS = [
    {
        "directory": "tenda/ac10-v4",
        "product_name": "Tenda AC10 V4.0",
        "sku_id": "tenda-ac10-v4",
        "kind": "datasheet",
        "file": SEED / "tenda" / "ac10-v4" / "raw" / "datasheet.pdf",
        "expected_sha256": "5220f7d62240cdc37772630f7c9908fac68a0eccc2d1c6bfdfd903f9423f7762",
        "title": "Tenda AC10 V4.0 Datasheet",
        "summary": "Official AC10 V4.0 datasheet; independent from the published user guide; exact SKU tenda-ac10-v4.",
        "figures": [
            (SEED / "tenda" / "ac10-v4" / "derived" / "figures" / "datasheet-p2-img1.png", 2),
            (SEED / "tenda" / "ac10-v4" / "derived" / "figures" / "datasheet-p2-img2.png", 2),
            (SEED / "tenda" / "ac10-v4" / "derived" / "figures" / "datasheet-p2-img3.jpeg", 2),
        ],
    },
    {
        "directory": "lenovo/thinkvision-t27i-30",
        "product_name": "Lenovo ThinkVision T27i-30",
        "sku_id": "lenovo-t27i-30",
        "kind": "psref",
        "file": SEED / "lenovo" / "thinkvision-t27i-30" / "raw" / "psref.pdf",
        "expected_sha256": "92edbc4fc733d5da60cc995553a92ebac064e5b19e98c725dd751082cbd7c509",
        "title": "Lenovo ThinkVision T27i-30 PSREF",
        "summary": "Official T27i-30 PSREF PDF; independent from the published user guide; exact SKU lenovo-t27i-30.",
        "figures": [
            (SEED / "lenovo" / "thinkvision-t27i-30" / "derived" / "figures" / "psref-p1-img1.png", 1),
            (SEED / "lenovo" / "thinkvision-t27i-30" / "derived" / "figures" / "psref-p1-img2.png", 1),
            (SEED / "lenovo" / "thinkvision-t27i-30" / "derived" / "figures" / "psref-p1-img3.png", 1),
            (SEED / "lenovo" / "thinkvision-t27i-30" / "derived" / "figures" / "psref-p2-img1.png", 2),
        ],
    },
]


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


def write_report(payload: dict) -> None:
    REPORT.write_text(json.dumps(payload, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")


def unique_figures(rows: list[tuple[Path, int]]) -> list[tuple[Path, int, str, str]]:
    selected = []
    seen = set()
    for path, page in rows:
        if not path.is_file():
            raise SystemExit(f"缺少图示文件: {path}")
        sha = digest(path)
        key = (page, sha)
        if key in seen:
            continue
        seen.add(key)
        size = path.stat().st_size
        if size > 2 * 1024 * 1024:
            raise SystemExit(f"图示超过 2MiB: {path}")
        mime = mimetypes.guess_type(path.name)[0]
        if mime not in {"image/jpeg", "image/png", "image/webp"}:
            raise SystemExit(f"图示类型不受支持: {path}")
        selected.append((path, page, sha, mime))
    if len(selected) > 4:
        raise SystemExit("单次最多 4 张图示")
    return selected


def main() -> None:
    password = os.environ.get("ZG_ADMIN_PASSWORD")
    gateway = os.environ.get("ZG_GATEWAY_SECRET")
    username = os.environ.get("ZG_ADMIN_USERNAME", "admin")
    base_url = os.environ.get("ZG_API_BASE_URL", "http://127.0.0.1:18080")
    origin = os.environ.get("ZG_APP_ORIGIN", "http://127.0.0.1:5190")
    subject = os.environ.get("ZG_GATEWAY_SUBJECT", "local-user")
    if not password or not gateway:
        raise SystemExit("需要通过环境变量提供 ZG_ADMIN_PASSWORD 和 ZG_GATEWAY_SECRET；不会从文件读取或输出密码。")

    report = {
        "generated_at": datetime.now().astimezone().isoformat(),
        "mode": "formal-upload",
        "write_executed": False,
        "scope": "AC10 V4.0 Datasheet and T27i-30 PSREF only",
        "skipped": [
            {"file": "tp-link/archer-ax23-v1/raw/user-guide.pdf", "reason": "sku_not_bound_by_confirmation"},
            {"file": "lenovo/thinkvision-t27h-30/raw/psref.html", "reason": "reuse_existing_pdf_39394eef_html_not_uploaded"},
        ],
        "reused": [
            {
                "sku_id": "sku-lenovo-thinkvision-t27h-30",
                "sha256": "39394eefb6238746681f4d3ef4e6253018b319b48fa9d35a58b4edb1f1b00738",
                "title": "manual",
                "status": "published",
                "pages": 6,
                "chunks": 24,
            }
        ],
        "items": [],
    }

    session = requests.Session()
    gateway_headers = {
        "X-Zhanggui-Gateway-Key": gateway,
        "X-Zhanggui-Subject": subject,
        "Origin": origin,
    }
    login = session.post(
        base_url + "/api/v1/auth/login",
        headers=gateway_headers,
        json={"username": username, "password": password},
        timeout=30,
    )
    if login.status_code >= 400:
        report["stop_reason"] = "admin_login_failed"
        report["login_status"] = login.status_code
        write_report(report)
        raise SystemExit("管理员登录失败，未开始上传。")
    set_cookie = login.headers.get("Set-Cookie", "")
    if not set_cookie:
        report["stop_reason"] = "admin_session_cookie_missing"
        write_report(report)
        raise SystemExit("登录响应没有会话 Cookie")
    session.headers.update(gateway_headers)
    session.headers["Cookie"] = set_cookie.split(";", 1)[0]
    access = session.get(base_url + "/api/v1/knowledge/access", timeout=30)
    if access.status_code >= 400 or not access.json().get("can_manage"):
        report["stop_reason"] = "knowledge_manage_denied"
        write_report(report)
        raise SystemExit("当前管理员会话没有 knowledge.manage 权限")
    session.headers["X-Knowledge-Intent"] = "knowledge-admin.v1"

    for row in DOCUMENTS:
        path: Path = row["file"]
        item = {
            "directory": row["directory"],
            "product_name": row["product_name"],
            "sku_id": row["sku_id"],
            "kind": row["kind"],
            "file": str(path.relative_to(ROOT)).replace("\\", "/"),
            "sha256": digest(path),
            "size_bytes": path.stat().st_size,
        }
        if item["sha256"] != row["expected_sha256"]:
            item.update(status="failed", error="source_hash_changed")
            report["items"].append(item)
            write_report(report)
            raise SystemExit(f"源文件哈希变化，已停止: {path}")
        header = path.read_bytes()[:5]
        if header != b"%PDF-":
            item.update(status="failed", error="invalid_pdf_header")
            report["items"].append(item)
            write_report(report)
            raise SystemExit(f"PDF 文件头无效，已停止: {path}")
        figures = unique_figures(row["figures"])
        item["figure_count"] = len(figures)
        preflight = session.post(
            base_url + "/api/v1/admin/knowledge/uploads/preflight",
            json={
                "upload_mode": "new",
                "linked_sku_id": row["sku_id"],
                "filename": path.name,
                "sha256": item["sha256"],
                "size_bytes": item["size_bytes"],
                "effective_scope": row["title"][:255],
                "summary": row["summary"][:512],
            },
            timeout=30,
        )
        if preflight.status_code >= 400:
            item.update(status="preflight_failed", error=api_error(preflight))
            report["items"].append(item)
            write_report(report)
            raise SystemExit(f"preflight 失败，已停止: {path.name}")
        preflight_body = preflight.json()
        item["preflight"] = preflight_body
        if preflight_body.get("deduplicated"):
            item.update(status="deduplicated", result_doc_id=preflight_body.get("existing_document", {}).get("id"))
            report["items"].append(item)
            write_report(report)
            continue
        data = [
            ("upload_mode", "new"),
            ("linked_sku_id", row["sku_id"]),
            ("effective_scope", row["title"][:255]),
            ("summary", row["summary"][:512]),
        ]
        for _, page, _, _ in figures:
            data.append(("figure_pages", str(page)))
        files = [("file", (path.name, path.read_bytes(), "application/pdf"))]
        for figure_path, _, _, mime in figures:
            files.append(("figure_files[]", (figure_path.name, figure_path.read_bytes(), mime)))
        response = session.post(
            base_url + "/api/v1/admin/knowledge/uploads",
            data=data,
            files=files,
            timeout=180,
        )
        if response.status_code >= 400:
            item.update(status="upload_failed", error=api_error(response), http_status=response.status_code)
            report["items"].append(item)
            write_report(report)
            raise SystemExit(f"上传失败，已停止: {path.name}")
        body = response.json()
        item.update(status=body.get("status", "accepted"), job_id=body.get("job_id"), result_doc_id=body.get("sha256"))
        report["write_executed"] = True
        report["items"].append(item)
        write_report(report)
        print(f"{item['status'].upper()} {item['file']}", flush=True)

    deadline = time.monotonic() + 1800
    pending = {item["job_id"]: item for item in report["items"] if item.get("job_id") and item.get("status") not in {"published", "failed", "deduplicated"}}
    while pending and time.monotonic() < deadline:
        for job_id in list(pending):
            response = session.get(base_url + f"/api/v1/admin/knowledge/uploads/{job_id}", timeout=30)
            if response.status_code >= 400:
                pending[job_id].update(status="receipt_failed", error=api_error(response))
                pending.pop(job_id)
                write_report(report)
                continue
            body = response.json()
            pending[job_id].update(
                status=body.get("status"),
                result_doc_id=body.get("result_doc_id") or pending[job_id].get("result_doc_id"),
                error_code=body.get("error_code"),
                pages=body.get("page_count"),
                chunks=body.get("chunk_count"),
            )
            if body.get("status") in {"published", "failed", "deduplicated"}:
                print(f"POLL {body.get('status').upper()} {job_id}", flush=True)
                pending.pop(job_id)
            write_report(report)
        if pending:
            time.sleep(5)
    for item in pending.values():
        item["status"] = "poll_timeout"
    report["finished_at"] = datetime.now(timezone.utc).astimezone().isoformat()
    report["published"] = sum(item.get("status") == "published" for item in report["items"])
    report["failed"] = sum(item.get("status") in {"failed", "upload_failed", "preflight_failed", "receipt_failed"} for item in report["items"])
    report["pending"] = sum(item.get("status") == "poll_timeout" for item in report["items"])
    write_report(report)
    print(json.dumps({key: report[key] for key in ("published", "failed", "pending")}, ensure_ascii=False))


if __name__ == "__main__":
    try:
        main()
    except requests.RequestException as error:
        print(f"HTTP_ERROR: {error}", file=sys.stderr)
        raise
