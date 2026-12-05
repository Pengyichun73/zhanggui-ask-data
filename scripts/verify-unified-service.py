import asyncio
import json
import uuid
from datetime import timedelta

import httpx
from sqlalchemy import delete, event, select, text, update

from zhanggui.api.app import create_app
from zhanggui.api.dependencies import get_owner_id
from zhanggui.core.config import load_settings
from zhanggui.storage.models import PlatformMessage, PlatformRun, PlatformRunEvent, PlatformSession, utc_now_naive
from zhanggui.unified.models import CaseCommand, CaseEvent, CustomerGrant, ServiceCase
from zhanggui.workers.runner import RunWorker


async def verify() -> None:
    app = create_app(load_settings())
    owner = "unified-validation-" + str(uuid.uuid4())
    app.dependency_overrides[get_owner_id] = lambda: owner
    factory = app.state.session_factory
    worker = RunWorker(app.state.repository, app.state.capabilities, app.state.settings)
    customer_statements: list[str] = []
    report: dict = {"checks": [], "model_calls": 0, "original_files_uploaded": False}

    def readonly(connection, cursor, statement, parameters, context, executemany):
        verb = statement.lstrip().split(None, 1)[0].upper()
        customer_statements.append(verb)
        if verb != "SELECT":
            raise RuntimeError("业务库验证不允许写入")

    event.listen(app.state.customer_engine.sync_engine, "before_cursor_execute", readonly)

    async def counts():
        async with app.state.customer_engine.connect() as connection:
            return {name: await connection.scalar(text(f"SELECT COUNT(*) FROM {name}"))
                    for name in ("order_info", "order_detail", "logistics", "postsale")}

    before = await counts()
    try:
        async with app.state.customer_engine.connect() as connection:
            customer_id = await connection.scalar(text(
                "SELECT user_id FROM order_info GROUP BY user_id ORDER BY COUNT(*) DESC, user_id LIMIT 1"
            ))
        assert customer_id is not None, "需要至少一个存在订单的业务客户"
        async with factory() as session:
            report["published_revisions"] = await session.scalar(text(
                "SELECT COUNT(*) FROM knowledge_ingest_revisions WHERE status='published'"
            ))
            report["confirmed_sku_mappings"] = await session.scalar(text("SELECT COUNT(*) FROM service_sku_models WHERE confirmed=1"))
        async with httpx.AsyncClient(transport=httpx.ASGITransport(app=app), base_url="http://validation") as client:
            async def post(path, payload):
                response = await client.post("/api/v1" + path, json=payload)
                assert response.status_code == 200, (path, response.status_code, response.json())
                return response.json()

            async def current(case_id):
                response = await client.get("/api/v1/service-cases/" + case_id)
                assert response.status_code == 200
                return response.json()

            async def execute(reference, allow_failure=False):
                run_id = reference["run_id"]
                async with factory() as session, session.begin():
                    await session.execute(update(PlatformRun).where(
                        PlatformRun.id == run_id, PlatformRun.owner_id == owner, PlatformRun.status == "queued",
                    ).values(status="running", attempt=1, lease_owner=worker._worker_id,
                             lease_expires_at=utc_now_naive() + timedelta(seconds=60)))
                run = await app.state.repository.get_run(owner, run_id)
                await worker._execute_run(run)
                response = await client.get("/api/v1/runs/" + run_id)
                assert response.status_code == 200
                snapshot = response.json()
                assert snapshot["status"] in {"waiting_input", "completed", "failed"}
                assert allow_failure or snapshot["status"] != "failed", snapshot.get("error")
                stream = await client.get("/api/v1/runs/" + run_id + "/events")
                expected = "run.waiting_input" if snapshot["status"] == "waiting_input" else "run.failed" if snapshot["status"] == "failed" else "run.completed"
                assert "event: " + expected in stream.text
                if snapshot["status"] == "waiting_input":
                    assert "pending_action" not in snapshot["result"]["interaction"]
                    assert all("entity_value" not in option for option in snapshot["result"]["interaction"]["options"])
                return snapshot

            async def start(query, allow_failure=False):
                session = await post("/sessions", {"mode": "auto"})
                case = await post("/service-cases", {"session_id": session["session_id"], "idempotency_key": str(uuid.uuid4())})
                body = {"mode": "auto", "query": query, "artifact_ids": [], "idempotency_key": str(uuid.uuid4()),
                        "case_id": case["case_id"], "expected_case_version": case["version"]}
                path = "/sessions/" + session["session_id"] + "/runs"
                reference = await post(path, body)
                assert (await post(path, body))["run_id"] == reference["run_id"]
                conflict = await client.post("/api/v1" + path, json={**body, "query": "不同请求"})
                assert conflict.status_code == 409
                return case, await execute(reference, allow_failure)

            case, snapshot = await start("查询订单物流")
            assert snapshot["result"]["service_case"]["status"] == "needs_review"
            assert snapshot["result"]["warnings"][0]["code"] == "CUSTOMER_SCOPE_REQUIRED"
            report["checks"].append("no_grant_blocks_default_customer")

            async with factory() as session, session.begin():
                session.add(CustomerGrant(owner_id=owner, source_system="ecs", customer_id=customer_id, active=True, demo=True))

            case, snapshot = await start("查询订单物流和售后资格")
            assert snapshot["status"] == "waiting_input"
            waiting = snapshot["result"]["interaction"]
            case = await current(case["case_id"])
            body = {"interaction_id": waiting["interaction_id"], "interaction_version": waiting["interaction_version"],
                    "text": waiting["options"][0]["id"], "case_id": case["case_id"],
                    "expected_case_version": case["version"], "idempotency_key": str(uuid.uuid4())}
            reference = await post("/sessions/" + case["session_id"] + "/inputs", body)
            snapshot = await execute(reference)
            assert snapshot["status"] == "completed"
            case = await current(case["case_id"])
            report["checks"].append("order_selection_sse_continuation")
            assert (await client.post("/api/v1/sessions/" + case["session_id"] + "/inputs",
                                      json={**body, "idempotency_key": str(uuid.uuid4())})).status_code == 409
            report["checks"].append("stale_selection_rejected")

            if case["status"] == "answered":
                case = await post("/service-cases/" + case["case_id"] + "/confirm-resolution", {
                    "expected_case_version": case["version"], "answer_run_id": reference["run_id"], "idempotency_key": str(uuid.uuid4()),
                })
                assert case["status"] == "resolved"
                case = await post("/service-cases/" + case["case_id"] + "/close", {
                    "expected_case_version": case["version"], "reason": "archived_resolved", "idempotency_key": str(uuid.uuid4()),
                })
                assert case["status"] == "closed"
                report["checks"].append("explicit_resolution_and_archive")
            else:
                report["checks"].append("incomplete_rule_input_requires_review")

            if report["confirmed_sku_mappings"] == 0:
                case, snapshot = await start("查询设备订单物流，提供联网排查依据并检查售后资格")
                for _ in range(3):
                    if snapshot["status"] != "waiting_input":
                        break
                    waiting = snapshot["result"]["interaction"]
                    case = await current(case["case_id"])
                    reference = await post("/sessions/" + case["session_id"] + "/inputs", {
                        "interaction_id": waiting["interaction_id"], "interaction_version": waiting["interaction_version"],
                        "text": waiting["options"][0]["id"], "case_id": case["case_id"],
                        "expected_case_version": case["version"], "idempotency_key": str(uuid.uuid4()),
                    })
                    snapshot = await execute(reference)
                assert snapshot["status"] == "completed"
                assert snapshot["result"]["service_case"]["status"] == "needs_review"
                assert any(item["code"] == "PRODUCT_SCOPE_REQUIRED" for item in snapshot["result"]["warnings"])
                report["checks"].append("unmapped_product_no_global_search")

            app.dependency_overrides[get_owner_id] = lambda: "another-validation-owner"
            assert (await client.get("/api/v1/service-cases/" + case["case_id"])).status_code == 404
            app.dependency_overrides[get_owner_id] = lambda: owner
            report["checks"].append("case_owner_isolation")
            case, snapshot = await start("帮我取消订单", allow_failure=True)
            assert snapshot["status"] == "failed"
            assert snapshot["error"]["code"] == "ACTION_NOT_IMPLEMENTED"
            report["checks"].append("business_write_rejected")
    finally:
        after = await counts()
        report["business_counts"] = after
        report["business_unchanged"] = before == after and set(customer_statements) == {"SELECT"}
        async with factory() as session, session.begin():
            case_ids = select(ServiceCase.id).where(ServiceCase.owner_id == owner)
            run_ids = select(PlatformRun.id).where(PlatformRun.owner_id == owner)
            session_ids = select(PlatformSession.id).where(PlatformSession.owner_id == owner)
            await session.execute(delete(CaseEvent).where(CaseEvent.case_id.in_(case_ids)))
            await session.execute(delete(CaseCommand).where(CaseCommand.owner_id == owner))
            await session.execute(delete(ServiceCase).where(ServiceCase.owner_id == owner))
            await session.execute(delete(CustomerGrant).where(CustomerGrant.owner_id == owner))
            await session.execute(delete(PlatformRunEvent).where(PlatformRunEvent.run_id.in_(run_ids)))
            await session.execute(delete(PlatformMessage).where(PlatformMessage.session_id.in_(session_ids)))
            await session.execute(delete(PlatformRun).where(PlatformRun.owner_id == owner))
            await session.execute(delete(PlatformSession).where(PlatformSession.owner_id == owner))
        report["validation_records_cleaned"] = True
        for engine in [app.state.engine, app.state.customer_engine, *app.state.analytics_engines.values()]:
            if engine is not None:
                await engine.dispose()
        print(json.dumps(report, ensure_ascii=False))
    assert report["business_unchanged"]


if __name__ == "__main__":
    asyncio.run(verify())
