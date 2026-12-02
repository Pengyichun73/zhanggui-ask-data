from zhanggui.capabilities.bootstrap import register_capabilities
from zhanggui.capabilities.registry import CapabilityRegistry
from zhanggui.core.config import Settings


def test_analytics_registered_and_others_unavailable() -> None:
    registry = register_capabilities(CapabilityRegistry(), Settings(), {"meta": object(), "dw": object()})
    status = {entry["id"]: entry["available"] for entry in registry.public_status()}
    assert status["analytics.query"] is True
    assert status["knowledge.query"] is True
    assert status["customer_service.turn"] is True
    assert status["orchestration.auto"] is False


def test_registration_is_idempotent() -> None:
    registry = CapabilityRegistry()
    settings = Settings()
    register_capabilities(registry, settings, {"meta": object(), "dw": object()})
    register_capabilities(registry, settings, {"meta": object(), "dw": object()})
    assert registry.executor_for("analytics.query") is not None
