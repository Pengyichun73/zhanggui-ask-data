import asyncio
import uuid
from datetime import timedelta
from types import SimpleNamespace

import httpx
import pytest
from fastapi import FastAPI
from fastapi.responses import JSONResponse
from sqlalchemy import create_engine, select
from sqlalchemy.orm import sessionmaker

from zhanggui.api.dependencies import get_owner_id, require_admin_permission
from zhanggui.api.routes.admin import router as admin_router
from zhanggui.api.routes.platform import router as platform_router
from zhanggui.api.routes.workspace_intelligence import router as wi_router
from zhanggui.core.errors import PlatformError
from zhanggui.orchestration.autocomplete import AutocompleteService
from zhanggui.orchestration.suggestions import SuggestionGenerator, parse_suggestions_payload
from zhanggui.storage.models import (
    Base,
    PlatformMessage,
    PlatformRun,
    PlatformRunEvent,
    PlatformRunFeedback,
    PlatformRunSuggestion,
    PlatformSession,
    PlatformWorkspaceTelemetry,
    utc_now_naive,
)
from zhanggui.storage.repository import PlatformRepository


def _build_inmemory_env():
    engine = create_engine("sqlite:///:memory:")
    Base.metadata.create_all(
        engine,
        tables=[
            PlatformSession.__table__,
            PlatformRun.__table__,
            PlatformRunEvent.__table__,
            PlatformMessage.__table__,
            PlatformRunFeedback.__table__,
            PlatformRunSuggestion.__table__,
            PlatformWorkspaceTelemetry.__table__,
        ],
    )
    sync_factory = sessionmaker(engine, expire_on_commit=False)

    class _Tx:
        def __init__(self, inner):
            self._inner = inner

        async def __aenter__(self):
            return self

        async def __aexit__(self, exc_type, exc, tb):
            if exc_type is None:
                self._inner.commit()
            else:
                self._inner.rollback()

    class _AsyncSessionAdapter:
        def __init__(self, inner):
            self._inner = inner

        async def __aenter__(self):
            return self

        async def __aexit__(self, exc_type, exc, tb):
            self._inner.close()

        def begin(self):
            return _Tx(self._inner)

        def add(self, obj):
            self._inner.add(obj)

        def add_all(self, objs):
            self._inner.add_all(objs)

        async def execute(self, stmt, *args, **kwargs):
            return self._inner.execute(stmt, *args, **kwargs)

        async def scalar(self, stmt, *args, **kwargs):
            return self._inner.scalar(stmt, *args, **kwargs)

        async def scalars(self, stmt, *args, **kwargs):
            return self._inner.scalars(stmt, *args, **kwargs)

        async def commit(self):
            self._inner.commit()

        async def flush(self):
            self._inner.flush()

        def get_bind(self):
            return self._inner.get_bind()

    def session_factory():
        return _AsyncSessionAdapter(sync_factory())

    return engine, sync_factory, session_factory


def _build_app(session_factory, owner_holder: dict[str, str], settings=None):
    app = FastAPI()
    app.state.session_factory = session_factory
    app.state.repository = PlatformRepository(session_factory, 60, 2)
    app.state.settings = settings or SimpleNamespace(
        suggestions_enabled=True,
        suggestion_model_name="test-mini",
        suggestion_timeout_seconds=1.0,
        autocomplete_llm_enabled=False,
        autocomplete_timeout_ms=150,
    )

    @app.exception_handler(PlatformError)
    async def _handle(_req, exc: PlatformError):
        return JSONResponse({"error": {"code": exc.code, "message": exc.message}}, status_code=exc.status_code)

    app.dependency_overrides[get_owner_id] = lambda: owner_holder["owner"]
    app.include_router(platform_router, prefix="/api/v1")
    app.include_router(wi_router, prefix="/api/v1")
    app.include_router(admin_router, prefix="/api/v1")
    return app


