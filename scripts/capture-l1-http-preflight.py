"""Capture read-only L1 HTTP authentication preflight evidence."""

from __future__ import annotations

import argparse
import json
import socket
import subprocess
import urllib.error
import urllib.request
from datetime import datetime, timezone
from pathlib import Path
from urllib.parse import urlparse


class NoRedirectHandler(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, request, response, newurl, _):
        return None


def source_sha(root: Path) -> str | None:
    try:
        result = subprocess.run(
            ["git", "rev-parse", "HEAD"],
            cwd=root,
            check=True,
            capture_output=True,
            text=True,
        )
    except (OSError, subprocess.CalledProcessError):
        return None
    return result.stdout.strip() or None


def worktree_dirty(root: Path) -> bool | None:
    try:
        result = subprocess.run(
            ["git", "status", "--porcelain"],
            cwd=root,
            check=True,
            capture_output=True,
            text=True,
        )
    except (OSError, subprocess.CalledProcessError):
        return None
    return bool(result.stdout.strip())


def probe(opener: urllib.request.OpenerDirector, base_url: str, path: str) -> dict[str, object]:
    url = f"{base_url.rstrip('/')}{path}"
    request = urllib.request.Request(url, headers={"Accept": "application/json,text/plain;q=0.8"})
    started = datetime.now(timezone.utc)
    try:
        with opener.open(request, timeout=20) as response:
            body = response.read(4096).decode("utf-8", errors="replace")
            status_code = response.status
            headers = response.headers
    except urllib.error.HTTPError as error:
        body = error.read(4096).decode("utf-8", errors="replace")
        status_code = error.code
        headers = error.headers
    except (OSError, urllib.error.URLError, socket.timeout) as error:
        return {
            "url_path": path,
            "status_code": None,
            "error_type": type(error).__name__,
            "error": str(error),
            "elapsed_ms": round((datetime.now(timezone.utc) - started).total_seconds() * 1000, 2),
        }

    try:
        payload = json.loads(body)
    except json.JSONDecodeError:
        payload = None
    result: dict[str, object] = {
        "url_path": path,
        "status_code": status_code,
        "elapsed_ms": round((datetime.now(timezone.utc) - started).total_seconds() * 1000, 2),
    }
    if isinstance(payload, dict) and isinstance(payload.get("error"), dict):
        error_code = payload["error"].get("code")
        if isinstance(error_code, str):
            result["error_code"] = error_code
    if status_code in {301, 302, 303, 307, 308}:
        location = headers.get("Location", "")
        host = urlparse(location).netloc
        result["redirect_host"] = host or None
    return result


def build_report(root: Path, local_base_url: str, public_base_url: str) -> dict[str, object]:
    opener = urllib.request.build_opener(NoRedirectHandler())
    local_paths = (
        "/healthz",
        "/api/v1/auth/status",
        "/api/v1/auth/me",
        "/api/v1/catalog/skus?limit=1",
        "/api/v1/analytics/tables",
    )
    local_results = [probe(opener, local_base_url, path) for path in local_paths]
    public_result = probe(opener, public_base_url, "/")
    expected = {
        "/healthz": 200,
        "/api/v1/auth/status": 200,
        "/api/v1/auth/me": 401,
        "/api/v1/catalog/skus?limit=1": 401,
        "/api/v1/analytics/tables": 401,
    }
    local_ok = all(item.get("status_code") == expected[item["url_path"]] for item in local_results)
    return {
        "schema_version": "l1-http-preflight.v1",
        "captured_at": datetime.now(timezone.utc).isoformat(),
        "transport": "local_http_and_public_http",
        "identity_mode": "anonymous_preflight",
        "source_sha": source_sha(root),
        "worktree_dirty": worktree_dirty(root),
        "local_base_url": local_base_url,
        "local_results": local_results,
        "public_result": public_result,
        "gateway_layer_passed": local_ok,
        "real_identity_http": False,
        "production_enablement": False,
        "ready_to_enable": False,
        "limitations": [
            "本次请求不携带应用 Cookie、Cloudflare Access 会话、owner 或可信网关密钥。",
            "匿名业务请求的拒绝结果不能替代真实应用会话下的 L1 故障矩阵。",
        ],
    }


def render_markdown(report: dict[str, object]) -> str:
    lines = [
        "# L1 HTTP 认证预检",
        "",
        f"采集时间（UTC）：{report['captured_at']}",
        f"- 网关层预检：`{str(report['gateway_layer_passed']).lower()}`",
        f"- 真实身份 HTTP：`{str(report['real_identity_http']).lower()}`",
        f"- 生产启用：`{str(report['production_enablement']).lower()}`",
        "",
        "| 路径 | 状态 | 错误码 | 耗时（ms） |",
        "| --- | ---: | --- | ---: |",
    ]
    for item in report["local_results"]:
        lines.append(
            f"| `{item['url_path']}` | {item.get('status_code', '')} | "
            f"{item.get('error_code', '')} | {item.get('elapsed_ms', '')} |"
        )
    public = report["public_result"]
    lines.extend([
        "",
        f"公网入口 `/`：HTTP `{public.get('status_code', '')}`，重定向主机 `{public.get('redirect_host', '')}`。",
        "",
        "本报告只证明网关预检和匿名拒绝路径，不证明真实账号、SSE、任务生命周期、owner 隔离或 WAN 故障矩阵。",
        "",
    ])
    return "\n".join(lines)


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--local-base-url", default="http://127.0.0.1:5190")
    parser.add_argument("--public-base-url", default="https://ask.takagihub.online")
    parser.add_argument("--json-out", type=Path, required=True)
    parser.add_argument("--markdown-out", type=Path, required=True)
    args = parser.parse_args()
    root = Path(__file__).resolve().parents[1]
    report = build_report(root, args.local_base_url, args.public_base_url)
    args.json_out.parent.mkdir(parents=True, exist_ok=True)
    args.markdown_out.parent.mkdir(parents=True, exist_ok=True)
    args.json_out.write_text(json.dumps(report, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    args.markdown_out.write_text(render_markdown(report), encoding="utf-8")
    print(json.dumps({
        "json": str(args.json_out),
        "markdown": str(args.markdown_out),
        "gateway_layer_passed": report["gateway_layer_passed"],
        "real_identity_http": report["real_identity_http"],
    }, ensure_ascii=False))


if __name__ == "__main__":
    main()
