"""隔离运行 AI 能力覆盖集；业务库只读，测试记录结束前清理。"""

import argparse
import asyncio
from datetime import timedelta
import hashlib
import json
import time
import uuid

import httpx
from sqlalchemy import delete, event, text, update
from sqlalchemy import select

from zhanggui.api.app import create_app
from zhanggui.api.dependencies import get_owner_id
from zhanggui.catalog.models import Sku
from zhanggui.core.config import load_settings
from zhanggui.storage.models import PlatformMessage, PlatformRun, PlatformRunEvent, PlatformSession, utc_now_naive
from zhanggui.unified.models import CaseCommand, CaseEvent, CustomerGrant, ServiceCase
from zhanggui.workers.runner import RunWorker


async def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--execute", action="store_true")
    parser.add_argument("--real-model", action="store_true")
    parser.add_argument("--limit", type=int, default=0)
    parser.add_argument("--start", type=int, default=0)
    parser.add_argument("--ids", default="", help="逗号分隔的用例 ID，用于边界复核")
    parser.add_argument("--output", default=".deploy/thesis-evaluation/ai-capability-coverage-run.json")
    arguments = parser.parse_args()
    if not arguments.execute:
        parser.error("需要显式 --execute")

    settings = load_settings().model_copy(update={
        "app_auth_enabled": False,
        "ai_run_timeout_seconds": 180,
        "ai_max_total_tokens": 32000,
        "knowledge_ingest_enabled": False,
        "knowledge_ocr_enabled": False,
        "catalog_copilot_enabled": True,
    })
    cases = json.loads(open("evaluation/service/ai-capability-coverage-v1.json", encoding="utf-8").read())["cases"]
    if arguments.start:
        cases = cases[arguments.start:]
    if arguments.ids:
        selected_ids = set(arguments.ids.split(","))
        cases = [case for case in cases if case["id"] in selected_ids]
    if arguments.limit:
        cases = cases[:arguments.limit]
    app = create_app(settings)
    owner = "coverage-" + str(uuid.uuid4())
    app.dependency_overrides[get_owner_id] = lambda: owner
    factory = app.state.session_factory
    worker = RunWorker(app.state.repository, app.state.capabilities, settings)
    report = {"schema_version": "ai-capability-coverage-run.v1", "transport": "isolated ASGI with real MySQL",
              "real_model": arguments.real_model, "business_hash_unchanged": False, "results": [], "summary": {}}

    def readonly(connection, cursor, statement, parameters, context, executemany):
        if statement.lstrip().split(None, 1)[0].upper() != "SELECT":
            raise RuntimeError("覆盖运行禁止写入交易数据库")

    event.listen(app.state.customer_engine.sync_engine, "before_cursor_execute", readonly)

    async def business_digest():
        digest = hashlib.sha256()
        async with app.state.customer_engine.connect() as connection:
            for table in ("order_info", "order_detail", "logistics", "postsale"):
                rows = [dict(row) for row in (await connection.execute(text("SELECT * FROM " + table))).mappings()]
                for row in sorted(json.dumps(row, sort_keys=True, ensure_ascii=False, default=str) for row in rows):
                    digest.update(row.encode())
        return digest.hexdigest()

    before = await business_digest()
    try:
        async with factory() as database:
            database.add(CustomerGrant(owner_id=owner, customer_id="1001", demo=True, active=True))
            await database.commit()
        async with httpx.AsyncClient(transport=httpx.ASGITransport(app=app), base_url="http://isolated") as client:
            for case in cases:
                mode = case["mode"]
                started = time.monotonic()
                session = (await client.post("/api/v1/sessions", json={"mode": mode})).json()
                payload = {"query": case["query"], "mode": mode, "artifact_ids": [], "idempotency_key": str(uuid.uuid4())}
                if mode == "auto" and "catalog_sku_ids" not in case:
                    case_response = (await client.post("/api/v1/service-cases", json={"session_id": session["session_id"], "idempotency_key": str(uuid.uuid4())})).json()
                    payload.update(case_id=case_response["case_id"], expected_case_version=case_response["version"])
                if "catalog_sku_ids" in case:
                    catalog_sku_ids = list(case["catalog_sku_ids"])
                    if "lookup-monitor-d2421h" in catalog_sku_ids:
                        async with factory() as database:
                            monitor_sku_id = await database.scalar(select(Sku.id).where(Sku.model_code == "D2421H"))
                        catalog_sku_ids = [monitor_sku_id if item == "lookup-monitor-d2421h" else item for item in catalog_sku_ids]
                    payload["catalog_context"] = {
                        "schema_version": "catalog-context.v1", "context_id": "coverage" + uuid.uuid4().hex[:16],
                        "context_version": 1, "binding": "pinned", "view": "comparison", "sku_ids": catalog_sku_ids}
                run_response = await client.post("/api/v1/sessions/" + session["session_id"] + "/runs", json=payload)
                if run_response.status_code != 200:
                    report["results"].append({
                        "id": case["id"], "category": case["category"], "mode": mode,
                        "status": "request_failed", "http_status": run_response.status_code,
                        "error_code": (run_response.json().get("error") or {}).get("code"),
                        "request_error": run_response.text[:2000], "seconds": round(time.monotonic() - started, 2)})
                    continue
                reference = run_response.json()
                run_id = reference["run_id"]
                async with factory() as database, database.begin():
                    await database.execute(update(PlatformRun).where(
                        PlatformRun.id == run_id, PlatformRun.owner_id == owner, PlatformRun.status == "queued").values(
                        status="running", attempt=1, lease_owner=worker._worker_id,
                        lease_expires_at=utc_now_naive() + timedelta(seconds=60)))
                await worker._execute_run(await app.state.repository.get_run(owner, run_id))
                snapshot = (await client.get("/api/v1/runs/" + run_id)).json()
                result = snapshot.get("result") or {}
                text_value = result.get("answer") or result.get("text") or result.get("decision_summary") or json.dumps(result, ensure_ascii=False)
                answer_text = "\n".join(block.get("text", "") for block in result.get("blocks", [])
                                       if isinstance(block, dict) and block.get("type") == "text")
                citations = [block.get("citation") for block in result.get("blocks", []) if block.get("type") == "citation" and block.get("citation")]
                warnings = [item.get("code") for item in result.get("warnings", []) if isinstance(item, dict)]
                outcomes = [item.get("goal") for item in result.get("outcomes", []) if isinstance(item, dict)]
                report["results"].append({
                    "id": case["id"], "category": case["category"], "mode": mode, "status": snapshot.get("status"),
                    "error_code": (snapshot.get("error") or {}).get("code"), "answer_kind": result.get("answer_kind"),
                    "warnings": warnings, "outcomes": outcomes, "citation_count": len(citations),
                    "citations": citations, "seconds": round(time.monotonic() - started, 2),
                    "answer": text_value if isinstance(text_value, str) else str(text_value), "answer_text": answer_text})
        for item in report["results"]:
            key = item["category"]
            group = report["summary"].setdefault(key, {"total": 0, "completed": 0, "failed": 0})
            group["total"] += 1
            group["completed" if item["status"] == "completed" else "failed"] += 1
    finally:
        report["business_hash_unchanged"] = before == await business_digest()
        async with factory() as database, database.begin():
            case_ids = (await database.scalars(select(ServiceCase.id).where(ServiceCase.owner_id == owner))).all()
            run_ids = (await database.scalars(select(PlatformRun.id).where(PlatformRun.owner_id == owner))).all()
            session_ids = (await database.scalars(select(PlatformSession.id).where(PlatformSession.owner_id == owner))).all()
            await database.execute(delete(CaseEvent).where(CaseEvent.case_id.in_(case_ids)))
            await database.execute(delete(CaseCommand).where(CaseCommand.owner_id == owner))
            await database.execute(delete(ServiceCase).where(ServiceCase.owner_id == owner))
            await database.execute(delete(CustomerGrant).where(CustomerGrant.owner_id == owner))
            await database.execute(delete(PlatformRunEvent).where(PlatformRunEvent.run_id.in_(run_ids)))
            await database.execute(delete(PlatformMessage).where(PlatformMessage.session_id.in_(session_ids)))
            await database.execute(delete(PlatformRun).where(PlatformRun.owner_id == owner))
            await database.execute(delete(PlatformSession).where(PlatformSession.owner_id == owner))
            report["test_records_cleaned"] = True
        for engine in (app.state.engine, app.state.customer_engine, *app.state.analytics_engines.values()):
            if engine is not None:
                await engine.dispose()
        import os
        os.makedirs(".deploy/thesis-evaluation", exist_ok=True)
        with open(arguments.output, "w", encoding="utf-8") as file:
            json.dump(report, file, ensure_ascii=False, indent=2)
        print(json.dumps(report["summary"], ensure_ascii=False))


if __name__ == "__main__":
    asyncio.run(main())