@pytest.mark.asyncio
async def test_session_governance_pin_rename_optimistic_lock_search_and_soft_delete():
    engine, sync_factory, session_factory = _build_inmemory_env()
    owner_a = "account:" + "a" * 32
    owner_b = "account:" + "b" * 32
    now = utc_now_naive()

    s1, s2, s3 = str(uuid.uuid4()), str(uuid.uuid4()), str(uuid.uuid4())
    with sync_factory() as db:
        db.add_all([
            PlatformSession(id=s1, owner_id=owner_a, title="老会话 A", mode="auto", version=1, state_json={}, created_at=now - timedelta(hours=3), updated_at=now - timedelta(hours=3)),
            PlatformSession(id=s2, owner_id=owner_a, title="新会话 B 净水器", mode="auto", version=1, state_json={}, created_at=now - timedelta(hours=1), updated_at=now - timedelta(hours=1)),
            PlatformSession(id=s3, owner_id=owner_b, title="他人会话 C", mode="auto", version=1, state_json={}, created_at=now, updated_at=now),
        ])
        db.commit()

    holder = {"owner": owner_a}
    app = _build_app(session_factory, holder)
    async with httpx.AsyncClient(transport=httpx.ASGITransport(app=app), base_url="http://test") as client:
        # Pin older session s1 -> should sort before newer s2
        r_pin = await client.patch(f"/api/v1/sessions/{s1}", json={"is_pinned": True, "title": "置顶会话 A", "expected_version": 1})
        assert r_pin.status_code == 200
        assert r_pin.json()["is_pinned"] is True
        assert r_pin.json()["version"] == 2

        # Optimistic lock conflict with stale version=1 -> 409
        r_conflict = await client.patch(f"/api/v1/sessions/{s1}", json={"title": "冲突标题", "expected_version": 1})
        assert r_conflict.status_code == 409

        # List sessions: pinned first, excludes owner_b
        r_list = await client.get("/api/v1/sessions")
        assert r_list.status_code == 200
        items = r_list.json()["items"]
        assert [i["session_id"] for i in items] == [s1, s2]
        assert r_list.json()["total"] == 2

        # Search q
        r_q = await client.get("/api/v1/sessions", params={"q": "净水器"})
        assert [i["session_id"] for i in r_q.json()["items"]] == [s2]

        # Cross-owner access denied (404)
        r_other = await client.patch(f"/api/v1/sessions/{s3}", json={"is_pinned": True})
        assert r_other.status_code == 404

        # Soft delete s2 -> 204, hidden from list, get_session returns 404
        r_del = await client.delete(f"/api/v1/sessions/{s2}")
        assert r_del.status_code == 204
        r_list2 = await client.get("/api/v1/sessions")
        assert [i["session_id"] for i in r_list2.json()["items"]] == [s1]
        r_get_deleted = await client.get(f"/api/v1/sessions/{s2}")
        assert r_get_deleted.status_code == 404

    engine.dispose()


