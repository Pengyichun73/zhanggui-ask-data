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
