import asyncio
import json
import os
import secrets
import time
import traceback
import uuid
from datetime import datetime, timedelta
from types import SimpleNamespace

import httpx
from sqlalchemy import delete, event, func, select, update
from sqlalchemy.exc import OperationalError
from sqlalchemy.ext.asyncio import async_sessionmaker, create_async_engine

from zhanggui.admin.authorization import ROLE_PERMISSIONS
from zhanggui.admin.models import AdminAuditLog, AdminRoleBinding
from zhanggui.api.app import create_app
from zhanggui.api.dependencies import get_owner_id
from zhanggui.auth.models import AppAccount, AppAuthLock, AppLoginSession, AppLoginThrottle
from zhanggui.auth.security import hash_password, session_digest
from zhanggui.capabilities.registry import CapabilityRegistry, RunMode
from zhanggui.catalog.context import CatalogContext
from zhanggui.core.config import load_settings
from zhanggui.core.errors import PlatformError
from zhanggui.orchestration.auto_router import AutoRouter, deterministic_route
from zhanggui.orchestration.delivery import EventBuffer, apply_delivery, publish
from zhanggui.storage.models import Base, PlatformMessage, PlatformRun, PlatformRunEvent, PlatformSession
from zhanggui.storage.repository import PlatformRepository
from zhanggui.unified.models import CaseCommand, CaseEvent, ServiceCase
from zhanggui.workers.runner import RunWorker


