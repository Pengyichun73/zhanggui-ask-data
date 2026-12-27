from datetime import datetime, timedelta
from types import SimpleNamespace
from unittest.mock import AsyncMock

import pytest

from zhanggui.core.config import Settings
from zhanggui.core.errors import PlatformError
from zhanggui.knowledge.repository import KnowledgeChunk
from zhanggui.unified.capability import UnifiedServiceExecutor
from zhanggui.unified.contracts import check_idempotency, evaluate_eligibility, explicit_order_id, query_goals, request_hash, technical_question


@pytest.mark.parametrize("query,model,expected", [
    ("请查询订单与物流，根据FA507NU对应手册排查：笔记本如何连接外部显示器？同时检查售后资格并给出依据。", "FA507NU", "笔记本如何连接外部显示器"),
    ("请查询订单与物流，根据AC10 V4.0对应手册说明如何修改Wi-Fi名称和密码，并检查售后资格及判断依据。", "AC10 V4.0", "如何修改Wi-Fi名称和密码"),
    ("查询订单物流。设备连接笔记本后没有画面，请根据对应型号的使用手册提供排查步骤。如果仍无法解决，请检查该订单是否满足售后申请条件。", "", "设备连接笔记本后没有画面；排查步骤；如果仍无法解决"),
    ("联网排查", "", "联网排查"),
    ("查询订单并检查售后资格", "", ""),
    ("根据FA507NU手册排查：B3-999H如何安装？", "FA507NU", "B3-999H如何安装"),
])
def test_technical_question_excludes_business_goals(query, model, expected):
    assert technical_question(query, model) == expected


@pytest.mark.parametrize("query,expected", [
    ("订单号：ord123456，查询物流", "ord123456"),
    ("订单号为 old-order_01", "old-order_01"),
    ("帮我查订单物流", None),
    ("订单号：" + "a" * 51, None),
])
def test_explicit_order_requires_label_and_bounded_identifier(query, expected):
    assert explicit_order_id(query) == expected


@pytest.mark.asyncio
async def test_explicit_order_never_bypasses_customer_grant():
    service = executor()
    result = await service.execute({"query": "订单号：ord123456，查询物流", "case_id": "case"},
        SimpleNamespace(owner_id="owner", session_id="session"))
    assert result["warnings"][0]["code"] == "CUSTOMER_SCOPE_REQUIRED"


def test_goals_and_write_boundary():
    assert query_goals("查订单物流，给出联网排查依据和售后资格") == ["order", "logistics", "troubleshooting", "eligibility"]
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
    service.scopes.knowledge_scope = AsyncMock(return_value={"product": None, "documents": []})
    service.scopes.catalog_knowledge_scope = AsyncMock(return_value={"product": None, "documents": []})
    return service


@pytest.mark.asyncio
async def test_no_grant_cannot_fall_back_to_default_customer():
    service = executor()
    result = await service.execute({"query": "查订单物流", "case_id": "case"}, SimpleNamespace(owner_id="owner", session_id="session"))
    assert result["case_status"] == "needs_review"
    assert result["warnings"][0]["code"] == "CUSTOMER_SCOPE_REQUIRED"


@pytest.mark.asyncio
@pytest.mark.parametrize("grant_count,expected_code", [(0, "CUSTOMER_SCOPE_REQUIRED"), (101, "CUSTOMER_SCOPE_TOO_LARGE")])
async def test_explicit_catalog_manual_can_continue_when_order_scope_is_unavailable(grant_count, expected_code):
    service = executor()
    service.scopes.grants = AsyncMock(return_value=[{"customer_id": f"customer-{index}", "demo": True}
                                                     for index in range(grant_count)])
    scope = {"product": {"product_id": "p1", "model_code": "AC10 V4.0", "basis": "演示映射"},
             "documents": [{"document_id": "manual", "revision_id": "rev1", "title": "Tenda AC10 V4.0 用户手册", "basis": "已确认"}]}
    service.cases.get.return_value["catalog_sku_hint"] = "sku1"
    service.scopes.catalog_knowledge_scope = AsyncMock(return_value=scope)
    service.knowledge.catalog = AsyncMock(return_value=[scope["documents"][0]])
    service.knowledge.retrieve = AsyncMock(return_value=[KnowledgeChunk(
        "chunk1", "改 Wi-Fi 的手册步骤" * 8, "Tenda AC10 V4.0 用户手册", "网络设置", "Wi-Fi", .9,
        document_id="manual", revision_id="rev1", page_start=3,
    )])
    service.knowledge.answer_with_fallback = AsyncMock(return_value=("依据手册设置 Wi-Fi。", False))

    result = await service.execute(
        {"query": "我有 Tenda AC10 V4.0，先查说明书里的改 Wi-Fi 方法，再看是否有我的订单物流；不要修改订单。", "case_id": "case"},
        SimpleNamespace(owner_id="owner", session_id="session"),
    )

    assert result["case_status"] == "needs_review"
    assert [item["status"] for item in result["capability_results"]] == ["insufficient_evidence", "insufficient_evidence", "succeeded"]
    assert result["capability_results"][-1]["evidence"][0]["revision_id"] == "rev1"
    assert result["capability_results"][0]["warnings"][0]["code"] == expected_code
    assert "业务查询" in result["warnings"][-1]["message"]
    service.knowledge.answer_with_fallback.assert_awaited_once()
    service.scopes.knowledge_scope.assert_not_awaited()
    service.scopes.catalog_knowledge_scope.assert_any_await(
        "sku1", service.settings.knowledge_ingest_collection, service.settings.knowledge_embedding_model,
    )


