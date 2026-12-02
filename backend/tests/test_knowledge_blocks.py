import pytest

from zhanggui.core.config import Settings
from zhanggui.knowledge.capability import build_context, to_blocks, _truncate_context
from zhanggui.knowledge.repository import KnowledgeChunk, _quote


def _chunk(index: int, size: int = 100) -> KnowledgeChunk:
    return KnowledgeChunk(
        chunk_id=str(index),
        content="x" * size,
        title=f"标题{index}",
        parent_title="父标题",
        item_name="设备",
        score=0.9,
    )


def test_blocks_include_text_and_citations() -> None:
    blocks = to_blocks("回答内容", [_chunk(1), _chunk(2)])
    assert blocks[0] == {"type": "text", "text": "回答内容"}
    assert [block["type"] for block in blocks[1:]] == ["citation", "citation"]
    assert blocks[1]["citation"]["id"] == "1"
    assert blocks[1]["citation"]["documentId"] == "设备"


def test_blocks_without_answer_explain_no_result() -> None:
    blocks = to_blocks("", [])
    assert blocks == [{"type": "text", "text": "未检索到可回答该问题的资料。"}]


def test_context_numbers_chunks_in_order() -> None:
    context = build_context([_chunk(1), _chunk(2)])
    assert context.startswith("[1] ")
    assert "[2] " in context


def test_truncate_stops_at_budget() -> None:
    selected = _truncate_context([_chunk(1, 100), _chunk(2, 100)], max_chars=150)
    assert len(selected) == 1


def test_truncate_always_keeps_first_chunk() -> None:
    selected = _truncate_context([_chunk(1, 500)], max_chars=100)
    assert len(selected) == 1


def test_quote_escapes_milvus_literals() -> None:
    assert _quote('a"b') == '"a\\"b"'
    assert _quote("a\\b") == '"a\\\\b"'


def test_knowledge_settings_defaults() -> None:
    settings = Settings()
    assert settings.knowledge_chunks_collection == "kb_chunks"
    assert settings.knowledge_embedding_model == "BAAI/bge-m3"
    assert settings.knowledge_min_score == pytest.approx(0.25)
