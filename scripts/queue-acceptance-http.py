import asyncio
import json

import httpx


async def inspect_queue_http():
    from zhanggui.core.config import load_settings

    settings = load_settings()
    headers = {"origin": settings.app_auth_origins.split(",")[0].strip()}
    if settings.app_auth_require_gateway and settings.trusted_gateway_secret:
        headers.update({"X-Zhanggui-Gateway-Key": settings.trusted_gateway_secret.get_secret_value(),
                        "X-Zhanggui-Subject": "queue-acceptance-local"})
    report = {"scope": "real_http_readonly", "checks": [], "business_writes": False, "model_calls": False}
    async with httpx.AsyncClient(base_url="http://127.0.0.1:8000", headers=headers, timeout=20, trust_env=False) as client:
        identity = await establish_acceptance_session(client, {})
        report["identity"] = identity
        if not identity.get("authenticated"):
            report["status"] = "blocked"
            return report
        response = await client.get("/api/v1/capabilities")
        items = response.json().get("items", []) if response.status_code == 200 else []
        report["capabilities"] = items
        expected = {"orchestration.auto", "knowledge.query", "analytics.query", "customer_service.turn"}
        actual = {item.get("id") or item.get("capability_id") for item in items}
        report["checks"].append({"id": "TC-RT-01", "status": "passed" if response.status_code == 200 and expected <= actual else "failed", "http_status": response.status_code})
        response = await client.get("/api/v1/runs/queue-acceptance-nonexistent/events")
        report["checks"].append({"id": "sse.nonexistent_owner_resource", "status": "passed" if response.status_code == 404 else "failed", "http_status": response.status_code})
        report["status"] = "failed" if any(item["status"] == "failed" for item in report["checks"]) else "passed"
    return report
