import hashlib
from collections.abc import Iterable
from typing import Any

from langchain.chat_models import init_chat_model

from zhanggui.core.config import Settings
from zhanggui.core.errors import PlatformError


def prompt_version(templates: Iterable[str]) -> str:
    return hashlib.sha256("\n".join(templates).encode("utf-8")).hexdigest()[:16]


def build_llm(
    settings: Settings, *, temperature: float | None = 0, api_key_fallback: str | None = "local-gateway",
) -> Any:
    if not settings.llm_model:
        raise PlatformError("CONFIGURATION_REQUIRED", "缺少 LLM_MODEL 配置。", 503)
    api_key = settings.llm_api_key.get_secret_value().strip() if settings.llm_api_key else ""
    kwargs: dict[str, Any] = {
        "model": settings.llm_model,
        "model_provider": settings.llm_provider,
        "timeout": settings.llm_timeout_seconds,
    }
    if api_key or api_key_fallback is not None:
        kwargs["api_key"] = api_key or api_key_fallback
    if temperature is not None:
        kwargs["temperature"] = temperature
    if settings.llm_base_url:
        kwargs["base_url"] = settings.llm_base_url
    if settings.llm_provider == "openai":
        kwargs["streaming"] = settings.llm_request_streaming_enabled
    return init_chat_model(**kwargs)
