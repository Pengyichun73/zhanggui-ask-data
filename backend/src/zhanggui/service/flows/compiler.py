"""把类型化 Flow 展开为可独立 checkpoint、interrupt 和 resume 的 LangGraph 节点。"""

from __future__ import annotations

import math
from dataclasses import dataclass, field
from typing import Any, TypedDict

from langgraph.graph import END as GRAPH_END
from langgraph.graph import START, StateGraph
from langgraph.types import Checkpointer, interrupt

from zhanggui.core.config import Settings
from zhanggui.core.errors import PlatformError
from zhanggui.service.actions import ActionHandler, ActionOutcome
from zhanggui.service.flows.schema import END, Domain, Flow, InlineStep
from zhanggui.service.flows.validator import FlowTopology, build_flow_topology
from zhanggui.service.repository import CustomerRepository


class FlowState(TypedDict, total=False):
    slots: dict[str, Any]
    blocks: list[dict[str, Any]]
    warnings: list[dict[str, str]]
    step_id: str
    completed: bool
    error: str | None


@dataclass(slots=True)
class CompileContext:
    flow_id: str
    flow: Flow
    actions: dict[str, ActionHandler]
    settings: Settings
    repository: CustomerRepository
    domain: Domain | None = None
    _index: dict[str, InlineStep] = field(default_factory=dict)
    _topology: FlowTopology = field(init=False, repr=False)

    def __post_init__(self) -> None:
        self._topology = build_flow_topology(self.flow_id, self.flow)
        self._index = {step_id: node.step for step_id, node in self._topology.nodes.items()}

    def step(self, step_id: str) -> InlineStep | None:
        return self._index.get(step_id)

    def next_of(self, step: InlineStep) -> str:
        """返回无条件下一跳或条件分支的缺省出口。"""
        for node in self._topology.nodes.values():
            if node.step is step:
                return node.targets["__default__"]
        return END


def _slot_value(context: CompileContext, slot_name: str, value: Any) -> Any:
    definition = context.domain.slots.get(slot_name) if context.domain is not None else None
    if definition is None:
        return value
    if definition.type == "bool":
        if isinstance(value, bool):
            return value
        if isinstance(value, str) and value.strip().lower() in {"true", "false"}:
            return value.strip().lower() == "true"
    elif definition.type == "float":
        if not isinstance(value, bool) and isinstance(value, (int, float, str)):
            try:
                number = float(value)
            except (ValueError, OverflowError):
                pass
            else:
                if math.isfinite(number):
                    return number
    elif isinstance(value, str):
        return value
    raise PlatformError(
        "INVALID_SLOT_VALUE", f"槽位 `{slot_name}` 需要有效的 {definition.type} 值。", 400
    )


def _typed_slots(context: CompileContext, slots: dict[str, Any]) -> dict[str, Any]:
    return {name: _slot_value(context, name, value) for name, value in slots.items()}


def _apply_outcome(context: CompileContext, state: FlowState, outcome: ActionOutcome) -> FlowState:
    return {
        "slots": _typed_slots(context, {**state.get("slots", {}), **outcome.slots}),
        "blocks": [*state.get("blocks", []), *outcome.blocks],
        "warnings": [*state.get("warnings", []), *outcome.warnings],
    }


def _make_action_node(context: CompileContext, step: InlineStep, step_id: str):
    handler = context.actions.get(step.action or "")
    if handler is None:
        raise PlatformError("FLOW_INVALID", f"action `{step.action}` 未在注册表中。", 500)

    async def node(state: FlowState) -> FlowState:
        slots = _typed_slots(context, state.get("slots", {}))
        outcome = await handler.run(context.repository, slots, context.settings)
        updated = _apply_outcome(context, state, outcome)
        updated["step_id"] = step_id
        return updated

    return node


