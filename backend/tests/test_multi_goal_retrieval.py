import asyncio
from dataclasses import replace
from unittest.mock import AsyncMock

import pytest

from zhanggui.core.config import Settings
from zhanggui.core.errors import PlatformError
from zhanggui.knowledge.capability import KnowledgeExecutor, multi_goal_answer_guidance
from zhanggui.knowledge.repository import KnowledgeChunk
from zhanggui.knowledge.retrieval import expand_technical_query, fuse_candidate_union, interleave_evidence, prefer_goal_evidence
from zhanggui.knowledge.scope import resolve_scope, retrieval_goals
from zhanggui.catalog.capability import manual_question_for_item


CATALOG = [
    {"document_id": "laptop", "revision_id": "laptop-v1", "title": "ASUS FA507NU 用户手册"},
    {"document_id": "monitor", "revision_id": "monitor-v1", "title": "ThinkVision T27i-30 用户手册"},
]


def evidence(identifier, *, revision="laptop-v1"):
    return KnowledgeChunk(identifier, "手册原文" * 20, "手册", "接口", "设备", .8,
                          document_id="laptop" if revision == "laptop-v1" else "monitor", revision_id=revision)


def test_two_explicit_questions_bind_each_goal_to_its_original_manual():
    query = "ASUS FA507NU 的 HDMI 能传什么信号？ThinkVision T27i-30 的输入源有哪些？请分别依据各自手册回答。"
    goals = retrieval_goals(query, resolve_scope(query, CATALOG), CATALOG)
    assert [revisions for _, revisions in goals] == [["laptop-v1"], ["monitor-v1"]]


def test_catalog_manual_question_keeps_each_model_target_separate():
    items = [
        {"sku_id": "router", "brand": "Tenda", "model_code": "AC10 V4.0"},
        {"sku_id": "monitor", "brand": "Lenovo", "model_code": "ThinkVision T27i-30"},
    ]
    query = "先比较 Tenda AC10 V4.0 和 ThinkVision T27i-30 的目录规格，再分别查两本手册是否说明各自的接口。"
    router_question = manual_question_for_item(query, items[0], items)
    monitor_question = manual_question_for_item(query, items[1], items)
    assert "AC10 V4.0" in router_question and "接口" in router_question
    assert "ThinkVision T27i-30" not in router_question
    assert "ThinkVision T27i-30" in monitor_question and "接口" in monitor_question
    assert "AC10 V4.0" not in monitor_question


def test_single_manual_second_goal_inherits_only_that_manual():
    query = "ThinkVision T27i-30 输入源可选什么？手册的原生分辨率和刷新率是多少？请分开说明。"
    goals = retrieval_goals(query, resolve_scope(query, CATALOG), CATALOG)
    assert [revisions for _, revisions in goals] == [["monitor-v1"], ["monitor-v1"]]


def test_three_explicit_goals_remain_within_two_manual_revisions():
    query = (
        "ThinkVision T27i-30 的 Input Signal 可选什么？"
        "ThinkVision T27i-30 的原生分辨率和刷新率是多少？"
        "ASUS FA507NU 的 HDMI 输出接口有什么用途？请分别依据各自手册回答。"
    )
    goals = retrieval_goals(query, resolve_scope(query, CATALOG), CATALOG)
    assert len(goals) == 3
    assert [revisions for _, revisions in goals] == [
        ["monitor-v1"], ["monitor-v1"], ["laptop-v1"]
    ]


def test_three_explicit_questions_without_closing_phrase_are_decomposed():
    query = (
        "ThinkVision T27i-30 输入源有哪些？"
        "ThinkVision T27i-30 原生分辨率是多少？"
        "ASUS FA507NU HDMI 有什么用途？"
    )
    goals = retrieval_goals(query, resolve_scope(query, CATALOG), CATALOG)
    assert len(goals) == 3


@pytest.mark.parametrize("query", [
    "ASUS FA507NU HDMI 能传什么信号？不要忽略适用限制。",
    "ASUS FA507NU 能传什么信号？ThinkVision T27i-30 输入源有哪些？不要修改宽带账号。",
    "ASUS FA507NU 能传什么信号？未知设备有哪些输入源？",
    (
        "ThinkVision T27i-30 输入源有哪些？ThinkVision T27i-30 原生分辨率是多少？"
        "ASUS FA507NU HDMI 有什么用途？不要忽略适用限制。"
    ),
    (
        "ThinkVision T27i-30 输入源有哪些？ThinkVision T27i-30 原生分辨率是多少？"
        "未知设备的 HDMI 有什么用途？请分别说明。"
    ),
])
def test_constraints_unknown_targets_and_unbounded_goals_do_not_get_dropped(query):
    assert retrieval_goals(query, resolve_scope(query, CATALOG), CATALOG) == []



