from dataclasses import dataclass
from enum import StrEnum
from typing import Any, Protocol


class RunMode(StrEnum):
    AUTO = "auto"
    KNOWLEDGE = "knowledge"
    ANALYTICS = "analytics"
    SERVICE = "service"


@dataclass(frozen=True, slots=True)
class CapabilityInfo:
    id: str
    mode: RunMode
    label: str


class CapabilityExecutor(Protocol):
    async def execute(self, payload: dict[str, Any], context: Any) -> dict[str, Any]: ...


CAPABILITIES = (
    CapabilityInfo("orchestration.auto", RunMode.AUTO, "多能力协同"),
    CapabilityInfo("knowledge.query", RunMode.KNOWLEDGE, "知识问答"),
    CapabilityInfo("analytics.query", RunMode.ANALYTICS, "智能问数"),
    CapabilityInfo("customer_service.turn", RunMode.SERVICE, "客服办理"),
)


class CapabilityRegistry:
    def __init__(self) -> None:
        self._executors: dict[str, CapabilityExecutor] = {}
        self._unconfigured: set[str] = set()
        self._by_mode = {capability.mode: capability for capability in CAPABILITIES}

    def register(self, capability_id: str, executor: CapabilityExecutor, *, configured: bool = True) -> None:
        if capability_id not in {capability.id for capability in CAPABILITIES}:
            raise ValueError(f"Unknown capability: {capability_id}")
        if capability_id in self._executors:
            raise ValueError(f"Capability already registered: {capability_id}")
        self._executors[capability_id] = executor
        if not configured:
            self._unconfigured.add(capability_id)

    def can_continue(self, capability_id: str) -> bool:
        """消费待办前排除已知缺少必需依赖的执行器，不改变既有任务的执行和错误回执。"""
        return self.executor_for(capability_id) is not None and capability_id not in self._unconfigured

    def capability_for_mode(self, mode: RunMode) -> CapabilityInfo:
        return self._by_mode[mode]

    def executor_for(self, capability_id: str) -> CapabilityExecutor | None:
        return self._executors.get(capability_id)

    def public_status(self) -> list[dict[str, str | bool]]:
        return [
            {
                "id": capability.id,
                "mode": capability.mode.value,
                "label": capability.label,
                "available": capability.id in self._executors,
            }
            for capability in CAPABILITIES
        ]
