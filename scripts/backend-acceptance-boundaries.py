import asyncio
import json

import httpx
from sqlalchemy import text
from sqlalchemy.ext.asyncio import async_sessionmaker

from zhanggui.core.config import load_settings
from zhanggui.core.database import create_analytics_engines, create_database_engine


async def accept_boundaries():
    settings = load_settings()
    platform = create_database_engine(settings)
    analytics = create_analytics_engines(settings)
    report = {"scope": "read_only_analytics_and_recovery_boundaries", "status": "running", "checks": []}

    def check(identifier, condition, **details):
        report["checks"].append({"id": identifier, "status": "passed" if condition else "failed", **details})
        if not condition:
            raise AssertionError(identifier)

    headers = {"origin": settings.app_auth_origins.split(",")[0].strip(), "x-knowledge-intent": "knowledge-admin.v1"}
    if settings.app_auth_require_gateway and settings.trusted_gateway_secret:
        headers.update({"x-zhanggui-gateway-key": settings.trusted_gateway_secret.get_secret_value(),
                        "x-zhanggui-subject": "backend-acceptance-local"})
    try:
        async with analytics["dw"].connect() as connection:
            before = await connection.scalar(text("SELECT COUNT(*) FROM fact_order"))
        async with httpx.AsyncClient(base_url="http://127.0.0.1:8000", headers=headers, timeout=20, trust_env=False) as client:
            check("boundary.identity", (await establish_acceptance_session(client, {})).get("authenticated") is True)
            response = await client.post("/api/v1/analytics/sql/preview", json={"sql": "UPDATE fact_order SET order_amount=0"})
            check("analytics.write_sql_rejected", response.status_code == 400 and response.json().get("error", {}).get("code") == "SQL_NOT_READONLY")
            response = await client.get("/api/v1/admin/knowledge/recovery")
            if response.status_code == 404:
                check("recovery.feature_state", response.json().get("error", {}).get("code") == "KNOWLEDGE_RECOVERY_DISABLED")
                report["recovery_status"] = "blocked_feature_disabled"
            elif response.status_code == 200:
                items = response.json().get("items", [])
                check("recovery.inventory", isinstance(items, list))
                previews = []
                for item in items[:2]:
                    preview = await client.post("/api/v1/admin/knowledge/recovery/preview", json={"document_id": item["document_id"]})
                    check("recovery.preview." + item["document_id"][:8], preview.status_code == 200)
                    previews.append({"document_id": item["document_id"], "eligible": preview.json().get("eligible"),
                                     "blockers": preview.json().get("blockers", [])})
                report["recovery_previews"] = previews
                report["eligible_recovery_candidates"] = sum(item["eligible"] is True for item in previews)
                report["recovery_status"] = "inventory_available"
                report["recovery_candidates"] = len(items)
            else:
                check("recovery.feature_state", False, http_status=response.status_code)
        async with analytics["dw"].connect() as connection:
            after = await connection.scalar(text("SELECT COUNT(*) FROM fact_order"))
        check("analytics.no_write_side_effect", before == after)
        report["status"] = "passed"
    except Exception as error:
        report.update(status="failed", error_type=type(error).__name__)
    finally:
        await platform.dispose()
        for engine in analytics.values():
            await engine.dispose()
    return report
