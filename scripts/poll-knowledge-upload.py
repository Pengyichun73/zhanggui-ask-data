"""Resume polling an existing knowledge-upload report without resubmitting files."""

from __future__ import annotations

import argparse
import json
import os
import time
from datetime import datetime
from pathlib import Path

import requests


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--report", type=Path, required=True)
    parser.add_argument("--base-url", default=os.environ.get("ZG_API_BASE_URL", "http://127.0.0.1:18080"))
    parser.add_argument("--origin", default=os.environ.get("ZG_APP_ORIGIN", "http://127.0.0.1:5190"))
    parser.add_argument("--seconds", type=int, default=1800)
    args = parser.parse_args()
    report = json.loads(args.report.read_text(encoding="utf-8"))
    gateway = os.environ["ZG_GATEWAY_SECRET"]
    password = os.environ["ZG_ADMIN_PASSWORD"]
    headers = {"X-Zhanggui-Gateway-Key": gateway, "X-Zhanggui-Subject": os.environ.get("ZG_GATEWAY_SUBJECT", "local-user"), "Origin": args.origin}
    session = requests.Session()
    login = session.post(args.base_url + "/api/v1/auth/login", headers=headers,
                         json={"username": os.environ.get("ZG_ADMIN_USERNAME", "admin"), "password": password}, timeout=30)
    login.raise_for_status()
    session.headers.update(headers)
    session.headers["Cookie"] = login.headers["Set-Cookie"].split(";", 1)[0]
    session.headers["X-Knowledge-Intent"] = "knowledge-admin.v1"
    pending = {item["job_id"]: item for item in report["items"] if item.get("job_id") and item.get("status") not in {"published", "failed", "deduplicated"}}
    deadline = time.monotonic() + args.seconds
    while pending and time.monotonic() < deadline:
        for job_id in list(pending):
            response = session.get(args.base_url + f"/api/v1/admin/knowledge/uploads/{job_id}", timeout=30)
            body = response.json()
            item = pending[job_id]
            item.update(status=body.get("status"), result_doc_id=body.get("result_doc_id"), error_code=body.get("error_code"))
            if body.get("status") in {"published", "failed", "deduplicated"}:
                print(f"{body.get('status').upper()} {job_id} {item.get('product_id')}", flush=True)
                pending.pop(job_id)
        report["last_polled_at"] = datetime.now().astimezone().isoformat()
        args.report.write_text(json.dumps(report, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
        if pending:
            time.sleep(5)
    report["pending"] = sum(item.get("status") not in {"published", "failed", "deduplicated"} for item in report["items"])
    report["published"] = sum(item.get("status") == "published" for item in report["items"])
    report["failed"] = sum(item.get("status") == "failed" for item in report["items"])
    report["last_polled_at"] = datetime.now().astimezone().isoformat()
    args.report.write_text(json.dumps(report, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    print(json.dumps({key: report[key] for key in ("selection_count", "published", "failed", "pending")}, ensure_ascii=False))


if __name__ == "__main__":
    main()
