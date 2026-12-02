"""能力注册入口。API 与 Worker 共用，保证两边可用能力一致。"""

from typing import Any

from zhanggui.capabilities.registry import CapabilityRegistry
from zhanggui.core.config import Settings


def register_capabilities(
    registry: CapabilityRegistry,
    settings: Settings,
    analytics_sessions: dict[str, Any],
    customer_sessions: Any = None,
    platform_sessions: Any = None,
) -> CapabilityRegistry:
    if registry.executor_for("analytics.query") is None:
        from zhanggui.analytics.capability import AnalyticsExecutor

        registry.register("analytics.query", AnalyticsExecutor(settings, analytics_sessions))

    if registry.executor_for("knowledge.query") is None:
        from zhanggui.knowledge.capability import KnowledgeExecutor

        registry.register("knowledge.query", KnowledgeExecutor(settings, platform_sessions))

    if registry.executor_for("customer_service.turn") is None:
        from zhanggui.service.flow_executor import CustomerFlowExecutor

        registry.register(
            "customer_service.turn", CustomerFlowExecutor(settings, customer_sessions, platform_sessions)
        )
    return registry
