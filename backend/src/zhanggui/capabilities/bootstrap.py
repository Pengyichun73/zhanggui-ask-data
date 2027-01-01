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
    *,
    relay_only: bool = False,
) -> CapabilityRegistry:
    if registry.executor_for("analytics.query") is None:
        from zhanggui.analytics.capability import AnalyticsExecutor

        registry.register(
            "analytics.query", AnalyticsExecutor(settings, analytics_sessions),
            configured=relay_only or all(analytics_sessions.get(name) is not None for name in ("meta", "dw")),
        )

    if registry.executor_for("knowledge.query") is None:
        from zhanggui.knowledge.capability import KnowledgeExecutor

        registry.register("knowledge.query", KnowledgeExecutor(settings, platform_sessions))

    if registry.executor_for("customer_service.turn") is None:
        from zhanggui.service.flow_executor import CustomerFlowExecutor

        registry.register(
            "customer_service.turn", CustomerFlowExecutor(settings, customer_sessions, platform_sessions),
            configured=relay_only or (customer_sessions is not None and platform_sessions is not None),
        )
    if platform_sessions is not None and registry.executor_for("orchestration.auto") is None:
        from zhanggui.unified.capability import UnifiedServiceExecutor
        from zhanggui.catalog.capability import AutoExecutor, CatalogExecutor
        from zhanggui.orchestration.auto_router import AutoRouter

        external = None
        if settings.mcp_external_enabled:
            from zhanggui.mcp_client.executor import ExternalMcpExecutor
            external = ExternalMcpExecutor(platform_sessions, settings)
        router = AutoRouter(settings, {
            "knowledge.query": registry.executor_for("knowledge.query"),
            "analytics.query": registry.executor_for("analytics.query"),
            "customer_service.turn": registry.executor_for("customer_service.turn"),
        }, external)
        registry.register("orchestration.auto", AutoExecutor(CatalogExecutor(settings, platform_sessions),
                          UnifiedServiceExecutor(settings, platform_sessions, customer_sessions) if customer_sessions is not None else None,
                          router))
    return registry
