"""递归校验 Flow 业务引用与展开后的控制流拓扑。"""

from __future__ import annotations

import re
from dataclasses import dataclass, field
from typing import Any, Iterable

from zhanggui.core.errors import PlatformError
from zhanggui.service.flows.schema import END, Domain, Flow, InlineStep

_SLOT_REF = re.compile(r"slots\.([A-Za-z_][A-Za-z0-9_]*)")
_RESERVED_IDS = {END, "__start__", "__end__"}


@dataclass(frozen=True, slots=True)
class ValidationIssue:
    flow_id: str
    step_id: str
    code: str
    message: str


@dataclass(slots=True)
class ValidationResult:
    issues: list[ValidationIssue] = field(default_factory=list)

    @property
    def ok(self) -> bool:
        return not self.issues

    def raise_if_invalid(self) -> None:
        if not self.issues:
            return
        detail = "；".join(
            f"[{issue.flow_id}.{issue.step_id}] {issue.message}" for issue in self.issues[:10]
        )
        raise PlatformError("FLOW_INVALID", f"客服 Flow 校验失败：{detail}", 500)


def merge_domains(domains: Iterable[Domain]) -> Domain:
    slots: dict[str, Any] = {}
    responses: dict[str, Any] = {}
    actions: list[str] = []
    for domain in domains:
        slots.update(domain.slots)
        responses.update(domain.responses)
        for action in domain.actions:
            if action not in actions:
                actions.append(action)
    return Domain(slots=slots, responses=responses, actions=actions)


@dataclass(slots=True)
class FlowNode:
    step: InlineStep
    targets: dict[str, str] = field(default_factory=dict)


@dataclass(slots=True)
class FlowTopology:
    entry: str
    nodes: dict[str, FlowNode] = field(default_factory=dict)
    validation: ValidationResult = field(default_factory=ValidationResult)


def build_flow_topology(flow_id: str, flow: Flow) -> FlowTopology:
    """为校验与编译提供同一拓扑；inline ID 由父步骤、分支位置和臂名确定。

    无 next 的步骤顺序执行同层下一步；同层末尾、无匹配分支且无 else 时结束。
    inline 的显式 next 优先于同层顺序，内联末尾默认为 END。
    """
    topology = FlowTopology(entry=flow.steps[0].id or "step_0")

    def issue(step_id: str, code: str, message: str) -> None:
        topology.validation.issues.append(ValidationIssue(flow_id, step_id, code, message))

    def target_id(target: str | InlineStep | list[InlineStep], prefix: str) -> str:
        if isinstance(target, str):
            return target
        sequence = target if isinstance(target, list) else [target]
        return add_sequence(sequence, prefix)

    def add_sequence(sequence: list[InlineStep], prefix: str) -> str:
        identifiers = [step.id or f"{prefix}_{index}" for index, step in enumerate(sequence)]
        for index, step in enumerate(sequence):
            step_id = identifiers[index]
            if step_id in _RESERVED_IDS:
                issue(step_id, "RESERVED_STEP_ID", f"步骤 ID `{step_id}` 为保留名称。")
            if step_id in topology.nodes:
                issue(step_id, "DUPLICATE_STEP_ID", f"步骤 ID `{step_id}` 重复。")
            node = FlowNode(step)
            topology.nodes.setdefault(step_id, node)
            if isinstance(step.next, str):
                node.targets["__default__"] = step.next
            elif isinstance(step.next, list):
                node.targets["__default__"] = END
                for branch_index, branch in enumerate(step.next):
                    if branch.condition is not None and branch.then is not None:
                        node.targets[f"branch_{branch_index}"] = target_id(
                            branch.then, f"{step_id}__branch_{branch_index}_then"
                        )
                    if branch.else_ is not None:
                        node.targets["__default__"] = target_id(
                            branch.else_, f"{step_id}__branch_{branch_index}_else"
                        )
            else:
                node.targets["__default__"] = (
                    identifiers[index + 1] if index + 1 < len(sequence) else END
                )
        return identifiers[0]

    add_sequence(flow.steps, "step")
    for step_id, node in topology.nodes.items():
        for target in sorted(set(node.targets.values())):
            if target != END and target not in topology.nodes:
                issue(step_id, "DANGLING_TARGET", f"跳转目标 `{target}` 不存在。")

    reachable: set[str] = set()
    pending = [topology.entry]
    while pending:
        current = pending.pop()
        if current == END or current in reachable or current not in topology.nodes:
            continue
        reachable.add(current)
        pending.extend(topology.nodes[current].targets.values())

    predecessors: dict[str, set[str]] = {}
    for step_id, node in topology.nodes.items():
        for target in node.targets.values():
            predecessors.setdefault(target, set()).add(step_id)
    can_terminate = {END}
    pending = [END]
    while pending:
        for previous in predecessors.get(pending.pop(), ()):
            if previous not in can_terminate:
                can_terminate.add(previous)
                pending.append(previous)

    for step_id in topology.nodes:
        if step_id not in reachable:
            issue(step_id, "UNREACHABLE_STEP", "步骤无法从 Flow 入口到达。")
        elif step_id not in can_terminate:
            issue(step_id, "NO_TERMINAL", "该步骤不存在到达 END 的路径。")
    return topology


def validate_flow(
    flow_id: str,
    flow: Flow,
    domain: Domain,
    registered_actions: set[str],
) -> ValidationResult:
    topology = build_flow_topology(flow_id, flow)
    result = topology.validation
    declared_actions = set(domain.actions)

    def issue(step_id: str, code: str, message: str) -> None:
        result.issues.append(ValidationIssue(flow_id, step_id, code, message))

    def check_slot(step_id: str, slot: str, source: str) -> None:
        if slot not in domain.slots:
            issue(step_id, "UNDECLARED_SLOT", f"{source} 引用的槽位 `{slot}` 未在 domain.slots 中声明。")

    for step_id, node in topology.nodes.items():
        step = node.step
        if step.collect is not None:
            check_slot(step_id, step.collect, "collect")
        if step.action is not None:
            if step.action not in declared_actions:
                issue(step_id, "UNDECLARED_ACTION", f"action `{step.action}` 未在 domain.actions 中声明。")
            elif step.action not in registered_actions:
                issue(step_id, "UNREGISTERED_ACTION", f"action `{step.action}` 已在 domain 声明，但后端未注册实现。")
        pairs = step.set_slots if isinstance(step.set_slots, list) else [step.set_slots or {}]
        for pair in pairs:
            for slot in pair:
                check_slot(step_id, slot, "set_slots")
        if isinstance(step.next, list):
            for branch in step.next:
                for slot in _SLOT_REF.findall(branch.condition or ""):
                    check_slot(step_id, slot, "if 条件")

    for slot in flow.persisted_slots:
        check_slot("flow", slot, "persisted_slots")
    for slot in flow.slot_initial_values:
        check_slot("flow", slot, "slot_initial_values")
    return result
