import importlib.util
import json
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import AsyncMock

import httpx
import pytest


def stage_b_module():
    source = Path(__file__).resolve().parents[2] / "scripts/backend-acceptance-stage-b.py"
    specification = importlib.util.spec_from_file_location("acceptance_stage_b", source)
    module = importlib.util.module_from_spec(specification)
    specification.loader.exec_module(module)
    return module


def parser():
    return stage_b_module().acceptance_sse_packets


def readback_module():
    source = Path(__file__).resolve().parents[2] / "scripts/backend-acceptance-service-readback.py"
    specification = importlib.util.spec_from_file_location("acceptance_service_readback", source)
    module = importlib.util.module_from_spec(specification)
    specification.loader.exec_module(module)
    return module


def test_structured_multi_goal_verification_rejects_keyword_only_or_mismatch():
    evaluate = readback_module().evaluate_structured_multi_goal
    valid_payload = {
        "outcomes": [
            {"goal": "order", "status": "succeeded", "evidence_ids": []},
            {"goal": "logistics", "status": "succeeded", "evidence_ids": []},
            {"goal": "eligibility", "status": "succeeded", "evidence_ids": []},
        ],
        "capability_results": [
            {"capability_id": "business.order.get", "step_id": "order", "status": "succeeded", "data": {"order_id": "ORD-1", "items": [{"sku_name": "Demo"}]}},
            {"capability_id": "business.logistics.get", "step_id": "logistics", "status": "succeeded", "data": {"records": []}},
            {"capability_id": "business.postsale.evaluate", "step_id": "eligibility", "status": "succeeded", "data": {"eligibility": "eligible", "submitted": False}},
        ],
    }
    ok = evaluate(valid_payload, expected_order_id="ORD-1")
    assert ok["structured_present"] is True
    assert ok["all_goals_valid"] is True
    assert ok["order_match"] is True

    mismatch = evaluate(valid_payload, expected_order_id="ORD-OTHER")
    assert mismatch["order_match"] is False

    keyword_only = {"blocks": [{"type": "text", "text": "订单 物流 售后"}]}
    bad = evaluate(keyword_only)
    assert bad["structured_present"] is False
    assert bad["all_goals_valid"] is False


def test_sse_comments_and_crlf():
    body = ': heartbeat\r\n\r\nid: 7\r\ndata: {"sequence": 7,\r\ndata: "run_id": "demo"}\r\n\r\n'
    assert parser()(body) == [{"sequence": 7, "run_id": "demo"}]


@pytest.mark.parametrize("body", [
    'data: {"sequence": 1}\n\n',
    'id: 2\ndata: {"sequence": 1}\n\n',
    'id: 1\nid: 1\ndata: {"sequence": 1}\n\n',
    'id: invalid\ndata: {"sequence": 1}\n\n',
])
def test_sse_rejects_invalid_event_identity(body):
    with pytest.raises(ValueError):
        parser()(body)


@pytest.mark.asyncio
async def test_lost_product_receipt_is_reconciled_and_demo_account_disabled(monkeypatch):
    from zhanggui.auth.middleware import COOKIE
    from zhanggui.core import config, database

    account = {}
    requested = []
    scalar_results = iter(["distinct-admin-owner", "demo-product", 0])
    connection = SimpleNamespace(scalar=AsyncMock(side_effect=lambda *args: next(scalar_results)))

    class ConnectionContext:
        async def __aenter__(self):
            return connection

        async def __aexit__(self, *arguments):
            return False

    engine = SimpleNamespace(connect=ConnectionContext, dispose=AsyncMock())
    monkeypatch.setattr(config, "load_settings", lambda: SimpleNamespace())
    monkeypatch.setattr(database, "create_database_engine", lambda settings: engine)

    def handle(request):
        path = request.url.path
        requested.append((request.method, path))
        payload = json.loads(request.content) if request.content else {}
        if path == "/api/v1/auth/me":
            return httpx.Response(200, json={"user": {"id": "admin-account", "roles": ["super_admin"], "must_change_password": False}})
        if path == "/api/v1/admin/accounts" and request.method == "POST":
            account.update(payload, id="demo-account")
            return httpx.Response(200, json={"id": account["id"], "username": account["username"], "version": 1})
        if path == "/api/v1/auth/login":
            return httpx.Response(200, json={}, headers={"set-cookie": COOKIE + "=demo-session; Path=/"})
        if path in {"/api/v1/auth/password", "/api/v1/auth/logout"}:
            return httpx.Response(200, json={})
        if path == "/api/v1/catalog/categories":
            return httpx.Response(200, json={"items": [{"id": "demo-category"}]})
        if path == "/api/v1/catalog/admin/products":
            raise httpx.ReadTimeout("receipt lost", request=request)
        if path.startswith("/api/v1/catalog/admin/commands/accept_b_create_"):
            return httpx.Response(200, json={"found": True, "result": {"sku_id": "demo-sku"}})
        if path == "/api/v1/admin/accounts/demo-account" and request.method == "PATCH":
            assert payload == {"active": False}
            return httpx.Response(200, json={})
        raise AssertionError((request.method, path))

    module = stage_b_module()
    client_factory = httpx.AsyncClient
    transport = httpx.MockTransport(handle)
    monkeypatch.setattr(module.httpx, "AsyncClient", lambda **kwargs: client_factory(transport=transport, **kwargs))
    async with client_factory(transport=transport, base_url="http://acceptance.local") as admin:
        report = await module.accept_stage_b(admin)
    assert report["status"] == "failed"
    assert report["module_results"]["M2"] == "failed"
    assert report["module_results"]["M6"] == "pending"
    assert report["mutations"][0]["active_after_cleanup"] is False
    assert report["mutations"][1] == {"type": "catalog_product", "id": "demo-product", "sku_id": "demo-sku",
                                       "retention": "retained_labeled_demo", "knowledge_source": False}
    assert all("admin-account" not in path for method, path in requested if method == "PATCH")
    engine.dispose.assert_awaited_once()
