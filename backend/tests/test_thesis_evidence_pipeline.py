from types import SimpleNamespace
from unittest.mock import AsyncMock, Mock

import pytest
from sqlalchemy import create_engine, select

from zhanggui.catalog.models import SpecValue
from zhanggui.catalog.quality import located_specification
from zhanggui.core.config import Settings
from zhanggui.core.errors import PlatformError
from zhanggui.knowledge.ingestion.errors import IngestionError
from zhanggui.knowledge.ingestion.vector_writer import VectorWriter
from zhanggui.knowledge.repository import KnowledgeChunk
from zhanggui.knowledge.retrieval import fuse_candidate_union
from zhanggui.knowledge.sufficiency import assess
from zhanggui.knowledge.sufficiency import citation_numbers
from zhanggui.orchestration.auto_router import AutoRouter
from zhanggui.unified.capability import UnifiedServiceExecutor


DOCUMENTS = [{"document_id": "doc", "revision_id": "current", "title": "User Manual"}]


def chunk(text, identifier="first", revision="current"):
    return KnowledgeChunk(identifier, text, "Manual", "", "", 0.8, document_id="doc", revision_id=revision)


def test_verified_spec_query():
    with create_engine("sqlite://").connect() as connection:
        sql = connection.exec_driver_sql
        sql("CREATE TABLE catalog_spec_values (sku_id, quality, source_title, source_excerpt, source_document_sha256, source_url, numeric_value, boolean_value, text_value)")
        sql("CREATE TABLE catalog_document_links (id, sku_id, confirmed, document_id, revision_id, source_document_sha256, source_url)")
        sql("CREATE TABLE knowledge_ingest_documents (id, sha256, published_revision_id)")
        sql("CREATE TABLE knowledge_ingest_revisions (id, document_id, status)")
        sql("CREATE TABLE knowledge_ingest_sources (published_sha256)")
        sql("INSERT INTO knowledge_ingest_sources VALUES ('doc')")
        sql("INSERT INTO knowledge_ingest_documents VALUES ('doc','hash','current')")
        sql("INSERT INTO knowledge_ingest_revisions VALUES ('current','doc','published')")
        sql("INSERT INTO catalog_document_links VALUES ('link','sku',1,'doc','current','hash','url')")
        sql("INSERT INTO catalog_spec_values VALUES ('sku','known','title','quote',NULL,'url',0,NULL,NULL)")
        query = select(SpecValue.sku_id).where(*located_specification())
        assert connection.scalar(query) == "sku"
        sql("UPDATE catalog_spec_values SET numeric_value=NULL, boolean_value=0, source_document_sha256='wrong'")
        assert connection.scalar(query) is None
        sql("UPDATE catalog_spec_values SET source_document_sha256='hash'")
        assert connection.scalar(query) == "sku"
        sql("UPDATE knowledge_ingest_documents SET published_revision_id='new'")
        assert connection.scalar(query) is None


@pytest.mark.asyncio
async def test_direct_service_rechecks_pending_selection_and_grants():
    service = UnifiedServiceExecutor(Settings(), None, None)
    service.scopes.grants = AsyncMock(return_value=[])
    context = SimpleNamespace(owner_id="user", session_id="thread")
    pending = {"thread_id": "thread", "context": {"owner_id": "user", "goals": ["order", "logistics"]},
               "field": "order_id", "options": [{"value": "selection", "entity_value": "order"}]}
    for answer, code in [("修改地址", "ACTION_NOT_IMPLEMENTED"), ("unknown", "STALE_INPUT")]:
        with pytest.raises(PlatformError) as error:
            await service.execute_direct({"pending_action": pending, "answer": answer}, context)
        assert error.value.code == code
    result = await service.execute_direct({"pending_action": pending, "answer": "selection"}, context)
    assert AutoRouter._item("service", result)["status"] == "insufficient_evidence"
    assert [item["goal"] for item in result["outcomes"]] == ["order", "logistics"]
    context.owner_id = "other"
    with pytest.raises(PlatformError) as error:
        await service.execute_direct({"pending_action": pending, "answer": "selection"}, context)
    assert error.value.code == "STALE_ACTION"