def test_goal_evidence_keeps_two_complete_technical_matches_ahead_of_rerank():
    primary = evidence("generic")
    first = evidence("menu", revision="monitor-v1")
    first = replace(first, content="Input Signal menu " * 20)
    second = evidence("ports", revision="monitor-v1")
    second = replace(second, content="Input Signal ports " * 20)
    partial = evidence("partial", revision="monitor-v1")
    partial = replace(partial, content="Input only " * 20)
    selected = prefer_goal_evidence([primary], [partial, first, second], "输入源有哪些", 2)
    assert [chunk.chunk_id for chunk in selected] == ["menu", "ports"]


def test_interleaving_reserves_both_goals_and_deduplicates():
    common = evidence("shared")
    first = [common, evidence("laptop-extra")]
    second = [evidence("monitor", revision="monitor-v1"), common]
    assert interleave_evidence([first, second], 3) == [common, second[0], first[1]]


def test_interleaving_keeps_each_of_three_goals_inside_top_k():
    first = evidence("first", revision="monitor-v1")
    second = evidence("second", revision="monitor-v1")
    third = evidence("third", revision="laptop-v1")
    selected = interleave_evidence([[first], [second], [third]], 3)
    assert [chunk.chunk_id for chunk in selected] == ["first", "second", "third"]


def test_multi_goal_answer_guidance_maps_each_question_to_its_scoped_citations():
    query = "ASUS FA507NU 的 HDMI 能传什么信号？ThinkVision T27i-30 的输入源有哪些？请分别依据各自手册回答。"
    scope = resolve_scope(query, CATALOG)
    chunks = [evidence("asus", revision="laptop-v1"), evidence("lenovo", revision="monitor-v1")]
    guidance = multi_goal_answer_guidance(query, scope, CATALOG, chunks)
    assert "目标 1：ASUS FA507NU 的 HDMI 能传什么信号；可用资料编号：[1]" in guidance
    assert "目标 2：ThinkVision T27i-30 的输入源有哪些；可用资料编号：[2]" in guidance
    assert "先检查该目标关联的全部片段" in guidance


def test_multi_goal_answer_guidance_covers_three_explicit_goals():
    query = (
        "ThinkVision T27i-30 的 Input Signal 可选什么？"
        "ThinkVision T27i-30 的原生分辨率和刷新率是多少？"
        "ASUS FA507NU 的 HDMI 输出接口有什么用途？请分别依据各自手册回答。"
    )
    scope = resolve_scope(query, CATALOG)
    chunks = [
        evidence("monitor-input", revision="monitor-v1"),
        evidence("monitor-resolution", revision="monitor-v1"),
        evidence("asus-hdmi", revision="laptop-v1"),
    ]
    guidance = multi_goal_answer_guidance(query, scope, CATALOG, chunks)
    assert guidance.count("目标 ") >= 3
    assert "目标 1：ThinkVision T27i-30 的 Input Signal 可选什么；可用资料编号：[1], [2]。" in guidance
    assert "目标 2：ThinkVision T27i-30 的原生分辨率和刷新率是多少；可用资料编号：[1], [2]。" in guidance
    assert "目标 3：ASUS FA507NU 的 HDMI 输出接口有什么用途；可用资料编号：[3]。" in guidance


def test_multi_goal_answer_guidance_does_not_invent_missing_citations():
    query = "ASUS FA507NU 的 HDMI 能传什么信号？ThinkVision T27i-30 的输入源有哪些？请分别依据各自手册回答。"
    scope = resolve_scope(query, CATALOG)
    chunks = [evidence("asus", revision="laptop-v1")]
    guidance = multi_goal_answer_guidance(query, scope, CATALOG, chunks)
    assert "可用资料编号：[1]" in guidance
    assert "可用资料编号：未检索到对应资料片段" in guidance


def test_candidate_union_retains_dense_anchors_with_bounded_sparse_additions():
    dense = [evidence(str(index)) for index in range(20)]
    sparse = [evidence("sparse-" + str(index)) for index in range(15)]
    selected = fuse_candidate_union(dense, sparse, limit=28, max_sparse_additions=8)
    assert {chunk.chunk_id for chunk in dense} <= {chunk.chunk_id for chunk in selected}
    assert len(selected) == 28


