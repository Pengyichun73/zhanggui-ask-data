import asyncio
from types import SimpleNamespace
from dataclasses import replace
from unittest.mock import AsyncMock

import pytest

from zhanggui.core.config import Settings
from zhanggui.core.errors import PlatformError
from zhanggui.knowledge.capability import KnowledgeExecutor
from zhanggui.knowledge.repository import KnowledgeChunk


def fixture(**options):
    settings = Settings(KNOWLEDGE_FIRST_TEXT_TIMEOUT_SECONDS=0.02, KNOWLEDGE_LLM_REASONING_EFFORT=None,
                        KNOWLEDGE_MODEL_STREAMING_ENABLED=True, PROGRESSIVE_DELIVERY_ENABLED=False, **options)
    executor = KnowledgeExecutor(settings)
    chunk = KnowledgeChunk(chunk_id="chunk", content="按手册进入 WiFi 设置，再点击 Save 保存。", title="手册",
        parent_title="设置", item_name="设备", score=1, document_id="document", revision_id="revision")
    return executor, [chunk], AsyncMock()


@pytest.mark.asyncio
async def test_first_text_timeout_closes_model_without_extractive_fallback():
    executor, chunks, guard = fixture()
    closed = asyncio.Event()

    class Model:
        calls = 0

        async def astream(self, *args, **kwargs):
            self.calls += 1
            try:
                await asyncio.Event().wait()
                yield SimpleNamespace(content="unreachable")
            finally:
                closed.set()

    executor._llm = Model()
    with pytest.raises(PlatformError) as caught:
        await executor.answer_with_fallback("如何保存", chunks, guard=guard)
    assert caught.value.code == "KNOWLEDGE_FIRST_TEXT_TIMEOUT"
    assert closed.is_set() and executor._llm.calls == 1
    guard.assert_not_awaited()


@pytest.mark.asyncio
async def test_retracted_publication_cannot_use_fallback():
    executor, chunks, guard = fixture()
    executor.answer = AsyncMock(side_effect=PlatformError("KNOWLEDGE_GENERATION_FAILED", "模型故障", 502))
    guard.side_effect = PlatformError("KNOWLEDGE_SCOPE_CHANGED", "资料已撤回", 409)
    with pytest.raises(PlatformError) as caught:
        await executor.answer_with_fallback("query", chunks, guard=guard)
    assert caught.value.code == "KNOWLEDGE_SCOPE_CHANGED"


@pytest.mark.asyncio
@pytest.mark.parametrize("code", ["CUSTOMER_SCOPE_REQUIRED", "WORKER_LEASE_LOST", "AI_MODEL_CALL_LIMIT", "KNOWLEDGE_GENERATION_INTERRUPTED"])
async def test_control_or_permission_errors_do_not_become_fallback(code):
    executor, chunks, guard = fixture()
    executor.answer = AsyncMock(side_effect=PlatformError(code, "合成拒绝", 409))
    with pytest.raises(PlatformError) as caught:
        await executor.answer_with_fallback("query", chunks, guard=guard)
    assert caught.value.code == code
    guard.assert_not_awaited()


@pytest.mark.asyncio
async def test_cancellation_never_becomes_fallback():
    executor, chunks, guard = fixture()
    executor.answer = AsyncMock(side_effect=asyncio.CancelledError())
    with pytest.raises(asyncio.CancelledError):
        await executor.answer_with_fallback("query", chunks, guard=guard)
    guard.assert_not_awaited()


@pytest.mark.asyncio
async def test_unversioned_or_disabled_fallback_keeps_original_failure():
    for disabled in [True, False]:
        executor, chunks, guard = fixture(KNOWLEDGE_EXTRACTIVE_FALLBACK_ENABLED=not disabled)
        if not disabled:
            chunks[0] = replace(chunks[0], revision_id="")
        executor.answer = AsyncMock(side_effect=PlatformError("KNOWLEDGE_GENERATION_EMPTY", "空结果", 502))
        with pytest.raises(PlatformError):
            await executor.answer_with_fallback("query", chunks, guard=guard)
        guard.assert_not_awaited()


@pytest.mark.asyncio
async def test_first_text_deadline_is_removed_after_real_text():
    executor, chunks, guard = fixture()

    class Model:
        async def astream(self, *args, **kwargs):
            yield SimpleNamespace(content="首段")
            await asyncio.sleep(0.04)
            yield SimpleNamespace(content="尾段")

    executor._llm = Model()
    text, fallback = await executor.answer_with_fallback("query", chunks, guard=guard)
    assert not fallback and text == "首段尾段"


@pytest.mark.asyncio
async def test_timeout_after_partial_answer_is_not_replaced_by_extracts():
    executor, chunks, guard = fixture()

    class Model:
        async def astream(self, *args, **kwargs):
            yield SimpleNamespace(content="不完整正文")
            raise TimeoutError

    executor._llm = Model()
    with pytest.raises(PlatformError) as caught:
        await executor.answer_with_fallback("query", chunks, guard=guard)
    assert caught.value.code == "KNOWLEDGE_GENERATION_INTERRUPTED"
    guard.assert_not_awaited()
