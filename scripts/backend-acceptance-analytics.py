import asyncio
import json
import time
import uuid

import httpx
from sqlalchemy import text

from zhanggui.core.config import load_settings
from zhanggui.core.database import create_analytics_engines


async def accept_analytics():
    settings = load_settings()
    engines = create_analytics_engines(settings)
    report = {"scope": "real_http_analytics_deterministic_subset", "status": "running", "cases": [],
              "mutations": [], "human_review": "no_model_answers_in_expected_paths"}
    headers = {"origin": settings.app_auth_origins.split(",")[0].strip()}
    if settings.app_auth_require_gateway and settings.trusted_gateway_secret:
        headers.update({"x-zhanggui-gateway-key": settings.trusted_gateway_secret.get_secret_value(),
                        "x-zhanggui-subject": "backend-acceptance-local"})
    tracked = []
    try:
        async with engines["dw"].connect() as connection:
            expected_count = await connection.scalar(text("SELECT COUNT(*) FROM fact_order"))
        report["reference"] = {"sql": "SELECT COUNT(*) FROM fact_order", "count": expected_count}
        async with httpx.AsyncClient(base_url="http://127.0.0.1:8000", headers=headers, timeout=30, trust_env=False) as client:
            identity = await establish_acceptance_session(client, {})
            if not identity.get("authenticated"):
                report.update(status="blocked", reason=identity.get("reason"))
                return report
            for identifier, query in [("analytics.deterministic", "统计全部历史订单数"),
                                      ("analytics.unsupported-time", "统计最近7天订单数")]:
                case = {"id": identifier, "query": query, "status": "running"}
                report["cases"].append(case)
                try:
                    response = await client.post("/api/v1/sessions", json={"mode": "analytics"})
                    response.raise_for_status()
                    session_id = response.json()["session_id"]
                    report["mutations"].append({"type": "platform_session", "id": session_id,
                                                "retention": "retained_demo_terminal_tasks"})
                    response = await client.post("/api/v1/sessions/" + session_id + "/runs", json={
                        "query": query, "mode": "analytics", "idempotency_key": "accept_d_" + uuid.uuid4().hex})
                    response.raise_for_status()
                    run_id = response.json()["run_id"]
                    tracked.append(run_id)
                    case["run_id"] = run_id
                    started = time.monotonic()
                    while True:
                        response = await client.get("/api/v1/runs/" + run_id)
                        response.raise_for_status()
                        current = response.json()
                        if current["status"] in {"completed", "failed", "cancelled", "interrupted", "waiting_input"}:
                            break
                        if time.monotonic() - started > 120:
                            raise TimeoutError("analytics_task_timeout")
                        await asyncio.sleep(1)
                    case.update(task=current, duration_seconds=round(time.monotonic() - started, 2))
                    if identifier == "analytics.deterministic":
                        result = current.get("result") or {}
                        tables = [block for block in result.get("blocks", []) if block.get("type") == "table"]
                        rows = tables[0].get("rows", []) if len(tables) == 1 else []
                        values = list(rows[0].values()) if len(rows) == 1 else []
                        correct = (current["status"] == "completed" and result.get("processing_path") == "deterministic"
                                   and len(values) == 1 and int(values[0]) == expected_count)
                    else:
                        correct = current["status"] == "failed" and "SQL_UNSUPPORTED_FILTER" in json.dumps(current)
                    case["status"] = "passed" if correct else "failed"
                except Exception as error:
                    case.update(status="failed", error_type=type(error).__name__)
            for run_id in tracked:
                response = await client.get("/api/v1/runs/" + run_id)
                if response.status_code != 200 or response.json().get("status") not in {"completed", "failed", "cancelled", "interrupted"}:
                    cancelled = await client.post("/api/v1/runs/" + run_id + "/cancel")
                    report.setdefault("cleanup", []).append({"run_id": run_id, "cancel_http_status": cancelled.status_code})
            report["status"] = "passed" if all(case["status"] == "passed" for case in report["cases"]) else "failed"
    except Exception as error:
        report.update(status="failed", error_type=type(error).__name__)
    finally:
        for engine in engines.values():
            await engine.dispose()
    return report