@pytest.mark.asyncio
async def test_feedback_upsert_revoke_validation_isolation_and_admin_summary(monkeypatch):
    engine, sync_factory, session_factory = _build_inmemory_env()
    owner_a = "account:" + "a" * 32
    owner_b = "account:" + "b" * 32
    now = utc_now_naive()
    sid = str(uuid.uuid4())
    r1, r2, r_other = str(uuid.uuid4()), str(uuid.uuid4()), str(uuid.uuid4())

    with sync_factory() as db:
        db.add(PlatformSession(id=sid, owner_id=owner_a, title="S", mode="auto", version=1, state_json={}, created_at=now, updated_at=now))
        db.add_all([
            PlatformRun(id=r1, owner_id=owner_a, session_id=sid, mode="auto", capability_id="knowledge", status="completed", input_json={"query": "Q1"}, idempotency_key="k1", created_at=now, updated_at=now),
            PlatformRun(id=r2, owner_id=owner_a, session_id=sid, mode="auto", capability_id="analytics", status="completed", input_json={"query": "Q2"}, idempotency_key="k2", created_at=now, updated_at=now),
            PlatformRun(id=r_other, owner_id=owner_b, session_id=sid, mode="auto", capability_id="knowledge", status="completed", input_json={"query": "Q3"}, idempotency_key="k3", created_at=now, updated_at=now),
        ])
        db.commit()

    holder = {"owner": owner_a}
    app = _build_app(session_factory, holder)
    # Bypass admin permission check for unit test
    import zhanggui.api.routes.admin as admin_mod
    async def _noop_tx(*_args, **_kwargs):
        return None
    monkeypatch.setattr(admin_mod, "require_transaction_permission", _noop_tx)
    for route in admin_router.routes:
        if getattr(route, "path", "").endswith("/feedback/summary"):
            for dep in getattr(route, "dependant").dependencies:
                app.dependency_overrides[dep.call] = lambda: owner_a

    async with httpx.AsyncClient(transport=httpx.ASGITransport(app=app), base_url="http://test") as client:
        # Upvote zero friction
        resp = await client.put(f"/api/v1/runs/{r1}/feedback", json={"rating": "up"})
        assert resp.status_code == 200
        assert resp.json()["rating"] == "up"

        # Idempotent overwrite to downvote with reason_code
        resp2 = await client.put(f"/api/v1/runs/{r1}/feedback", json={"rating": "down", "reason_code": "missing_citation", "comment": "缺少页码"})
        assert resp2.status_code == 200
        assert resp2.json()["reason_code"] == "missing_citation"

        # Upvote r2
        assert (await client.put(f"/api/v1/runs/{r2}/feedback", json={"rating": "up"})).status_code == 200

        # Invalid reason_code -> 422
        assert (await client.put(f"/api/v1/runs/{r1}/feedback", json={"rating": "down", "reason_code": "invalid_xyz"})).status_code == 422

        # Cross-owner run -> 404
        assert (await client.put(f"/api/v1/runs/{r_other}/feedback", json={"rating": "up"})).status_code == 404

        # Telemetry 202
        r_tel = await client.post("/api/v1/workspace/telemetry", json={"events": [{"event_type": "copy_answer", "run_id": r1}]})
        assert r_tel.status_code == 202

        # Admin summary
        r_sum = await client.get("/api/v1/admin/feedback/summary", params={"days": 7})
        assert r_sum.status_code == 200
        body = r_sum.json()
        assert body["total"] == 2
        assert body["up_count"] == 1
        assert body["down_count"] == 1
        assert body["down_rate"] == 0.5
        assert body["by_reason"]["missing_citation"] == 1
        assert body["implicit_metrics"]["copy_answer"] == 1

        # Revoke feedback -> 204
        assert (await client.delete(f"/api/v1/runs/{r1}/feedback")).status_code == 204

    engine.dispose()


@pytest.mark.asyncio
async def test_suggestions_parsing_and_degradation():
    # Valid fenced JSON
    ghost, fus = parse_suggestions_payload(
        '```json\n{"ghost_prompt": "清洗进水滤网的分步操作", "follow_ups": ["清洗进水滤网的分步操作", "核对进水延长管质保条款", "还有什么我可以帮您"]}\n```',
        "排查 E04 告警",
    )
    assert ghost == "清洗进水滤网的分步操作"
    assert fus == ["清洗进水滤网的分步操作", "核对进水延长管质保条款"]

    # Malformed text -> empty
    assert parse_suggestions_payload("not json at all", "排查 E04") == (None, [])

    engine, sync_factory, session_factory = _build_inmemory_env()
    owner_a = "account:" + "a" * 32
    now = utc_now_naive()
    sid, rid = str(uuid.uuid4()), str(uuid.uuid4())
    with sync_factory() as db:
        db.add(PlatformSession(id=sid, owner_id=owner_a, title="S", mode="auto", version=1, state_json={}, created_at=now, updated_at=now))
        db.add(PlatformRun(id=rid, owner_id=owner_a, session_id=sid, mode="auto", capability_id="knowledge", status="completed", input_json={"query": "排查 E04"}, result_json={"blocks": [{"type": "text", "text": "进水压力低导致 E04"}]}, idempotency_key="k1", created_at=now, updated_at=now))
        db.commit()

    settings = SimpleNamespace(suggestion_model_name="mini", suggestion_timeout_seconds=0.2)

    async def ok_llm(_s, _u):
        return '{"ghost_prompt": "查看进水滤网清洗步骤", "follow_ups": ["查看进水滤网清洗步骤", "核对售后质保期限"]}'

    gen = SuggestionGenerator(session_factory, settings, llm_caller=ok_llm)
    rec = await gen.generate_for_run(rid)
    assert rec is not None and rec.status == "ready"
    assert rec.ghost_prompt == "查看进水滤网清洗步骤"
    with sync_factory() as db:
        events = list(db.scalars(select(PlatformRunEvent).where(PlatformRunEvent.run_id == rid)).all())
        assert any(e.event_type == "suggestions.ready" for e in events)

    # Timeout degrades silently to empty without altering PlatformRun.status
    rid2 = str(uuid.uuid4())
    with sync_factory() as db:
        db.add(PlatformRun(id=rid2, owner_id=owner_a, session_id=sid, mode="auto", capability_id="knowledge", status="completed", input_json={"query": "Q2"}, result_json={"blocks": []}, idempotency_key="k2", created_at=now, updated_at=now))
        db.commit()

    async def slow_llm(_s, _u):
        await asyncio.sleep(1.0)
        return "{}"

    gen_slow = SuggestionGenerator(session_factory, settings, llm_caller=slow_llm)
    await gen_slow.generate_for_run(rid2)
    with sync_factory() as db:
        srow = db.scalar(select(PlatformRunSuggestion).where(PlatformRunSuggestion.run_id == rid2))
        rrow = db.scalar(select(PlatformRun).where(PlatformRun.id == rid2))
        assert srow is not None and srow.status == "empty"
        assert rrow is not None and rrow.status == "completed"

    engine.dispose()


