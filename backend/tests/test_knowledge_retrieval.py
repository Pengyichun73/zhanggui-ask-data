import asyncio
from dataclasses import replace
from unittest.mock import AsyncMock

import pytest

from zhanggui.core.config import Settings
from zhanggui.core.errors import PlatformError
from zhanggui.knowledge.capability import KnowledgeExecutor
from zhanggui.knowledge.repository import KnowledgeChunk
from zhanggui.knowledge.retrieval import (
    bounded_candidates,
    budgeted_windows,
    expand_technical_query,
    fuse_candidates,
    lexical_rank,
)


def chunk(identifier: str, content: str, *, relation: str = "") -> KnowledgeChunk:
    return KnowledgeChunk(
        chunk_id=identifier,
        content=content,
        title="设备手册",
        parent_title="无线设置",
        item_name="路由器",
        score=0.8,
        document_id="document-1",
        revision_id="revision-1",
        relation_type=relation,
    )


def test_lexical_rank_normalizes_chinese_and_model_identifiers():
    exact = chunk("exact", "AC10 V4.0 支持修改 Wi-Fi 名称和密码")
    partial = chunk("partial", "AC10 V4.0 无线网络设置")

    ranked = lexical_rank("AC10 V4.0 修改 Wi-Fi 密码", [partial, exact])

    assert ranked == [exact, partial]


def test_query_expansion_adds_power_management_terms_for_standby_questions():
    expanded = expand_technical_query("屏幕显示琥珀色，待机时如何恢复画面？")

    assert "Standby" in expanded
    assert "Management" in expanded
    assert "1920" not in expanded


def test_fusion_never_adds_a_candidate_missing_from_dense_retrieval():
    admitted = chunk("admitted", "AC10 V4.0 Wi-Fi 设置")
    lexical_only = chunk("lexical-only", "AC10 V4.0 Wi-Fi 设置")

    result = fuse_candidates([admitted], [lexical_only], limit=10)

    assert result == [admitted]


def test_fusion_uses_rrf_order_and_preserves_relation_identity():
    first = chunk("first", "AC10 V4.0 设置")
    second = chunk("second", "AC10 V4.0 密码")
    correction = chunk("first", "AC10 V4.0 设置", relation="errata")

    result = fuse_candidates([first, second, correction], [second, first], limit=10)

    assert result == [first, second, correction]


def test_budgeted_windows_respects_total_and_per_chunk_caps():
    chunks = [chunk(str(index), ("前段。" * 300) + f"目标词{index}" + ("后段。" * 300)) for index in range(8)]

    windows = budgeted_windows("目标词", chunks, max_windows=11, per_chunk=2)

    assert len(windows) == 11
    assert all(0 <= index < len(chunks) for index, _ in windows)
    assert max(sum(item[0] == index for item in windows) for index in range(len(chunks))) <= 2


def test_bounded_candidates_reserves_primary_and_governed_supplements():
    chunks = [chunk("supplement-1", "补充资料", relation="supplement"),
              chunk("primary", "主手册"), chunk("supplement-2", "勘误资料", relation="errata"),
              chunk("other", "其他主手册")]

    result = bounded_candidates(chunks, limit=3)

    assert [item.chunk_id for item in result] == ["supplement-1", "primary", "supplement-2"]


@pytest.mark.asyncio
@pytest.mark.parametrize("retrieval_order", [False, True])
@pytest.mark.parametrize("failure", ["timeout", "provider"])
async def test_rerank_failure_preserves_admitted_candidates_and_fallback_order(retrieval_order, failure):
    executor = KnowledgeExecutor(Settings(KNOWLEDGE_RERANK_BUDGET_ENABLED=True))
    first = chunk("first", "已授权的资料一")
    second = chunk("second", "已授权的资料二")
    second = replace(second, score=0.95)
    error = TimeoutError() if failure == "timeout" else PlatformError("RERANK_UNAVAILABLE", "服务暂不可用", 503)
    executor._rank_chunks = AsyncMock(side_effect=error)

    selected = await executor._rerank("设备问题", [first, second], retrieval_order=retrieval_order)

    assert selected == ([first, second] if retrieval_order else [second, first])
    executor._rank_chunks.assert_awaited_once()


@pytest.mark.asyncio
async def test_provider_timeout_inside_rerank_task_group_uses_dense_fallback(monkeypatch):
    executor = KnowledgeExecutor(Settings(KNOWLEDGE_RERANK_BUDGET_ENABLED=True))
    first = chunk('first', '已授权的资料一')
    second = replace(chunk('second', '已授权的资料二'), score=0.95)

    class FailingReranker:
        async def rerank(self, query, documents, limit):
            raise TimeoutError('provider')

        async def __aenter__(self):
            return self

        async def __aexit__(self, exc_type, exc, traceback):
            return None

    monkeypatch.setattr('zhanggui.knowledge.capability.SiliconFlowReranker', lambda settings: FailingReranker())

    assert await executor._rerank('设备问题', [first, second]) == [second, first]


@pytest.mark.asyncio
async def test_rerank_budget_cancels_slow_stage_without_late_results():
    executor = KnowledgeExecutor(Settings(KNOWLEDGE_RERANK_BUDGET_ENABLED=True).model_copy(
        update={"knowledge_rerank_timeout_seconds": 0.01}))
    closed = asyncio.Event()
    candidates = [chunk("one", "已授权的资料一"), chunk("two", "已授权的资料二")]

    async def slow_rank(*args):
        try:
            await asyncio.Event().wait()
        finally:
            closed.set()

    executor._rank_chunks = slow_rank

    assert await asyncio.wait_for(executor._rerank("设备问题", candidates), 1) == candidates
    assert closed.is_set()


@pytest.mark.asyncio
async def test_rerank_cancellation_propagates_instead_of_returning_success():
    executor = KnowledgeExecutor(Settings(KNOWLEDGE_RERANK_BUDGET_ENABLED=True))
    executor._rank_chunks = AsyncMock(side_effect=asyncio.CancelledError())

    with pytest.raises(asyncio.CancelledError):
        await executor._rerank("设备问题", [chunk("one", "资料一"), chunk("two", "资料二")])