def _make_collect_node(context: CompileContext, step: InlineStep, step_id: str):
    slot_name = step.collect or ""

    async def node(state: FlowState) -> FlowState:
        raw_slots = dict(state.get("slots", {}))
        if slot_name in raw_slots:
            current = raw_slots[slot_name]
            filled = current is not None and not (isinstance(current, str) and not current.strip())
            try:
                current = _slot_value(context, slot_name, current)
            except PlatformError:
                filled = False
            if filled and not step.ask_before_filling:
                return {
                    "slots": _typed_slots(context, {**raw_slots, slot_name: current}),
                    "step_id": step_id,
                }
            if not filled:
                raw_slots.pop(slot_name)
        slots = _typed_slots(context, raw_slots)
        handler = context.actions.get(f"action_ask_{slot_name}")
        if handler is None:
            handler = context.actions.get(f"utter_ask_{slot_name}")
        outcome = ActionOutcome()
        if handler is not None:
            outcome = await handler.run(context.repository, slots, context.settings)
        updated = _apply_outcome(context, {**state, "slots": slots}, outcome)
        updated["step_id"] = step_id
        if slot_name == "order_id" and outcome.slots.get(slot_name) == "false" and not outcome.options:
            return updated
        question = outcome.question or step.description or f"请提供 {slot_name}"
        payload = {
            "flow_id": context.flow_id,
            "step_id": step_id,
            "slot": slot_name,
            "question": question,
            "options": outcome.options,
            "blocks": outcome.blocks,
        }
        while True:
            answer = interrupt(payload)
            value = answer.get("value") if isinstance(answer, dict) else answer
            try:
                value = _slot_value(context, slot_name, value)
            except PlatformError as error:
                payload = {**payload, "question": f"{question} {error.message}"}
            else:
                break
        updated["slots"] = {**updated["slots"], slot_name: value}
        return updated

    return node


def _make_set_slots_node(context: CompileContext, step: InlineStep, step_id: str):
    pairs: dict[str, Any] = {}
    if isinstance(step.set_slots, dict):
        pairs.update(step.set_slots)
    elif isinstance(step.set_slots, list):
        for item in step.set_slots:
            pairs.update(item)

    async def node(state: FlowState) -> FlowState:
        return {
            "slots": _typed_slots(context, {**state.get("slots", {}), **pairs}),
            "step_id": step_id,
        }

    return node


def _route(step: InlineStep, state: FlowState) -> str:
    if isinstance(step.next, list):
        for index, branch in enumerate(step.next):
            if branch.condition is not None and _evaluate(branch.condition, state.get("slots", {})):
                return f"branch_{index}"
    return "__default__"


def _evaluate(expression: str, slots: dict[str, Any]) -> bool:
    """安全求值 slots.X 真值或与字符串、布尔字面量的等值比较。"""
    text = expression.strip()
    if not text:
        return False
    for operator in ("!=", "=="):
        if operator in text:
            left, _, right = text.partition(operator)
            left_value = _resolve(left.strip(), slots)
            right_value = _literal(right.strip())
            return left_value != right_value if operator == "!=" else left_value == right_value
    return bool(_resolve(text, slots))


def _resolve(token: str, slots: dict[str, Any]) -> Any:
    if token.startswith("slots."):
        return slots.get(token[len("slots.") :])
    return _literal(token)


def _literal(token: str) -> Any:
    lowered = token.lower()
    if lowered == "true":
        return True
    if lowered == "false":
        return False
    if token[:1] in ("'", '"') and token[-1:] == token[:1]:
        return token[1:-1]
    return token


def compile_flow(context: CompileContext, checkpointer: Checkpointer = None) -> Any:
    topology = context._topology
    topology.validation.raise_if_invalid()
    builder = StateGraph(state_schema=FlowState)
    for step_id, node in topology.nodes.items():
        step = node.step
        if step.collect is not None:
            handler = _make_collect_node(context, step, step_id)
        elif step.action is not None:
            handler = _make_action_node(context, step, step_id)
        else:
            handler = _make_set_slots_node(context, step, step_id)
        builder.add_node(step_id, handler)

    builder.add_edge(START, topology.entry)
    for step_id, node in topology.nodes.items():
        targets = {
            key: GRAPH_END if target == END else target for key, target in node.targets.items()
        }
        if isinstance(node.step.next, list):
            builder.add_conditional_edges(
                step_id, lambda state, step=node.step: _route(step, state), targets
            )
        else:
            builder.add_edge(step_id, targets["__default__"])
    return builder.compile(checkpointer=checkpointer)