@pytest.mark.asyncio
async def test_autocomplete_three_tier_funnel_and_owner_isolation():
    engine, sync_factory, session_factory = _build_inmemory_env()
    owner_a = "account:" + "a" * 32
    owner_b = "account:" + "b" * 32
    now = utc_now_naive()
    sid, rid = str(uuid.uuid4()), str(uuid.uuid4())
    with sync_factory() as db:
        db.add(PlatformSession(id=sid, owner_id=owner_a, title="S", mode="auto", version=1, state_json={}, created_at=now, updated_at=now))
        db.add(PlatformRun(id=rid, owner_id=owner_a, session_id=sid, mode="auto", capability_id="knowledge", status="completed", input_json={"query": "统计近30天华东大区销量"}, idempotency_key="k1", created_at=now, updated_at=now))
        db.add(PlatformRun(id=str(uuid.uuid4()), owner_id=owner_b, session_id=sid, mode="auto", capability_id="service", status="completed", input_json={"query": "机密订单ORD-999999物流"}, idempotency_key="k2", created_at=now, updated_at=now))
        db.add(PlatformRunSuggestion(run_id=rid, session_id=sid, owner_id=owner_a, status="ready", ghost_prompt="清洗进水滤网的分步操作", follow_ups_json=["清洗进水滤网的分步操作"], created_at=now, updated_at=now))
        db.commit()

    # L1 turn_cache hit
    svc = AutocompleteService(session_factory, SimpleNamespace(autocomplete_llm_enabled=False, autocomplete_timeout_ms=100))
    r_l1 = await svc.complete(owner_a, prefix="清洗进水", last_run_id=rid)
    assert r_l1["source"] == "turn_cache"
    assert r_l1["completion"] == "滤网的分步操作"

    # L2 owner history hit
    r_l2 = await svc.complete(owner_a, prefix="统计近30天")
    assert r_l2["source"] == "prefix_trie"
    assert r_l2["completion"] == "华东大区销量"

    # Cross-owner history MUST NOT leak
    r_leak = await svc.complete(owner_a, prefix="机密订单")
    assert r_leak["completion"] == ""
    assert r_leak["source"] == "none"

    # L3 timeout degrades silently to empty
    async def slow_ac(_m, _p):
        await asyncio.sleep(0.5)
        return "不会返回"

    svc_l3 = AutocompleteService(session_factory, SimpleNamespace(autocomplete_llm_enabled=True, autocomplete_timeout_ms=50), llm_caller=slow_ac)
    r_timeout = await svc_l3.complete(owner_a, prefix="一个全新的长前缀")
    assert r_timeout["completion"] == ""
    assert r_timeout["source"] == "none"

    engine.dispose()
