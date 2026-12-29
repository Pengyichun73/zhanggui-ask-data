import hashlib
import logging
from collections.abc import Iterable
from typing import Any

from langchain.chat_models import init_chat_model

from zhanggui.core.config import Settings
from zhanggui.core.errors import PlatformError

logger = logging.getLogger(__name__)


def prompt_version(templates: Iterable[str]) -> str:
    return hashlib.sha256("\n".join(templates).encode("utf-8")).hexdigest()[:16]


def _init_single_llm(
    *,
    model: str,
    provider: str,
    base_url: str | None,
    api_key: str,
    timeout: float,
    temperature: float | None,
    streaming: bool,
    api_key_fallback: str | None,
) -> Any:
    kwargs: dict[str, Any] = {
        "model": model,
        "model_provider": provider,
        "timeout": timeout,
    }
    if api_key or api_key_fallback is not None:
        kwargs["api_key"] = api_key or api_key_fallback
    if temperature is not None:
        kwargs["temperature"] = temperature
    if base_url:
        kwargs["base_url"] = base_url
    if provider == "openai":
        kwargs["streaming"] = streaming
    return init_chat_model(**kwargs)


def build_llm(
    settings: Settings, *, temperature: float | None = 0, api_key_fallback: str | None = "local-gateway",
) -> Any:
    if not settings.llm_model:
        raise PlatformError("CONFIGURATION_REQUIRED", "缺少 LLM_MODEL 配置。", 503)
    api_key = settings.llm_api_key.get_secret_value().strip() if settings.llm_api_key else ""
    primary = _init_single_llm(
        model=settings.llm_model,
        provider=settings.llm_provider,
        base_url=settings.llm_base_url,
        api_key=api_key,
        timeout=settings.llm_timeout_seconds,
        temperature=temperature,
        streaming=settings.llm_request_streaming_enabled,
        api_key_fallback=api_key_fallback,
    )

    fallback_model = getattr(settings, "llm_fallback_model", None)
    if fallback_model:
        fb_raw = getattr(settings, "llm_fallback_api_key", None)
        fb_key = fb_raw.get_secret_value().strip() if hasattr(fb_raw, "get_secret_value") and fb_raw else str(fb_raw or "")
        fb_provider = getattr(settings, "llm_fallback_provider", None) or "openai"
        fb_base_url = getattr(settings, "llm_fallback_base_url", None) or None
        try:
            backup = _init_single_llm(
                model=fallback_model,
                provider=fb_provider,
                base_url=fb_base_url,
                api_key=fb_key,
                timeout=settings.llm_timeout_seconds,
                temperature=temperature,
                streaming=settings.llm_request_streaming_enabled,
                api_key_fallback=None,
            )
            return primary.with_fallbacks([backup])
        except Exception:
            logger.warning("llm.fallback.init_skipped", exc_info=True)
    return primary
