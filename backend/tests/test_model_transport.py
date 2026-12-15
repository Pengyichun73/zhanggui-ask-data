import pytest

from zhanggui.core.config import Settings
from zhanggui.orchestration.models import build_llm


@pytest.mark.parametrize("enabled", [True, False])
def test_openai_wire_streaming_is_independent_of_frontend_delivery(monkeypatch, enabled):
    captured = {}

    def initialize(**options):
        captured.update(options)
        return object()

    monkeypatch.setattr("zhanggui.orchestration.models.init_chat_model", initialize)
    settings = Settings(LLM_MODEL="group/auto", LLM_PROVIDER="openai", LLM_REQUEST_STREAMING_ENABLED=enabled,
                        KNOWLEDGE_TOKEN_DELIVERY_ENABLED=False)
    build_llm(settings)
    assert captured["streaming"] is enabled
    assert settings.knowledge_token_delivery_enabled is False


def test_other_providers_do_not_receive_openai_specific_switch(monkeypatch):
    captured = {}
    monkeypatch.setattr("zhanggui.orchestration.models.init_chat_model", lambda **options: captured.update(options))
    build_llm(Settings(LLM_MODEL="example", LLM_PROVIDER="anthropic"))
    assert "streaming" not in captured
