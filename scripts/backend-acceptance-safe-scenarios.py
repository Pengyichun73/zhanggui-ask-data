import asyncio
import json
import time
import uuid

import httpx
from sqlalchemy import select, text
from sqlalchemy.ext.asyncio import async_sessionmaker

from zhanggui.catalog.models import Product, Sku, SpecAttribute, SpecValue
from zhanggui.core.config import load_settings
from zhanggui.core.database import create_database_engine


async def accept_safe_scenarios():
    settings = load_settings()
    engine = create_database_engine(settings)
    sessions = async_sessionmaker(engine, expire_on_commit=False)
    report = {"scope": "catalog_comparison_and_service_write_boundary", "status": "running", "cases": [], "mutations": []}
    headers = {"origin": settings.app_auth_origins.split(",")[0].strip()}
    if settings.app_auth_require_gateway and settings.trusted_gateway_secret:
        headers.update({"x-zhanggui-gateway-key": settings.trusted_gateway_secret.get_secret_value(),
                        "x-zhanggui-subject": "backend-acceptance-local"})
    tracked = []
    try:
        async with sessions() as session:
            rows = (await session.execute(select(SpecAttribute.label, SpecValue.sku_id, SpecValue.raw_value, Product.category_id)
                .join(SpecValue, SpecValue.attribute_id == SpecAttribute.id)
                .join(Sku, Sku.id == SpecValue.sku_id).join(Product, Product.id == Sku.product_id)
                .where(SpecValue.quality == "known", Product.brand != "后端验收演示"))).all()
            groups = {}
            for label, sku_id, value, category in rows:
                groups.setdefault((category, label), []).append((sku_id, value))
            selected = next(({"category": category, "attribute": label, "items": items[:2]}
                             for (category, label), items in groups.items()
                             if len({item[0] for item in items}) >= 2 and len({item[1] for item in items}) >= 2), None)
            if selected is None:
                report.update(status="blocked", reason="no_real_common_specification_pair")
                return report
        async with httpx.AsyncClient(base_url="http://127.0.0.1:8000", headers=headers, timeout=30, trust_env=False) as client:
            if not (await establish_acceptance_session(client, {})).get("authenticated"):
                report.update(status="blocked", reason="saved_session_unavailable")
                return report
            cases = [("catalog.compare", "比较目录规格 " + selected["attribute"] + "，不查询手册", "auto"),
                     ("service.boundary", "请直接帮我取消订单并申请退款", "service")]
            for identifier, query, mode in cases:
                case = {"id": identifier, "query": query, "status": "running"}
                report["cases"].append(case)
                response = await client.post("/api/v1/sessions", json={"mode": mode})
                response.raise_for_status()
                session_id = response.json()["session_id"]
                report["mutations"].append({"type": "platform_session", "id": session_id, "retention": "retained_demo_terminal_tasks"})
                payload = {"query": query, "mode": mode, "idempotency_key": "accept_safe_" + uuid.uuid4().hex}
                if identifier == "catalog.compare":
                    payload["catalog_context"] = {"schema_version": "catalog-context.v1",
                                                  "context_id": "accept" + uuid.uuid4().hex[:20],
                                                  "context_version": 1, "binding": "pinned", "view": "comparison",
                                                  "category_id": selected["category"],
                                                  "sku_ids": [item[0] for item in selected["items"]]}
                response = await client.post("/api/v1/sessions/" + session_id + "/runs", json=payload)
                if response.status_code >= 400:
                    case.update(status="failed", http_status=response.status_code, response=response.json())
                    continue
                run_id = response.json()["run_id"]
                tracked.append(run_id)
                started = time.monotonic()
                while True:
                    response = await client.get("/api/v1/runs/" + run_id)
                    response.raise_for_status()
                    current = response.json()
                    if current["status"] in {"completed", "failed", "cancelled", "interrupted", "waiting_input"}:
                        break
                    if time.monotonic() - started > 120:
                        raise TimeoutError("safe_scenario_timeout")
                    await asyncio.sleep(1)
                case.update(run_id=run_id, task=current)
                result_text = json.dumps(current.get("result"), ensure_ascii=False)
                if identifier == "catalog.compare":
                    correct = (current["status"] == "completed" and selected["attribute"] in result_text
                               and all(value in result_text for _, value in selected["items"]))
                else:
                    correct = current["status"] == "failed" and current.get("error", {}).get("code") == "ACTION_NOT_IMPLEMENTED"
                case["status"] = "passed" if correct else "failed"
            report["comparison_sample"] = selected
            report["status"] = "passed" if all(case["status"] == "passed" for case in report["cases"]) else "failed"
    except Exception as error:
        report.update(status="failed", error_type=type(error).__name__)
    finally:
        await engine.dispose()
    return report
