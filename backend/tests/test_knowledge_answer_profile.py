from types import SimpleNamespace
from unittest.mock import AsyncMock, Mock

import pytest

from zhanggui.core.config import Settings
from zhanggui.knowledge.capability import KnowledgeExecutor
from zhanggui.unified.capability import UnifiedServiceExecutor


@pytest.mark.asyncio
@pytest.mark.parametrize("override,effort", [(None, None), ("fixture-fast", "low")])
async def test_answer_profile_is_explicit_and_does_not_mutate_global_settings(monkeypatch, override, effort):
    class Model:
        async def astream(self, *args, **kwargs):
            yield SimpleNamespace(content="合成回答")

        def bind(self, **kwargs):
            assert kwargs == {"reasoning_effort": effort}
            return self

    build = Mock(return_value=Model())
    monkeypatch.setattr("zhanggui.knowledge.capability._build_llm", build)
    settings = Settings(LLM_MODEL="fixture-base", KNOWLEDGE_LLM_MODEL=override,
                        KNOWLEDGE_LLM_REASONING_EFFORT=effort, KNOWLEDGE_MODEL_STREAMING_ENABLED=True)
    assert await KnowledgeExecutor(settings).answer("合成问题", []) == "合成回答"
    assert build.call_args.args[0].llm_model == (override or "fixture-base")
    assert settings.llm_model == "fixture-base"


def test_unified_knowledge_keeps_original_model_and_reasoning_profile():
    settings = Settings(KNOWLEDGE_LLM_MODEL="fixture-fast", KNOWLEDGE_LLM_REASONING_EFFORT="low")
    service = UnifiedServiceExecutor(settings, None, None)
    assert service.knowledge._settings.knowledge_llm_model is None
    assert service.knowledge._settings.knowledge_llm_reasoning_effort is None
    assert settings.knowledge_llm_model == "fixture-fast"


@pytest.mark.asyncio
async def test_progress_reports_real_retrieval_without_invented_generation(monkeypatch):
    progress = AsyncMock()
    monkeypatch.setattr("zhanggui.knowledge.capability.publish_progress", progress)
    executor = KnowledgeExecutor(Settings())
    executor.catalog = AsyncMock(return_value=[])
    executor.retrieve = AsyncMock(return_value=[])
    executor.answer = AsyncMock()
    await executor.execute({"query": "合成问题"}, None)
    assert [(call.args[0]["step_id"], call.args[0]["status"]) for call in progress.await_args_list] == [
        ("knowledge_catalog", "running"), ("knowledge_catalog", "success"),
        ("knowledge_retrieval", "running"), ("knowledge_retrieval", "success"),
    ]
    executor.answer.assert_not_awaited()
