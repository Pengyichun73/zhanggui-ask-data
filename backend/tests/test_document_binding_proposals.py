import json
from types import SimpleNamespace

import pytest

from zhanggui.admin.document_binding_proposer import (
    BindingRecommendation,
    recommend_document_bindings,
    screen_sku_candidates,
)
from zhanggui.admin.proposal_schemas import (
    CreateDocumentBindingProposal,
    CreateLabelProposal,
    ProposalView,
)
from zhanggui.core.errors import PlatformError


def test_screen_sku_candidates_ranks_exact_model_first():
    skus = [
        {"sku_id": "sku-asus-rt-ac68u", "brand": "ASUS", "model_code": "RT-AC68U", "product_name": "RT-AC68U 路由器", "series": "RT"},
        {"sku_id": "sku-asus-rt-ac86u", "brand": "ASUS", "model_code": "RT-AC86U", "product_name": "RT-AC86U 双频路由器", "series": "RT"},
        {"sku_id": "sku-ikea-chair", "brand": "IKEA", "model_code": "MARKUS", "product_name": "办公椅", "series": "Office"},
    ]
    ranked = screen_sku_candidates("ASUS RT-AC86U 使用手册", "本手册适用于 ASUS RT-AC86U 双频无线路由器。", skus, limit=5)
    assert [item["sku_id"] for item in ranked][:2] == ["sku-asus-rt-ac86u", "sku-asus-rt-ac68u"]
    assert all(item["sku_id"] != "sku-ikea-chair" for item in ranked)


@pytest.mark.asyncio
async def test_recommend_document_bindings_accepts_valid_and_rejects_hallucinated_sku(monkeypatch):
    candidates = [
        {"sku_id": "sku-asus-rt-ac86u", "brand": "ASUS", "model_code": "RT-AC86U", "product_name": "RT-AC86U", "series": "RT"},
    ]

    class FakeLLM:
        def __init__(self, response_text: str):
            self.response_text = response_text

        async def ainvoke(self, messages):
            return SimpleNamespace(text=self.response_text)

    valid_json = json.dumps({
        "recommendations": [
            {
                "sku_id": "sku-asus-rt-ac86u",
                "confidence": "high",
                "evidence_excerpt": "ASUS RT-AC86U 双频无线分享器使用手册",
                "reason": "标题与正文型号 RT-AC86U 完全一致",
            }
        ]
    }, ensure_ascii=False)
    monkeypatch.setattr("zhanggui.admin.document_binding_proposer.build_llm", lambda settings: FakeLLM(valid_json))
    recs = await recommend_document_bindings(
        SimpleNamespace(),
        document_title="RT-AC86U 手册",
        excerpt="ASUS RT-AC86U 双频无线分享器使用手册",
        candidates=candidates,
    )
    assert len(recs) == 1
    assert isinstance(recs[0], BindingRecommendation)
    assert recs[0].sku_id == "sku-asus-rt-ac86u"
    assert recs[0].confidence == "high"

    hallucinated_json = json.dumps({
        "recommendations": [
            {
                "sku_id": "sku-invented-model",
                "confidence": "high",
                "evidence_excerpt": "RT-AC86U",
                "reason": "编造的型号",
            }
        ]
    }, ensure_ascii=False)
    monkeypatch.setattr("zhanggui.admin.document_binding_proposer.build_llm", lambda settings: FakeLLM(hallucinated_json))
    with pytest.raises(PlatformError) as exc:
        await recommend_document_bindings(
            SimpleNamespace(),
            document_title="RT-AC86U 手册",
            excerpt="ASUS RT-AC86U",
            candidates=candidates,
        )
    assert exc.value.code == "ADMIN_PROPOSAL_INVALID"
    assert exc.value.status_code == 502


def test_proposal_schemas_validate_both_command_types():
    doc_id = "a" * 64
    rev_id = "b" * 64
    p1 = CreateDocumentBindingProposal(document_ids=[doc_id], idempotency_key="bind-key-1")
    assert p1.command_type == "catalog.document_link.bind"
    p2 = CreateLabelProposal(sku_ids=["sku-1"], variant_label="标准版", idempotency_key="lbl-key-1")
    assert p2.command_type == "catalog.variant_label.set"

    view = ProposalView.model_validate({
        "id": "1" * 32,
        "command_type": "catalog.document_link.bind",
        "status": "pending",
        "version": 1,
        "target_count": 1,
        "preview_hash": "c" * 64,
        "created_at": "2026-12-24T07:00:00Z",
        "expires_at": "2026-12-24T07:30:00Z",
        "resolved_at": None,
        "changes": [
            {
                "document_id": doc_id,
                "document_title": "RT-AC86U 手册",
                "revision_id": rev_id,
                "sku_id": "sku-asus-rt-ac86u",
                "model_code": "RT-AC86U",
                "brand": "ASUS",
                "product_name": "RT-AC86U 路由器",
                "confidence": "high",
                "evidence_excerpt": "ASUS RT-AC86U",
                "reason": "型号精确匹配",
                "already_linked": False,
                "expected_version": 2,
            }
        ],
        "result": None,
    })
    assert view.command_type == "catalog.document_link.bind"
