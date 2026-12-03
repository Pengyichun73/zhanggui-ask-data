from collections.abc import Sequence
from typing import Any

from zhanggui.core.config import Settings
from zhanggui.core.errors import PlatformError
from zhanggui.orchestration.models import build_llm


def create_orchestrator(
    settings: Settings,
    *,
    tools: Sequence[Any],
    subagents: Sequence[Any],
    checkpointer: Any,
) -> Any:
    if not settings.llm_model:
        raise PlatformError("CONFIGURATION_REQUIRED", "缺少 LLM_MODEL 配置。", 503)
    if checkpointer is None:
        raise PlatformError("DURABLE_CHECKPOINTER_REQUIRED", "协同 Agent 必须使用持久化检查点。", 503)
    if not tools and not subagents:
        raise PlatformError("CAPABILITY_UNAVAILABLE", "尚未注册可调度的业务能力。", 503)

    from deepagents import create_deep_agent
    model = build_llm(settings, temperature=None, api_key_fallback=None)
    return create_deep_agent(
        model=model,
        tools=list(tools),
        subagents=list(subagents),
        system_prompt="你是掌柜智元的企业级任务协调 Agent，只能调用已注册的业务能力并准确说明结果。",
        checkpointer=checkpointer,
    )