@pytest.mark.asyncio
async def test_catalog_manual_branch_rechecks_scope_before_returning_answer():
    service = executor()
    scope = {"product": {"product_id": "p1", "model_code": "AC10 V4.0", "basis": "目录"},
             "documents": [{"document_id": "manual", "revision_id": "rev1", "title": "Tenda AC10 V4.0 用户手册", "basis": "已确认"}]}
    changed = {**scope, "documents": []}
    service.cases.get.return_value["catalog_sku_hint"] = "sku1"
    service.scopes.catalog_knowledge_scope = AsyncMock(side_effect=[scope, changed])
    service.knowledge.catalog = AsyncMock(return_value=[scope["documents"][0]])
    service.knowledge.retrieve = AsyncMock(return_value=[KnowledgeChunk(
        "chunk1", "改 Wi-Fi 的手册步骤" * 8, "Tenda AC10 V4.0 用户手册", "网络设置", "Wi-Fi", .9,
        document_id="manual", revision_id="rev1", page_start=3,
    )])
    service.knowledge.answer_with_fallback = AsyncMock(return_value=("依据手册设置 Wi-Fi。", False))

    with pytest.raises(PlatformError, match="资料关联或发布状态已变化"):
        await service.execute(
            {"query": "我有 Tenda AC10 V4.0，先查说明书里的改 Wi-Fi 方法，再看是否有我的订单物流；不要修改订单。", "case_id": "case"},
            SimpleNamespace(owner_id="owner", session_id="session"),
        )
    service.knowledge.answer_with_fallback.assert_awaited_once()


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
    service.scopes.knowledge_scope = AsyncMock(return_value={
        "product": {"product_id": "product", "model_code": "TEST-1", "name": "设备", "basis": "合成测试"},
        "documents": [{"document_id": "document", "revision_id": "revision", "title": "手册", "basis": "合成测试"}],
    })
    service.knowledge.catalog = AsyncMock(return_value=[{"document_id": "document", "revision_id": "revision", "title": "手册"}])
    service.knowledge.retrieve = AsyncMock(return_value=[KnowledgeChunk(
        chunk_id="chunk", content="先检查线缆", title="手册", parent_title="联网", item_name="设备", score=0.8,
        document_id="document", revision_id="revision", page_start=2,
    )])
    service.knowledge.answer = AsyncMock(return_value="先检查线缆 [1]")
    service.check_publication = AsyncMock()
    result, blocks = await service.read_goal("troubleshooting", {"query": "联网排查"}, SimpleNamespace(order_id="order", order_status="已签收"), {"sku_id": "sku"}, "now")
    assert result.status == "succeeded"
    service.knowledge.retrieve.assert_awaited_once_with("联网排查", revision_ids=["revision"], model_code="TEST-1")
    service.knowledge.answer.assert_awaited_once()
    service.check_publication.assert_awaited_once()
    assert blocks[1]["citation"]["revisionId"] == "revision"


@pytest.mark.asyncio
async def test_withdrawn_revision_cannot_become_an_answer():
    service = executor()
    scope = {"product": {"product_id": "product", "model_code": "TEST-1", "name": "设备", "basis": "合成测试"},
             "documents": [{"document_id": "document", "revision_id": "revision", "title": "手册", "basis": "合成测试"}]}
    service.scopes.knowledge_scope = AsyncMock(side_effect=[scope, {"product": scope["product"], "documents": []}])
    service.knowledge.catalog = AsyncMock(return_value=[{"document_id": "document", "revision_id": "revision", "title": "手册"}])
    service.knowledge.retrieve = AsyncMock(return_value=[KnowledgeChunk(
        chunk_id="chunk", content="旧资料", title="手册", parent_title="联网", item_name="设备", score=0.8,
        document_id="document", revision_id="revision",
    )])
    service.knowledge.answer = AsyncMock()
    result, _ = await service.read_goal("troubleshooting", {"query": "联网排查"}, SimpleNamespace(order_id="order", order_status="已签收"), {"sku_id": "sku"}, "now")
    assert result.status == "insufficient_evidence"
    service.knowledge.answer.assert_not_awaited()


@pytest.mark.asyncio
async def test_technical_extraction_cannot_discard_wrong_manual_scope():
    service = executor()
    service.scopes.knowledge_scope = AsyncMock(return_value={
        "product": {"product_id": "product", "model_code": "FA507NU", "name": "设备", "basis": "合成测试"},
        "documents": [{"document_id": "document", "revision_id": "approved", "title": "ASUS FA507NU 用户手册", "basis": "合成测试"}],
    })
    service.knowledge.catalog = AsyncMock(return_value=[
        {"document_id": "document", "title": "ASUS FA507NU 用户手册", "revision_id": "approved"},
        {"document_id": "other", "title": "华为 B3-243H 用户指南", "revision_id": "another"},
    ])
    service.knowledge.retrieve = AsyncMock()
    service.knowledge.answer = AsyncMock()
    result, _ = await service.read_goal("troubleshooting", {"query": "根据B3-243H手册排查：如何连接外部显示器？"},
        SimpleNamespace(order_id="order", order_status="已签收"), {"sku_id": "sku"}, "now")
    assert result.status == "insufficient_evidence"
    assert result.warnings[0]["code"] == "KNOWLEDGE_SCOPE_CONFLICT"
    service.knowledge.retrieve.assert_not_awaited()
    service.knowledge.answer.assert_not_awaited()