def test_dual_write_requires_matching_readback():
    writer = VectorWriter(Settings(knowledge_native_bm25_enabled=True))
    writer._client = Mock()
    row = dict(chunk_id="one", revision_id="rev", document_id="doc", content="body", title="title", parent_title="", item_name="")
    writer.upsert([row], [[0.1] * 1024])
    dense, sparse = writer.client.upsert.call_args_list
    assert dense.kwargs["collection_name"] != sparse.kwargs["collection_name"]
    sparse_row = {**row, "bm25_text": sparse.kwargs["data"][0]["bm25_text"]}
    writer.client.get.side_effect = [[row], [sparse_row], [row], [{**sparse_row, "content": "changed"}]]
    writer.finish("rev", ["one"])
    with pytest.raises(IngestionError):
        writer.finish("rev", ["one"])


def test_weighted_rrf_deduplicates_before_ranking():
    first, second, third = [chunk(name, name) for name in ("first", "second", "third")]
    result = fuse_candidate_union([first, first, second], [third, second, second, first],
                                  limit=3, max_sparse_additions=1, sparse_weight=2)
    assert result == [second, first, third]


@pytest.mark.parametrize("text", ["LAN 1~4 LED / WAN (Internet) LED", "12 Connect the WAN port to modem",
                                  "1 个 WAN 指示灯", "章节 4 LAN 接口", "USB 3.0、LAN 口"])
def test_numbers_do_not_prove_counts(text):
    assert assess("WAN 和 LAN 口各有几个？", [chunk(text)], DOCUMENTS).status == "insufficient"


def test_partial_and_bound_citations():
    question = "WAN 和 LAN 口各有几个？"
    rows = [chunk("1 个 WAN 口"), chunk("4 x LAN ports", "second")]
    partial = assess(question, rows[:1], DOCUMENTS)
    assert partial.status == "partially_supported" and partial.missing == ["LAN数量"]
    decision = assess(question, rows, DOCUMENTS)
    assert decision.status == "supported"
    assert decision.citations_valid("WAN [1] LAN [2]", 2)
    assert decision.citations_valid("WAN【1】LAN【2】", 2)
    for text in ("无引用", "[1]", "[1][2][3]", "[0][1][2]"):
        assert not decision.citations_valid(text, 2)
    assert assess(question, rows, [], ambiguous=True).status == "ambiguous"
    assert assess(question, [chunk("1 个 WAN 口", revision="old")], DOCUMENTS).status == "withheld"
    assert assess("当前库存是多少？", rows, DOCUMENTS).status == "insufficient"
    assert assess("如何设置访客网络？", [chunk("Guest Network")], DOCUMENTS).status == "insufficient"
    assert assess("如何设置访客网络？", [chunk("Select Guest Network")], DOCUMENTS).status == "supported"


def test_citation_numbers_are_shared_by_validation_and_blocks():
    assert citation_numbers("结论【1】并补充 [2][3]") == [1, 2, 3]
    assert citation_numbers("异常 [9999999] 后续 [1]") == [1]
    decision = assess("WAN 和 LAN 口各有几个？", [chunk("1 个 WAN 口"), chunk("4 x LAN ports", "second")], DOCUMENTS)
    assert not decision.citations_valid("WAN [9999999] LAN [2]", 2)


def test_schema_driven_evidence_distinguishes_missing_conflicting_and_supported_values():
    dictionary = [{"label": "承载能力", "value_type": "number", "canonical_unit": "kg"},
                  {"label": "可折叠", "value_type": "boolean"}]
    decision = assess("承载能力和可折叠性如何？", [chunk("承载能力：1 kg"), chunk("承载能力：1000 g", "second")],
                      DOCUMENTS, specifications=dictionary)
    assert decision.status == "partially_supported"
    assert decision.missing == ["可折叠"]
    assert decision.citation_error("承载能力为 1000 g。［1］\n可折叠：资料未提供。", 2) is None
    assert decision.citation_error("承载能力为 5 kg。[1]", 2) == "unsupported_claim"
    assert decision.citation_error("承载能力 1 kg [1,2]", 2) == "invalid_format"
    assert decision.citation_error("资料不足，打开管理页面。", 2) == "missing_citation"
    assert decision.citation_error("承载能力为 1 kg！【1】\n可折叠：资料未提供。", 2) is None
    conflict = assess("承载能力是多少？", [chunk("承载能力：1 kg"), chunk("承载能力：2 kg", "second")],
                      DOCUMENTS, specifications=dictionary[:1])
    assert conflict.status == "insufficient"
    assert conflict.conflicts == ("承载能力",)


@pytest.mark.parametrize(("question", "label", "text", "topic"), [
    ("比较无线频段", "频段", "2.4GHz and 5GHz dual bands", "无线频段"),
    ("比较 USB 接口", "接口", "Provides two USB ports", "USB"),
])
def test_attribute_alias_is_not_a_second_fact_inside_a_specific_mention(question, label, text, topic):
    decision = assess(question, [chunk(text)], DOCUMENTS, specifications=[{"label": label, "value_type": "text"}])
    assert decision.status == "supported"
    assert decision.references == {topic: [1]}