async def main():
    url = os.environ["QUEUE_ACCEPTANCE_MYSQL_URL"]
    engine = create_async_engine(url, pool_size=8, max_overflow=4)
    if engine.url.database != "queue_acceptance" or not engine.url.host.startswith("zg-queue-acceptance-"):
        raise RuntimeError("Dedicated scratch database required")
    models = (PlatformSession, PlatformRun, PlatformMessage, PlatformRunEvent, ServiceCase, CaseEvent, CaseCommand,
              AppAccount, AppLoginSession, AppLoginThrottle, AppAuthLock, AdminRoleBinding, AdminAuditLog)
    async with engine.begin() as connection:
        await connection.run_sync(lambda database: Base.metadata.create_all(database, tables=[model.__table__ for model in models]))
    factory = async_sessionmaker(engine, expire_on_commit=False)
    repository = PlatformRepository(factory, 15, 3)
    report = {"schema_version": "queue-remaining-acceptance.v1", "layer": "isolated_real_mysql_and_asgi",
              "model_calls": 0, "business_database_mutations": False, "checks": []}

    async def reset():
        async with factory() as database, database.begin():
            selected_tables = {model.__table__ for model in models}
            for table in reversed(Base.metadata.sorted_tables):
                if table in selected_tables:
                    await database.execute(delete(table))

    async def scenario(identifier, operation):
        selected = {value for value in os.environ.get("QUEUE_ACCEPTANCE_CASES", "").split(",") if value}
        if selected and identifier not in selected:
            return
        await reset()
        try:
            evidence = await asyncio.wait_for(operation(), timeout=45)
            status = "passed"
        except Exception as error:
            evidence = {"error": type(error).__name__, "detail": str(error)[:500] if isinstance(error, AssertionError) else ""}
            evidence["failure_location"] = [{"function": frame.name, "line": frame.lineno}
                                             for frame in traceback.extract_tb(error.__traceback__)[-3:]]
            status = "failed"
        report["checks"].append({"id": identifier, "status": status, "evidence": evidence})
        print(json.dumps({"stage": "scenario_finished", "id": identifier, "status": status}, ensure_ascii=False), flush=True)

    class Executor:
        def __init__(self, result):
            self.result = result

        async def execute(self, payload, context):
            return self.result

    def settings():
        return load_settings().model_copy(update={"environment": "local", "worker_concurrency": 3, "worker_lease_seconds": 15,
                                                   "worker_poll_interval_seconds": 0.01, "ai_tracing_enabled": False,
                                                   "catalog_copilot_enabled": False, "app_auth_enabled": False,
                                                   "platform_database_url": None, "analytics_meta_database_url": None,
                                                   "analytics_dw_database_url": None, "customer_database_url": None,
                                                   "customer_fallback_to_dw_instance": False,
                                                   "cache_backend": "memory", "redis_url": None,
                                                   "llm_model": "", "auto_router_llm_model": ""})

    def isolated_app():
        app = create_app(settings())
        app.dependency_overrides[get_owner_id] = lambda: "owner-a"
        app.state.repository = repository
        app.state.session_factory = factory
        return app

    async def seed(mode, capability, query):
        session = await repository.create_session("owner-a", mode)
        run, _ = await repository.create_run(owner_id="owner-a", session_id=session.id, mode=mode, capability_id=capability,
                                            input_value={"query": query}, idempotency_key=str(uuid.uuid4()))
        return run

    async def events(run_id):
        async with factory() as database:
            rows = (await database.scalars(select(PlatformRunEvent).where(PlatformRunEvent.run_id == run_id)
                                           .order_by(PlatformRunEvent.sequence))).all()
        return [{"type": row.event_type, "sequence": row.sequence} for row in rows]

    async def routes():
        class StreamingExecutor:
            def __init__(self, goal):
                self.goal = goal

            async def execute(self, payload, context):
                async def guard():
                    return None
                identifier = self.goal + "-answer"
                await publish("content.delta", {"block_id": identifier, "version": 1,
                              "offset": 0, "text": self.goal}, guard)
                await publish("content.completed", {"block_id": identifier, "version": 2,
                              "block": {"type": "text", "text": self.goal}}, guard)
                return {"blocks": [{"id": identifier, "type": "text", "text": self.goal}]}

        executors = {identifier: StreamingExecutor(goal) for identifier, goal in
                     (("knowledge.query", "knowledge"), ("analytics.query", "analytics"), ("customer_service.turn", "service"))}
        router = AutoRouter(settings(), executors)
        registry = CapabilityRegistry()
        registry.register("orchestration.auto", router)
        app = isolated_app()
        app.state.capabilities = registry
        worker = RunWorker(repository, registry, settings().model_copy(update={"progressive_delivery_enabled": True}))
        samples = {"knowledge": "华为路由器说明书如何设置访客网络", "analytics": "按地区统计订单数量", "service": "查询我的订单物流状态"}
        results = {}
        async with httpx.AsyncClient(transport=httpx.ASGITransport(app=app), base_url="http://isolated") as client:
            for goal, query in {**samples, "composite": "查询产品说明书接口规格，并且统计订单数量", "ambiguous": "帮我看看这个"}.items():
                session = await repository.create_session("owner-a", RunMode.AUTO)
                response = await client.post(f"/api/v1/sessions/{session.id}/runs", json={
                    "mode": "auto", "query": query, "idempotency_key": str(uuid.uuid4())})
                assert response.status_code in (200, 201), response.text
                claimed = await repository.claim_next_run(worker._worker_id, analytics=False)
                await worker._execute_run(claimed)
                final = await repository.get_run("owner-a", claimed.id)
                stream = await client.get(f"/api/v1/runs/{claimed.id}/events")
                assert stream.status_code == 200
                if goal == "ambiguous":
                    pending_session = await repository.get_session("owner-a", session.id)
                    assert final.status == "waiting_input" and pending_session.state_json["pending_input"]
                else:
                    expected = ["knowledge", "analytics"] if goal == "composite" else [goal]
                    assert deterministic_route(query) == expected
                    assert final.status == "completed" and final.result_json["routing"]["targets"] == expected
                    names = [item["type"] for item in await events(claimed.id)]
                    assert names.index("content.delta") < names.index("content.completed") < names.index("run.completed")
                    assert all("event: " + kind in stream.text for kind in ("content.delta", "content.completed", "run.completed"))
                results[goal] = {"status": final.status, "targets": final.result_json.get("routing", {}).get("targets"),
                                 "events": await events(claimed.id)}
        return {"results": results, "model_calls": 0, "child_executors": "deterministic_streaming_fixtures"}

    async def conflicts():
        app = isolated_app()
        app.state.settings = settings().model_copy(update={"catalog_copilot_enabled": True})
        app.state.capabilities = CapabilityRegistry()
        for capability in ("orchestration.auto", "knowledge.query", "customer_service.turn"):
            app.state.capabilities.register(capability, Executor({"blocks": []}))
        transport = httpx.ASGITransport(app=app)
        async with httpx.AsyncClient(transport=transport, base_url="http://isolated") as client:
            catalog = await client.post("/api/v1/sessions", json={"mode": "auto"})
            service = await client.post("/api/v1/sessions", json={"mode": "service"})
            catalog_id, service_id = catalog.json()["session_id"], service.json()["session_id"]
            async with factory() as database, database.begin():
                await database.execute(update(PlatformSession).where(PlatformSession.id == catalog_id)
                                       .values(state_json={"catalog_thread": True}, version=2))
                await database.execute(update(PlatformSession).where(PlatformSession.id == service_id)
                                       .values(state_json={"business_thread": True}, version=2))
            context = {"schema_version": "catalog-context.v1", "context_id": "isolatedcontext01", "context_version": 1,
                       "binding": "unbound", "view": "catalog", "sku_ids": []}
            first = await client.post(f"/api/v1/sessions/{catalog_id}/runs", json={"mode": "auto", "query": "商品咨询", "idempotency_key": str(uuid.uuid4())})
            second = await client.post(f"/api/v1/sessions/{service_id}/runs", json={"mode": "auto", "query": "继续咨询", "catalog_context": context, "idempotency_key": str(uuid.uuid4())})
            case_session = await client.post("/api/v1/sessions", json={"mode": "auto"})
            case = await client.post("/api/v1/service-cases", json={"session_id": case_session.json()["session_id"], "idempotency_key": str(uuid.uuid4())})
            assert case.status_code in (200, 201), case.text
            async with factory() as database:
                case_before = (await database.scalars(select(ServiceCase))).one()
                original_case = (case_before.id, case_before.status, case_before.version)
            wrong = await client.post(f"/api/v1/sessions/{case_session.json()['session_id']}/runs", json={"mode": "knowledge", "query": "错误模式", "idempotency_key": str(uuid.uuid4())})
            app.state.settings = settings()
            disabled = await client.post(f"/api/v1/sessions/{service_id}/runs", json={"mode": "auto", "query": "关闭后", "catalog_context": context, "idempotency_key": str(uuid.uuid4())})
            app.state.capabilities = CapabilityRegistry()
            unavailable = await client.post(f"/api/v1/sessions/{service_id}/runs", json={"mode": "knowledge", "query": "关闭能力", "idempotency_key": str(uuid.uuid4())})
        async with factory() as database:
            count = await database.scalar(select(func.count()).select_from(PlatformRun))
            current_case = (await database.scalars(select(ServiceCase))).one()
            assert original_case == (current_case.id, current_case.status, current_case.version)
            catalog_record = await database.get(PlatformSession, catalog_id)
            service_record = await database.get(PlatformSession, service_id)
            assert catalog_record.state_json == {"catalog_thread": True} and catalog_record.version == 2
            assert service_record.state_json == {"business_thread": True} and service_record.version == 2
        assert first.status_code == 409 and first.json()["error"]["code"] == "CATALOG_THREAD_CONFLICT", first.text
        assert second.status_code == 409 and second.json()["error"]["code"] == "CATALOG_THREAD_CONFLICT"
        assert wrong.status_code == 409 and wrong.json()["error"]["code"] == "CASE_MODE_CONFLICT"
        assert disabled.status_code == 503 and disabled.json()["error"]["code"] == "CATALOG_COPILOT_DISABLED"
        assert unavailable.status_code == 503 and unavailable.json()["error"]["code"] == "CAPABILITY_UNAVAILABLE"
        assert count == 0
        return {"responses": [response.json() for response in (first, second, wrong, disabled, unavailable)],
                "run_count": count, "session_and_case_unchanged": True, "identity_layer": "ASGI_dependency_override"}

    async def invalid_and_sse():
        registry = CapabilityRegistry()
        registry.register("knowledge.query", Executor("not-a-dict"))
        run = await seed(RunMode.KNOWLEDGE, "knowledge.query", "invalid")
        worker = RunWorker(repository, registry, settings())
        await worker._execute_run(await repository.claim_next_run(worker._worker_id, analytics=False))
        failed = await repository.get_run("owner-a", run.id)
        history = await events(run.id)
        app = isolated_app()
        async with httpx.AsyncClient(transport=httpx.ASGITransport(app=app), base_url="http://isolated") as client:
            response = await client.get(f"/api/v1/runs/{run.id}/events")
        assert failed.status == "failed" and failed.error_json["code"] == "INVALID_CAPABILITY_RESULT"
        assert "event: run.failed" in response.text and response.text.endswith("\n\n")
        next_run = await seed(RunMode.KNOWLEDGE, "knowledge.query", "next")
        registry._executors["knowledge.query"] = Executor({"blocks": [{"id": "answer", "type": "text", "text": "valid"}]})
        await worker._execute_run(await repository.claim_next_run(worker._worker_id, analytics=False))
        assert (await repository.get_run("owner-a", next_run.id)).status == "completed"
        return {"failed_events": history, "next_completed": True}

    async def owner_isolation():
        run = await seed(RunMode.SERVICE, "customer_service.turn", "private")
        claimed = await repository.claim_next_run("waiting-worker", analytics=False)
        await repository.await_input(run.id, "waiting-worker", claimed.attempt, interaction_id="private-input",
                                     question="choose", source="service", blocks=[{"type": "text", "text": "private question"}],
                                     pending_action={"kind": "fixture", "options": [{"action_id": "continue", "value": "continue", "label": "继续"}]})
        before = await repository.get_session("owner-a", run.session_id)
        original = (before.state_json, before.version)
        app = isolated_app()
        registry = CapabilityRegistry()
        registry.register("customer_service.turn", Executor({"blocks": [{"type": "text", "text": "continued"}]}))
        app.state.capabilities = registry
        app.dependency_overrides[get_owner_id] = lambda: "owner-b"
        denied = []
        async with httpx.AsyncClient(transport=httpx.ASGITransport(app=app), base_url="http://isolated") as client:
            requests = [("GET", f"/api/v1/runs/{run.id}", None),
                        ("GET", f"/api/v1/runs/{run.id}/events", None),
                        ("POST", f"/api/v1/runs/{run.id}/cancel", None),
                        ("POST", f"/api/v1/sessions/{run.session_id}/actions", {"action_id": "continue", "service_version": before.version, "idempotency_key": str(uuid.uuid4())}),
                        ("POST", f"/api/v1/sessions/{run.session_id}/inputs", {"interaction_id": "private-input", "interaction_version": 1, "text": "continue", "idempotency_key": str(uuid.uuid4())}),
                        ("POST", f"/api/v1/sessions/{run.session_id}/inputs/private-input/abandon", {"interaction_id": "private-input", "interaction_version": 1})]
            for method, path, body in requests:
                response = await client.request(method, path, **({"json": body} if body is not None else {}))
                assert response.status_code == 404 and response.json()["error"]["code"] == "RESOURCE_NOT_FOUND", response.text
                denied.append({"method": method, "path": path, "status": response.status_code})
            after = await repository.get_session("owner-a", run.session_id)
            assert original == (after.state_json, after.version)
            assert (await repository.get_run("owner-a", run.id)).status == "waiting_input"
            async with factory() as database:
                assert await database.scalar(select(func.count()).select_from(PlatformRun)) == 1
            app.dependency_overrides[get_owner_id] = lambda: "owner-a"
            action = await client.post(f"/api/v1/sessions/{run.session_id}/actions", json={
                "action_id": "continue", "service_version": before.version, "idempotency_key": str(uuid.uuid4())})
            assert action.status_code in (200, 201), action.text
            worker = RunWorker(repository, registry, settings())
            await worker._execute_run(await repository.claim_next_run(worker._worker_id, analytics=False))
            final = await repository.get_run("owner-a", action.json()["run_id"])
            assert final.status == "completed"
        return {"cross_owner_results": denied, "authorized_action_status": action.status_code,
                "authorized_action_terminal": final.status, "denials_do_not_mutate_state": True,
                "identity_layer": "explicit_ASGI_dependency_override"}

    async def connection_failures():
        import zhanggui.workers.runner as runner_module

        run = await seed(RunMode.KNOWLEDGE, "knowledge.query", "recover")
        failures = [2002, 2003, 2006, 2013, 2055]
        delays = []
        lanes = []
        claims = 0

        class FaultRepository:
            def __getattr__(self, name):
                return getattr(repository, name)

            async def claim_next_run(self, worker_id, *, analytics):
                nonlocal claims
                lanes.append(analytics)
                claims += 1
                if claims <= 5:
                    raise OperationalError("SELECT queue", {}, Exception(failures[claims - 1], "injected connection failure"))
                if claims == 6:
                    return await repository.claim_next_run(worker_id, analytics=analytics)
                if claims == 7:
                    raise OperationalError("SELECT queue", {}, Exception(2013, "injected after recovery"))
                raise asyncio.CancelledError()

        original_asyncio = runner_module.asyncio

        class ClockProxy:
            def __getattr__(self, name):
                return getattr(original_asyncio, name)

            async def sleep(self, delay):
                if asyncio.current_task() is loop_task:
                    delays.append(delay)
                    await original_asyncio.sleep(0)
                else:
                    await original_asyncio.sleep(delay)

        registry = CapabilityRegistry()
        registry.register("knowledge.query", Executor({"blocks": [{"id": "answer", "type": "text", "text": "recovered"}]}))
        worker = RunWorker(FaultRepository(), registry, settings())
        loop_task = None
        runner_module.asyncio = ClockProxy()
        try:
            loop_task = asyncio.create_task(worker._run_loop(1))
            outcome = await asyncio.gather(loop_task, return_exceptions=True)
            assert isinstance(outcome[0], asyncio.CancelledError)
            assert delays == [1, 2, 4, 8, 16, 1] and lanes == [False] * 8
            assert (await repository.get_run("owner-a", run.id)).status == "completed"

            class PersistentFailure(FaultRepository):
                async def claim_next_run(self, worker_id, *, analytics):
                    raise OperationalError("SELECT queue", {}, Exception(2013, "persistent failure"))

            class CancellableClock(ClockProxy):
                async def sleep(self, delay):
                    delays.append(delay)
                    if len(delays) == 14:
                        raise asyncio.CancelledError()
                    await original_asyncio.sleep(0)

            runner_module.asyncio = CancellableClock()
            bounded_worker = RunWorker(PersistentFailure(), registry, settings())
            bounded_task = asyncio.create_task(bounded_worker._run_loop(1))
            outcome = await asyncio.gather(bounded_task, return_exceptions=True)
            assert isinstance(outcome[0], asyncio.CancelledError)
            assert delays[6:] == [1, 2, 4, 8, 16, 30, 30, 30]

            class NonConnectionFailure(FaultRepository):
                async def claim_next_run(self, worker_id, *, analytics):
                    raise OperationalError("SELECT queue", {}, Exception(1146, "missing table"))

            try:
                await RunWorker(NonConnectionFailure(), registry, settings())._run_loop(1)
                raise AssertionError("Nonconnection error swallowed")
            except OperationalError as error:
                assert error.orig.args[0] == 1146
            assert len(delays) == 14
            return {"injected_database_error_codes": failures, "recovery_delays": delays[:6],
                    "bounded_cancellable_delays": delays[6:], "nonconnection_error_propagated": True,
                    "real_mysql_task_completed": True, "general_lane_unchanged": True,
                    "fault_layer": "repository_error_injection", "clock": "accelerated_worker_loop_only"}
        finally:
            runner_module.asyncio = original_asyncio

    async def dependency_errors():
        app = isolated_app()
        app.state.repository = None
        app.state.session_factory = None

        @app.get("/api/v1/isolated-error")
        async def broken():
            raise RuntimeError("secret database password and traceback")

        async with httpx.AsyncClient(transport=httpx.ASGITransport(app=app, raise_app_exceptions=False), base_url="http://isolated") as client:
            unavailable = await client.get("/api/v1/sessions")
            internal = await client.get("/api/v1/isolated-error")
        assert unavailable.status_code == 503 and unavailable.json()["error"]["code"] == "DEPENDENCY_UNAVAILABLE"
        assert internal.status_code == 500 and internal.json() == {"error": {"code": "INTERNAL_ERROR", "message": "请求处理失败，请提供请求编号以便排查。"}}
        return {"dependency": unavailable.json(), "internal": internal.json()}

    async def sse_pagination():
        run = await seed(RunMode.KNOWLEDGE, "knowledge.query", "pagination")
        claimed = await repository.claim_next_run("pagination-worker", analytics=False)
        for start in range(0, 247, 32):
            await repository.append_delivery_batch(run.id, "pagination-worker", claimed.attempt,
                                                  [("progress", {"step": str(index)}) for index in range(start, min(start + 32, 247))])
        await repository.complete_run(run.id, "pagination-worker", claimed.attempt, {"blocks": []})
        assert len(await events(run.id)) == 250
        cursors = []

        class RecordingRepository:
            def __getattr__(self, name):
                return getattr(repository, name)

            async def get_run_and_events(self, owner_id, run_id, after_sequence):
                cursors.append(after_sequence)
                return await repository.get_run_and_events(owner_id, run_id, after_sequence)

        app = isolated_app()
        app.state.repository = RecordingRepository()
        async with httpx.AsyncClient(transport=httpx.ASGITransport(app=app), base_url="http://isolated") as client:
            response = await client.get(f"/api/v1/runs/{run.id}/events")
            identifiers = [int(line[4:]) for line in response.text.splitlines() if line.startswith("id: ")]
            assert response.status_code == 200 and identifiers == list(range(1, 251)) and cursors == [0, 200]
            idle = await seed(RunMode.KNOWLEDGE, "knowledge.query", "idle")
            idle_claim = await repository.claim_next_run("idle-worker", analytics=False)

            async def finish_later():
                await asyncio.sleep(0.7)
                await repository.complete_run(idle.id, "idle-worker", idle_claim.attempt, {"blocks": []})

            finisher = asyncio.create_task(finish_later())
            try:
                heartbeat = await client.get(f"/api/v1/runs/{idle.id}/events")
                await finisher
                assert heartbeat.status_code == 200 and ": keep-alive\n\n" in heartbeat.text
                assert "event: run.completed" in heartbeat.text
            finally:
                finisher.cancel()
                await asyncio.gather(finisher, return_exceptions=True)
        return {"persisted_event_count": 250, "page_cursors": cursors[:2], "all_sequences_received_once": True,
                "idle_keepalive_count": heartbeat.text.count(": keep-alive\n\n"), "terminal_closes_stream": True,
                "transport": "ASGI_not_public_TCP"}

    async def sse_authentication():
        from zhanggui.auth.middleware import COOKIE
        from zhanggui.auth.service import AuthService

        password = secrets.token_urlsafe(24)
        async with factory() as database, database.begin():
            database.add(AppAuthLock(id=1))
            for suffix in ("a", "b"):
                database.add(AppAccount(id=uuid.uuid4().hex, username="queue_owner_" + suffix, display_name="isolated",
                             owner_id="owner-" + suffix, password_hash=hash_password(password), active=True, must_change_password=False))
        app = create_app(settings().model_copy(update={"app_auth_enabled": True, "admin_governance_enabled": True,
                         "app_auth_require_gateway": False, "app_auth_cookie_secure": False,
                         "app_auth_origins": "http://127.0.0.1", "app_auth_session_cache_ttl_seconds": 0}))
        app.state.session_factory = factory
        app.state.repository = repository
        transport = httpx.ASGITransport(app=app)
        run = await seed(RunMode.KNOWLEDGE, "knowledge.query", "authenticated SSE")
        claimed = await repository.claim_next_run("auth-worker", analytics=False)
        async with httpx.AsyncClient(transport=transport, base_url="http://127.0.0.1") as owner_client, \
                   httpx.AsyncClient(transport=transport, base_url="http://127.0.0.1") as other_client:
            for suffix, client in (("a", owner_client), ("b", other_client)):
                login = await client.post("/api/v1/auth/login", headers={"Origin": "http://127.0.0.1"},
                                          json={"username": "queue_owner_" + suffix, "password": password})
                assert login.status_code == 200, "Isolated account login failed"
            denied = await other_client.get(f"/api/v1/runs/{run.id}/events")
            assert denied.status_code == 404 and denied.json()["error"]["code"] == "RESOURCE_NOT_FOUND"
            token = owner_client.cookies.get(COOKIE)
            started = time.monotonic()
            observed = asyncio.Event()
            read_times = []

            class ObservingRepository:
                def __getattr__(self, name):
                    return getattr(repository, name)

                async def get_run_and_events(self, *arguments):
                    read_times.append(time.monotonic())
                    observed.set()
                    return await repository.get_run_and_events(*arguments)

            app.state.repository = ObservingRepository()
            stream = asyncio.create_task(owner_client.get(f"/api/v1/runs/{run.id}/events"))
            try:
                await asyncio.wait_for(observed.wait(), 3)
                await AuthService(factory).logout(token)
                revoked = time.monotonic()
                response = await asyncio.wait_for(stream, 2)
                stopped = time.monotonic()
                assert response.status_code == 200 and stopped - revoked <= 1.3
                reads_after_stop = len(read_times)
                await repository.append_progress(run.id, "auth-worker", claimed.attempt,
                                                 {"step": "post_revocation_private_marker", "step_id": "late", "status": "running"})
                assert "post_revocation_private_marker" not in response.text and len(read_times) == reads_after_stop
                assert (await owner_client.get(f"/api/v1/runs/{run.id}")).status_code == 401
                return {"other_owner_status": 404, "logout_to_stream_close_seconds": round(stopped - revoked, 3),
                        "stream_duration_seconds": round(stopped - started, 3), "authenticated_database_reads": len(read_times),
                        "post_revocation_event_not_delivered": True, "revoked_cookie_rejected": True,
                        "authentication": "real_isolated_accounts_HTTP_login_and_AuthService_logout",
                        "transport": "ASGI_not_public_TCP"}
            finally:
                stream.cancel()
                await asyncio.gather(stream, return_exceptions=True)

    async def parallel_cancellation():
        started = [asyncio.Event() for _ in range(3)]
        released = [asyncio.Event() for _ in range(3)]

        class ParallelExecutor:
            async def execute(self, payload, context):
                async def branch(index):
                    started[index].set()
                    try:
                        await asyncio.Event().wait()
                    finally:
                        released[index].set()
                async with asyncio.TaskGroup() as group:
                    for index in range(3):
                        group.create_task(branch(index))

        registry = CapabilityRegistry()
        registry.register("knowledge.query", ParallelExecutor())
        run = await seed(RunMode.KNOWLEDGE, "knowledge.query", "parallel cancel")
        worker = RunWorker(repository, registry, settings().model_copy(update={"progressive_delivery_enabled": True,
                                                                                "worker_control_poll_interval_seconds": 0.25}))
        execution = asyncio.create_task(worker._execute_run(await repository.claim_next_run(worker._worker_id, analytics=False)))
        try:
            await asyncio.wait_for(asyncio.gather(*(flag.wait() for flag in started)), 3)
            await repository.cancel_run("owner-a", run.id)
            await asyncio.wait_for(execution, 3)
            assert all(flag.is_set() for flag in released)
            assert (await repository.get_run("owner-a", run.id)).status == "cancelled"
            history = await events(run.id)
            cancellation_index = next(index for index, item in enumerate(history) if item["type"] == "run.cancellation_requested")
            assert all(item["type"] not in {"content.delta", "content.completed", "block.upsert"} for item in history[cancellation_index + 1:])
        finally:
            execution.cancel()
            await asyncio.gather(execution, return_exceptions=True)

        from zhanggui.knowledge.capability import KnowledgeExecutor
        from zhanggui.knowledge.repository import KnowledgeChunk

        knowledge = KnowledgeExecutor(settings())
        catalog_reads = 0

        async def catalog():
            nonlocal catalog_reads
            catalog_reads += 1
            return [{"document_id": "fixture-document", "revision_id": "fixture-revision", "title": "TEST-1 用户手册"}] if catalog_reads == 1 else []

        async def retrieve(*arguments, **keywords):
            return [KnowledgeChunk(chunk_id="fixture-chunk", content="合成资料", title="手册", parent_title="", item_name="设备",
                                   score=0.9, document_id="fixture-document", revision_id="fixture-revision")]

        async def answer(*arguments, **keywords):
            return "must_not_publish_after_scope_change"

        knowledge.catalog, knowledge.retrieve, knowledge.answer = catalog, retrieve, answer
        registry = CapabilityRegistry()
        registry.register("knowledge.query", knowledge)
        withdrawn = await seed(RunMode.KNOWLEDGE, "knowledge.query", "TEST-1 如何使用")
        worker = RunWorker(repository, registry, settings().model_copy(update={"progressive_delivery_enabled": True}))
        await worker._execute_run(await repository.claim_next_run(worker._worker_id, analytics=False))
        final = await repository.get_run("owner-a", withdrawn.id)
        assert final.status == "failed" and final.error_json["code"] == "KNOWLEDGE_SCOPE_CHANGED"
        assert all(item["type"] not in {"content.delta", "content.completed", "block.upsert", "run.completed"} for item in await events(withdrawn.id))
        return {"parallel_branches_released": 3, "cancelled_run_has_no_late_content": True,
                "withdrawn_scope_error": final.error_json["code"], "catalog_scope_rechecks": catalog_reads,
                "scope_source": "deterministic_catalog_fixture_not_real_document_withdrawal",
                "worker_and_persistence": "real_RunWorker_and_isolated_MySQL"}

    async def media_delivery():
        from zhanggui.knowledge.media_resolver import MediaResolverService, media_patch

        lookup_started, lookup_released = asyncio.Event(), asyncio.Event()
        first_text_at = []
        lookup_delays = []
        figure = {"figureId": "fixture-figure", "documentId": "fixture-document", "revisionId": "fixture-revision", "page": 2}
        blocks = [{"id": "answer", "type": "text", "text": "first text"},
                  {"id": "cards", "type": "product_cards", "items": [{"skuId": "fixture-sku", "name": "fixture product"}]},
                  {"id": "gallery", "type": "figure_gallery", "order": 1, "figures": [figure]}]

        class MediaExecutor:
            def __init__(self, cancellable=False):
                self.cancellable = cancellable

            async def execute(self, payload, context):
                async def lookup():
                    lookup_started.set()
                    started = time.monotonic()
                    try:
                        await asyncio.sleep(20 if self.cancellable else 2)
                        return blocks[-1]
                    finally:
                        lookup_delays.append(time.monotonic() - started)
                        lookup_released.set()

                async def guard():
                    return None

                async with media_patch({**blocks[-1], "status": "loading"}, lookup,
                                       {**blocks[-1], "status": "fallback"}, guard, progressive=True) as result:
                    await publish("content.delta", {"block_id": "answer", "version": 1, "offset": 0, "text": "first text"}, guard)
                    first_text_at.append(time.monotonic())
                    if self.cancellable:
                        await asyncio.Event().wait()
                    await result
                return {"blocks": blocks}

        registry = CapabilityRegistry()
        registry.register("knowledge.query", MediaExecutor())
        source = await seed(RunMode.KNOWLEDGE, "knowledge.query", "slow media")
        worker = RunWorker(repository, registry, settings().model_copy(update={"progressive_delivery_enabled": True,
                                                                                "worker_control_poll_interval_seconds": 0.25}))
        started = time.monotonic()
        await worker._execute_run(await repository.claim_next_run(worker._worker_id, analytics=False))
        assert first_text_at[0] - started < 0.5 and 1.3 <= lookup_delays[0] < 2
        history = await events(source.id)
        assert any(item["type"] == "content.delta" for item in history)
        assert (await repository.get_run("owner-a", source.id)).status == "completed"

        batches = []
        original_resolve = MediaResolverService.resolve_batch

        async def resolve_fixture(self, figure_ids, sku_ids):
            batches.append({"figure_ids": sorted(figure_ids), "sku_ids": sorted(sku_ids)})
            return ({"fixture-figure": SimpleNamespace(id="fixture-figure", sha256="c" * 64, document_id="fixture-document",
                                                       revision_id="fixture-revision", page_number=2)}, {"fixture-sku": "a" * 64})

        MediaResolverService.resolve_batch = resolve_fixture
        try:
            app = isolated_app()
            async with httpx.AsyncClient(transport=httpx.ASGITransport(app=app), base_url="http://isolated") as client:
                stream = await client.get(f"/api/v1/runs/{source.id}/events")
                assert stream.status_code == 200 and len(batches) == 1
                terminal = next(json.loads(line[6:]) for line in stream.text.splitlines()
                                if line.startswith("data: ") and json.loads(line[6:])["type"] == "run.completed")
                assert terminal["payload"]["result"]["blocks"][1]["items"][0]["coverUrl"].endswith("v=aaaaaaaa")
                assert terminal["payload"]["result"]["blocks"][2]["figures"][0]["url"].startswith("/media/kb/figures/fixture-figure?")
                messages = await client.get(f"/api/v1/sessions/{source.session_id}/messages")
                assert messages.status_code == 200 and len(batches) == 2
                assert "v=aaaaaaaa" in messages.text and "/media/kb/figures/fixture-figure?" in messages.text
                assert batches == [{"figure_ids": ["fixture-figure"], "sku_ids": ["fixture-sku"]}] * 2
        finally:
            MediaResolverService.resolve_batch = original_resolve

        lookup_started.clear()
        lookup_released.clear()
        registry = CapabilityRegistry()
        registry.register("knowledge.query", MediaExecutor(cancellable=True))
        cancelled = await seed(RunMode.KNOWLEDGE, "knowledge.query", "cancel lookup")
        worker = RunWorker(repository, registry, settings().model_copy(update={"progressive_delivery_enabled": True,
                                                                                "worker_control_poll_interval_seconds": 0.25}))
        execution = asyncio.create_task(worker._execute_run(await repository.claim_next_run(worker._worker_id, analytics=False)))
        try:
            await asyncio.wait_for(lookup_started.wait(), 3)
            await repository.cancel_run("owner-a", cancelled.id)
            await asyncio.wait_for(execution, 3)
            assert lookup_released.is_set() and (await repository.get_run("owner-a", cancelled.id)).status == "cancelled"
            return {"first_text_seconds": round(first_text_at[0] - started, 3), "configured_lookup_seconds": 2,
                    "lookup_timeout_seconds": round(lookup_delays[0], 3), "cancelled_lookup_released": True,
                    "completion_and_history_metadata_batches": batches,
                    "metadata_source": "deterministic_fixture_no_external_images_or_business_media_writes"}
        finally:
            execution.cancel()
            await asyncio.gather(execution, return_exceptions=True)

    async def waiting_delivery():
        app = isolated_app()
        results = []
        async with httpx.AsyncClient(transport=httpx.ASGITransport(app=app), base_url="http://isolated") as client:
            for mode in (RunMode.AUTO, RunMode.SERVICE, RunMode.KNOWLEDGE, RunMode.ANALYTICS):
                capability = {RunMode.AUTO: "orchestration.auto", RunMode.SERVICE: "customer_service.turn",
                              RunMode.KNOWLEDGE: "knowledge.query", RunMode.ANALYTICS: "analytics.query"}[mode]
                run = await seed(mode, capability, "clarify scope")
                claimed = await repository.claim_next_run("waiting-worker", analytics=mode == RunMode.ANALYTICS)
                assert claimed.id == run.id
                await repository.append_delivery_batch(run.id, "waiting-worker", claimed.attempt, [
                    ("content.delta", {"block_id": "obsolete", "version": 1, "offset": 0, "text": "draft"})])
                interaction_id = str(uuid.uuid4())
                assert await repository.await_input(run.id, "waiting-worker", claimed.attempt,
                    interaction_id=interaction_id, question="请补充完整型号", source="acceptance",
                    blocks=[{"id": "answer", "type": "text", "text": "请补充完整型号"}])
                final = await repository.get_run("owner-a", run.id)
                session = await repository.get_session("owner-a", run.session_id)
                assert final.status == "waiting_input" and session.state_json["pending_input"]["id"] == interaction_id
                stream = await asyncio.wait_for(client.get(f"/api/v1/runs/{run.id}/events"), 3)
                assert stream.status_code == 200
                frames = [json.loads(line[6:]) for line in stream.text.splitlines() if line.startswith("data: ")]
                kinds = [frame["type"] for frame in frames]
                waiting_kind = "run.waiting_input" if mode in (RunMode.AUTO, RunMode.SERVICE) else "input.required"
                assert kinds.index("block.invalidated") < kinds.index("content.completed") < kinds.index(waiting_kind)
                replay = {}
                for frame in frames:
                    if frame["type"] in ("content.delta", "content.completed", "block.invalidated", "block.upsert"):
                        replay = apply_delivery(replay, [(frame["type"], frame["payload"])], claimed.attempt)
                assert replay["blocks"] == final.result_json["blocks"]
                assert [block["text"] for block in replay["blocks"]] == ["请补充完整型号"]
                async with factory() as database:
                    message = await database.scalar(select(PlatformMessage).where(PlatformMessage.run_id == run.id,
                                                                                  PlatformMessage.role == "assistant"))
                    assert message.blocks_json == final.result_json["blocks"]
                results.append({"mode": mode.value, "status": final.status, "events": kinds,
                                "stream_snapshot_history_equal": True, "pending_input_matches": True})
            for variant in ("empty", "large", "cancelled"):
                run = await seed(RunMode.KNOWLEDGE, "knowledge.query", variant)
                claimed = await repository.claim_next_run("waiting-worker", analytics=False)
                question = "问" * 100000 if variant == "large" else "请补充型号"
                if variant == "cancelled":
                    await repository.cancel_run("owner-a", run.id)
                changed = await repository.await_input(run.id, "waiting-worker", claimed.attempt,
                    interaction_id=str(uuid.uuid4()), question=question, source="acceptance")
                final = await repository.get_run("owner-a", run.id)
                kinds = [entry["type"] for entry in await events(run.id)]
                if variant == "cancelled":
                    assert not changed and final.status == "cancelled" and "content.completed" not in kinds
                else:
                    assert changed and final.result_json["blocks"][0]["text"] == question
                    assert ("content.completed" in kinds) == (variant == "empty")
                results.append({"variant": variant, "status": final.status, "events": kinds})
        return {"variants": results, "identity": "explicit_owner_override_not_application_login",
                "transport": "ASGI_SSE_with_real_mysql", "model_calls": 0}

    try:
        await scenario("TC-HI-01", waiting_delivery)
        for identifier, operation in [("TC-RT-02+TC-RT-03", routes), ("TC-RT-04+TC-RT-05+TC-RT-06", conflicts),
                                     ("TC-RT-07", invalid_and_sse), ("TC-HI-06", owner_isolation), ("TC-LR-05", connection_failures),
                                     ("TC-LR-06", dependency_errors)]:
            await scenario(identifier, operation)
        await scenario("TC-EB-06", sse_pagination)
        await scenario("TC-EB-07", sse_authentication)
        await scenario("TC-IC-06", parallel_cancellation)
        await scenario("TC-EB-08", media_delivery)
    finally:
        await engine.dispose()
    report["counts"] = {status: sum(item["status"] == status for item in report["checks"]) for status in ("passed", "failed")}
    report["status"] = "passed" if report["counts"]["failed"] == 0 and report["checks"] else "failed"
    print(json.dumps(report, ensure_ascii=False, default=str), flush=True)


asyncio.run(main())
