from unittest.mock import Mock

from pydantic import SecretStr
import pytest

from zhanggui.core.errors import PlatformError
from zhanggui.orchestration import models


@pytest.mark.parametrize("fallback,temperature", [("local-gateway", 0), (None, None)])
def test_model_factory_preserves_gateway_and_provider_configuration(logging_settings, monkeypatch, fallback, temperature):
    factory = Mock(return_value=object())
    monkeypatch.setattr(models, "init_chat_model", factory)
    model = models.build_llm(logging_settings, api_key_fallback=fallback, temperature=temperature)
    assert model is factory.return_value
    arguments = factory.call_args.kwargs
    assert arguments["model"] == "offline-model" and arguments["timeout"] == logging_settings.llm_timeout_seconds
    assert ("api_key" in arguments) is (fallback is not None)
    assert ("temperature" in arguments) is (temperature is not None)


def test_explicit_credentials_and_endpoint_are_forwarded_without_logging(recorded_logs, logging_settings, monkeypatch):
    factory = Mock(return_value=object())
    monkeypatch.setattr(models, "init_chat_model", factory)
    models.build_llm(logging_settings.model_copy(update={
        "llm_api_key": SecretStr("synthetic-private-key"), "llm_base_url": "https://offline.invalid/v1",
    }))
    assert factory.call_args.kwargs["api_key"] == "synthetic-private-key"
    assert factory.call_args.kwargs["base_url"] == "https://offline.invalid/v1"
    assert "synthetic-private-key" not in recorded_logs.text()


def test_missing_model_is_rejected_before_constructing_client(logging_settings, monkeypatch):
    factory = Mock()
    monkeypatch.setattr(models, "init_chat_model", factory)
    with pytest.raises(PlatformError) as caught:
        models.build_llm(logging_settings.model_copy(update={"llm_model": None}))
    assert caught.value.code == "CONFIGURATION_REQUIRED"
    factory.assert_not_called()


def test_prompt_version_changes_only_with_template_content():
    assert models.prompt_version(["template {question}"]) == models.prompt_version(["template {question}"])
    assert models.prompt_version(["template {question}"]) != models.prompt_version(["new template {question}"])