@pytest.mark.asyncio
@pytest.mark.parametrize("failure", [TimeoutError(), PlatformError("RERANK_UNAVAILABLE", "不可用", 503)])
async def test_fused_rerank_failure_keeps_dense_baseline_and_one_sparse_anchor(failure):
    executor = KnowledgeExecutor(Settings())
    dense = [evidence("dense")]
    sparse = [replace(evidence("sparse"), score=.99)]
    executor._rank_chunks = AsyncMock(side_effect=failure)
    assert await executor._rerank(
        "接口",
        sparse + dense,
        fallback_chunks=dense,
        sparse_fallback_chunks=sparse,
        sparse_anchor=sparse[0],
    ) == [sparse[0], dense[0]]


@pytest.mark.asyncio
async def test_sparse_fallback_does_not_admit_candidate_outside_bounded_input():
    executor = KnowledgeExecutor(Settings(KNOWLEDGE_TOP_K=2))
    dense = [evidence("dense")]
    admitted_sparse = replace(evidence("admitted"), score=.4)
    out_of_band = replace(evidence("out-of-band"), score=.99)
    executor._rank_chunks = AsyncMock(side_effect=TimeoutError())
    selected = await executor._rerank(
        "接口",
        [admitted_sparse, *dense],
        fallback_chunks=dense,
        sparse_fallback_chunks=[admitted_sparse, out_of_band],
        sparse_anchor=out_of_band,
    )
    assert selected == [admitted_sparse, dense[0]]


@pytest.mark.asyncio
async def test_sparse_fallback_preserves_dense_result_when_top_k_is_one():
    executor = KnowledgeExecutor(Settings(KNOWLEDGE_TOP_K=1))
    dense = [evidence("dense")]
    sparse = replace(evidence("sparse"), score=.99)
    executor._rank_chunks = AsyncMock(side_effect=TimeoutError())
    selected = await executor._rerank(
        "接口",
        [sparse, *dense],
        fallback_chunks=dense,
        sparse_fallback_chunks=[sparse],
        sparse_anchor=sparse,
    )
    assert selected == dense


def test_query_expansion_adds_terminology_not_product_values():
    expanded = expand_technical_query("输入源与原生分辨率有哪些")
    assert "Input Signal" in expanded and "Native Resolution" in expanded
    assert "DisplayPort" not in expanded and "1920" not in expanded
    assert expand_technical_query("保留宽带账号，不要恢复出厂") == "保留宽带账号，不要恢复出厂"
    assert interleave_evidence([[evidence("one")]], 0) == []


@pytest.mark.asyncio
async def test_successful_rerank_reserves_one_sparse_anchor_without_duplicate_excerpts():
    executor = KnowledgeExecutor(Settings(KNOWLEDGE_TOP_K=2))
    anchor = replace(evidence("menu"), content="Input Signal menu " * 20)
    other = evidence("other")
    executor._rank_chunks = AsyncMock(return_value=[other])
    selected = await executor._rerank("Input Signal", [other, anchor], sparse_anchor=anchor)
    assert selected == [anchor, other]
    excerpted = replace(anchor, evidence_excerpt="Input Signal")
    executor._rank_chunks = AsyncMock(return_value=[excerpted, other])
    assert await executor._rerank("Input Signal", [anchor, other], sparse_anchor=anchor) == [excerpted, other]


@pytest.mark.asyncio
async def test_cancel_during_child_retrieval_is_not_converted_to_fallback(monkeypatch):
    executor = KnowledgeExecutor(Settings(KNOWLEDGE_HYBRID_RETRIEVAL_ENABLED=True))
    query = "ASUS FA507NU 能传什么信号？ThinkVision T27i-30 输入源有哪些？"
    original = executor.retrieve
    started = asyncio.Event()
    closed = asyncio.Event()
    children = 0

    async def child(question, **kwargs):
        nonlocal children
        children += 1
        started.set()
        try:
            await asyncio.Event().wait()
        finally:
            closed.set()

    monkeypatch.setattr(executor, "retrieve", child)
    running = asyncio.create_task(original(query, catalog=CATALOG))
    await started.wait()
    running.cancel()
    with pytest.raises(asyncio.CancelledError):
        await running
    assert closed.is_set()
    assert children == 2