def test_neutral_heading_needs_no_citation_but_action_and_factual_headings_do():
    decision = assess("USB 接口", [chunk("提供 USB 接口")], DOCUMENTS)
    assert decision.citation_error("已知 USB 接口信息：\n提供 USB 接口 [1]。", 1) is None
    assert decision.citation_error("支持 USB 接口的依据：\n提供 USB 接口 [1]。", 1) == "unsupported_claim"
    assert decision.citation_error("打开 USB 接口的步骤：\n提供 USB 接口 [1]。", 1) == "unsupported_claim"


def test_procedure_citations_distinguish_descriptive_and_action_evidence():
    overview = chunk("Guest wireless network provides isolated Internet access")
    step = chunk("Select Guest Network in the menu", "step")
    decision = assess("如何配置访客网络？", [overview, step], DOCUMENTS)
    assert decision.references == {"访客网络": [1, 2]}
    assert decision.action_references == {"访客网络": [2]}
    assert decision.citation_error("访客网络提供独立访问 [1]。\n选择访客网络 [2]。", 2) is None
    assert decision.citation_error("访客网络提供互联网连接 [1]。\n选择访客网络 [2]。", 2) is None
    assert decision.citation_error("连接设备并启用访客网络 [1]。", 2) == "unsupported_claim"
    assert decision.citation_error("选择访客网络 [1]。", 2) == "unsupported_claim"
    assert decision.citation_error("访客网络的具体参数：现有资料未覆盖。\n选择访客网络 [2]。", 2) is None
    assert decision.citation_error("资料未覆盖但是可以启用访客网络 [1]。", 2) == "unsupported_claim"
    assert assess("如何配置访客网络？", [overview], DOCUMENTS).status == "insufficient"
    assert decision.citation_error("可按以下资料设置访客网络：\n选择访客网络 [2]。", 2) is None
    assert decision.citation_error("除上述步骤外，资料未提供保存步骤。\n选择访客网络 [2]。", 2) is None
    assert decision.citation_error("请保存访客网络设置。", 2) == "missing_citation"


def test_native_bm25_uses_published_snapshot_without_dense_threshold():
    from zhanggui.knowledge.repository import KnowledgeVectorStore

    store = KnowledgeVectorStore(Settings(), ingestion=True)
    store._client = Mock()
    row = dict(chunk_id="one", revision_id="rev-0", document_id="doc", content="evidence", title="manual",
               parent_title="", item_name="", page_start=1, page_end=2)
    store.client.search.return_value = [[{"entity": row, "distance": .01}]]
    store.client.query.return_value = [row]
    revisions = [f"rev-{index}" for index in range(8)]
    candidates = store.search_bm25("exact term", revision_ids=revisions, limit=20)
    assert [candidate.chunk_id for candidate in candidates] == ["one"]
    assert '"rev-7"' in store.client.search.call_args.kwargs["filter"]
    store.client.query.return_value = [{**row, "content": "stale index value"}]
    assert store.search_bm25("exact term", revision_ids=revisions, limit=20) == []


@pytest.mark.asyncio
async def test_citation_repair_buffers_attempts_and_rechecks_guard():
    from zhanggui.knowledge.capability import KnowledgeExecutor

    engine = KnowledgeExecutor(Settings())
    evidence = [chunk("承载能力：1 kg")]
    decision = assess("承载能力", evidence, DOCUMENTS,
                      specifications=[{"label": "承载能力", "value_type": "number", "canonical_unit": "kg"}])
    engine.answer = AsyncMock(side_effect=["承载能力 1 kg [2]", "承载能力 1 kg [1]"])
    guard = AsyncMock()
    assert await engine.answer_with_fallback("承载能力", evidence, assessment=decision, guard=guard) == ("承载能力 1 kg [1]", False)
    assert engine.answer.await_count == 2
    assert all(not call.kwargs["allow_token_delivery"] for call in engine.answer.await_args_list)
    assert guard.await_count == 2
    engine.answer = AsyncMock(return_value="承载能力 1 kg [2]")
    with pytest.raises(PlatformError) as error:
        await engine.answer_with_fallback("承载能力", evidence, assessment=decision, guard=guard)
    assert error.value.code == "KNOWLEDGE_CITATION_UNVERIFIED"
    assert engine.answer.await_count == 2
