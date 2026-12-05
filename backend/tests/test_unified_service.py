from datetime import datetime, timedelta
from types import SimpleNamespace
from unittest.mock import AsyncMock

import pytest

from zhanggui.core.config import Settings
from zhanggui.core.errors import PlatformError
from zhanggui.knowledge.repository import KnowledgeChunk
from zhanggui.unified.capability import UnifiedServiceExecutor
from zhanggui.unified.contracts import check_idempotency, evaluate_eligibility, query_goals, request_hash


def test_goals_and_write_boundary():
    assert query_goals("查订单物流，给出联网排查依据和售后资格") == ["logistics", "troubleshooting", "eligibility"]
    with pytest.raises(PlatformError, match="写入"):
        query_goals("帮我取消订单")


def test_missing_delivery_date_never_uses_creation_date():
    result = evaluate_eligibility(330, None, 7, now=datetime(2026, 12, 5))
    assert result["eligibility"] == "undetermined"
    assert result["missing_inputs"] == ["delivered_time"]
    assert not result["submitted"]


@pytest.mark.parametrize("days,expected", [(0, "eligible"), (7, "eligible"), (8, "ineligible"), (-1, "undetermined")])
def test_window_has_explicit_boundary(days, expected):
    now = datetime(2026, 12, 5, 12)
    assert evaluate_eligibility(330, now - timedelta(days=days), 7, now=now)["eligibility"] == expected


def test_idempotency_compares_body_not_just_session():
    first = request_hash("query", {"session_id": "same", "query": "one"})
    assert first == request_hash("query", {"query": "one", "session_id": "same"})
    with pytest.raises(PlatformError):
        check_idempotency(first, request_hash("query", {"session_id": "same", "query": "two"}))


def test_window_preserves_existing_whole_day_semantics():
    now = datetime(2026, 12, 5, 12)
    result = evaluate_eligibility(330, now - timedelta(days=7, hours=23), 7, now=now)
    assert result["eligibility"] == "eligible"
    assert result["window_basis"] == "elapsed_whole_days"


def executor():
    service = UnifiedServiceExecutor(Settings(APP_ENV="local"), None, None)
    service.cases.get = AsyncMock(return_value={"session_id": "session"})
    service.scopes.grants = AsyncMock(return_value=[])
    return service


@pytest.mark.asyncio
async def test_no_grant_cannot_fall_back_to_default_customer():
    service = executor()
    result = await service.execute({"query": "查订单物流", "case_id": "case"}, SimpleNamespace(owner_id="owner", session_id="session"))
    assert result["case_status"] == "needs_review"
    assert result["warnings"][0]["code"] == "CUSTOMER_SCOPE_REQUIRED"


@pytest.mark.asyncio
async def test_opaque_selection_is_rechecked_against_current_grants():
    service = executor()
    service.scopes.grants.return_value = [{"customer_id": "different", "demo": False}]
    pending = {"context": {"query": "查物流", "goals": ["logistics"]}, "field": "customer_id",
               "options": [{"value": "opaque", "entity_value": "revoked", "label": "客户"}]}
    with pytest.raises(PlatformError) as caught:
        await service.execute({"case_id": "case", "answer": "opaque", "pending_action": pending}, SimpleNamespace(owner_id="owner", session_id="session"))
    assert caught.value.code == "CUSTOMER_SCOPE_REQUIRED"


@pytest.mark.asyncio
async def test_no_mapping_does_not_call_embedding_or_search():
    service = executor()
    service.scopes.product = AsyncMock(return_value=None)
    service.knowledge.retrieve = AsyncMock()
    result, _ = await service.read_goal("troubleshooting", {}, SimpleNamespace(order_id="order", order_status="已签收"), {"sku_id": "sku"}, "now")
    assert result.status == "insufficient_evidence"
    service.knowledge.retrieve.assert_not_awaited()


@pytest.mark.asyncio
async def test_published_scope_and_one_answer_with_evidence():
    service = executor()
    service.scopes.product = AsyncMock(return_value={"product_id": "product"})
    service.scopes.revisions = AsyncMock(return_value=["revision"])
    service.knowledge.retrieve = AsyncMock(return_value=[KnowledgeChunk(
        chunk_id="chunk", content="先检查线缆", title="手册", parent_title="联网", item_name="设备", score=0.8,
        document_id="document", revision_id="revision", page_start=2,
    )])
    service.knowledge.answer = AsyncMock(return_value="先检查线缆 [1]")
    result, blocks = await service.read_goal("troubleshooting", {"query": "联网排查"}, SimpleNamespace(order_id="order", order_status="已签收"), {"sku_id": "sku"}, "now")
    assert result.status == "succeeded"
    service.knowledge.retrieve.assert_awaited_once_with("联网排查", revision_ids=["revision"])
    service.knowledge.answer.assert_awaited_once()
    assert blocks[1]["citation"]["revisionId"] == "revision"


@pytest.mark.asyncio
async def test_withdrawn_revision_cannot_become_an_answer():
    service = executor()
    service.scopes.product = AsyncMock(return_value={"product_id": "product"})
    service.scopes.revisions = AsyncMock(side_effect=[["revision"], []])
    service.knowledge.retrieve = AsyncMock(return_value=[KnowledgeChunk(
        chunk_id="chunk", content="旧资料", title="手册", parent_title="联网", item_name="设备", score=0.8,
        document_id="document", revision_id="revision",
    )])
    service.knowledge.answer = AsyncMock()
    result, _ = await service.read_goal("troubleshooting", {"query": "联网排查"}, SimpleNamespace(order_id="order", order_status="已签收"), {"sku_id": "sku"}, "now")
    assert result.status == "insufficient_evidence"
    service.knowledge.answer.assert_not_awaited()
