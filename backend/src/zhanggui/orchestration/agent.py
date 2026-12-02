from collections.abc import Sequence
from typing import Any

from zhanggui.core.config import Settings
from zhanggui.core.errors import PlatformError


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
    from langchain.chat_models import init_chat_model

    model_kwargs: dict[str, Any] = {
        "model": settings.llm_model,
        "model_provider": settings.llm_provider,
        "timeout": settings.llm_timeout_seconds,
    }
    if settings.llm_api_key is not None:
        model_kwargs["api_key"] = settings.llm_api_key.get_secret_value()
    if settings.llm_base_url:
        model_kwargs["base_url"] = settings.llm_base_url

    model = init_chat_model(**model_kwargs)
    return create_deep_agent(
        model=model,
        tools=list(tools),
        subagents=list(subagents),
        system_prompt="你是掌柜智元的企业级任务协调 Agent，只能调用已注册的业务能力并准确说明结果。",
        checkpointer=checkpointer,
    )
