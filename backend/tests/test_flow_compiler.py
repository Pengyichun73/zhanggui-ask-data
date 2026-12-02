from dataclasses import dataclass, field
from types import SimpleNamespace
from typing import Any, cast
from unittest.mock import AsyncMock

import pytest
from langgraph.checkpoint.memory import InMemorySaver
from langgraph.types import Command

from zhanggui.core.config import Settings
from zhanggui.core.errors import PlatformError
from zhanggui.service.actions import ActionOutcome, GetOrderDetailAction
from zhanggui.service.flows.compiler import CompileContext, compile_flow
from zhanggui.service.flows.loader import load_flows
from zhanggui.service.flows.schema import Domain, Flow
from zhanggui.service.repository import CustomerRepository

from test_flow_validator import RESOURCES


@dataclass
class RecordingRepository:
    name: str = "first"
    calls: list[str] = field(default_factory=list)


@dataclass
class RecordingAction:
    name: str
    outcome: ActionOutcome | None = None

    async def run(self, repository, slots, settings) -> ActionOutcome:
        repository.calls.append(self.name)
        return self.outcome or ActionOutcome(
            blocks=[{"type": "text", "text": f"{repository.name}:{self.name}"}]
        )


def _context(steps: list[dict[str, Any]], repository=None) -> CompileContext:
    return CompileContext(
        flow_id="example",
        flow=Flow.model_validate({"steps": steps}),
        actions={name: RecordingAction(name) for name in ("before", "after", "wrong")},
        settings=Settings(_env_file=None),
        repository=cast(CustomerRepository, repository or RecordingRepository()),
    )


async def _pending(graph, config) -> dict[str, Any]:
    snapshot = await graph.aget_state(config)
    interrupts = [item for task in snapshot.tasks for item in task.interrupts]
    assert len(interrupts) == 1
    return interrupts[0].value


@pytest.mark.asyncio
async def test_collect_resumes_after_recompile_with_the_current_repository() -> None:
    saver = InMemorySaver()
    config = {"configurable": {"thread_id": "recompile"}}
    steps = [{"action": "before"}, {"id": "ask", "collect": "answer"}, {"action": "after"}]
    first_repository = RecordingRepository()
    graph = compile_flow(_context(steps, first_repository), checkpointer=saver)
    await graph.ainvoke({"slots": {}, "blocks": []}, config)
    assert (await _pending(graph, config))["step_id"] == "ask"
    assert first_repository.calls == ["before"]

    second_repository = RecordingRepository(name="second")
    graph = compile_flow(_context(steps, second_repository), checkpointer=saver)
    result = await graph.ainvoke(Command(resume={"value": "hello"}), config)
    assert result["slots"] == {"answer": "hello"}
    assert [block["text"] for block in result["blocks"]] == ["first:before", "second:after"]
    assert first_repository.calls == ["before"]
    assert second_repository.calls == ["after"]
    assert (await graph.aget_state(config)).next == ()


@pytest.mark.asyncio
@pytest.mark.parametrize("selected, expected_action", [(True, "before"), (False, "after")])
async def test_then_and_else_inline_targets_execute_with_their_own_exits(
    selected: bool, expected_action: str
) -> None:
    context = _context([
        {"id": "choose", "set_slots": {"selected": selected}, "next": [
            {"if": "slots.selected", "then": {"action": "before", "next": "tail"}},
            {"else": [{"action": "after", "next": "tail"}]},
        ]},
        {"id": "tail", "set_slots": {"done": True}},
    ])
    graph = compile_flow(context)
    result = await graph.ainvoke({"slots": {}, "blocks": []})
    assert result["slots"] == {"selected": selected, "done": True}
    assert [block["text"] for block in result["blocks"]] == [f"first:{expected_action}"]


@pytest.mark.asyncio
async def test_inline_checkpoints_do_not_replay_actions_before_each_collect() -> None:
    steps = [{"id": "choose", "set_slots": {"selected": True}, "next": [
        {"if": "slots.selected", "then": [
            {"action": "before"},
            {"collect": "first_answer", "description": "第一个问题"},
            {"set_slots": [{"written": 42}]},
            {"collect": "second_answer"},
            {"action": "after", "next": "END"},
        ]},
        {"else": "END"},
    ]}]
    saver = InMemorySaver()
    config = {"configurable": {"thread_id": "inline"}}
    repository = RecordingRepository()
    graph = compile_flow(_context(steps, repository), checkpointer=saver)
    await graph.ainvoke({"slots": {}, "blocks": []}, config)
    first_pending = await _pending(graph, config)
    assert first_pending["slot"] == "first_answer"
    assert first_pending["question"] == "第一个问题"

    graph = compile_flow(_context(steps, repository), checkpointer=saver)
    await graph.ainvoke(Command(resume="one"), config)
    second_pending = await _pending(graph, config)
    assert second_pending["slot"] == "second_answer"
    assert second_pending["step_id"] != first_pending["step_id"]
    assert (await graph.aget_state(config)).values["slots"]["written"] == 42

    graph = compile_flow(_context(steps, repository), checkpointer=saver)
    result = await graph.ainvoke(Command(resume={"value": "two"}), config)
    assert result["slots"] == {
        "selected": True, "first_answer": "one", "written": 42, "second_answer": "two"
    }
    assert repository.calls == ["before", "after"]
    assert (await graph.aget_state(config)).next == ()


@pytest.mark.asyncio
async def test_nested_inline_branches_and_explicit_ids_are_executable() -> None:
    context = _context([
        {"set_slots": {"choice": "outer"}, "next": [{"else": [
            {"id": "nested", "set_slots": {"choice": "inner"}, "next": [
                {"if": 'slots.choice == "inner"', "then": [
                    {"id": "write", "set_slots": {"done": True}, "next": "tail"}
                ]},
                {"else": "tail"},
            ]}
        ]}]},
        {"id": "tail", "action": "after"},
    ])
    result = await compile_flow(context).ainvoke({"slots": {}, "blocks": []})
    assert result["slots"] == {"choice": "inner", "done": True}
    assert result["step_id"] == "tail"


@pytest.mark.asyncio
async def test_branch_order_and_implicit_default_end_are_preserved() -> None:
    context = _context([{"set_slots": {"selected": False}, "next": [
        {"if": "slots.selected", "then": [{"action": "wrong"}]}
    ]}])
    result = await compile_flow(context).ainvoke({"slots": {}, "blocks": []})
    assert result["blocks"] == []
    assert context.repository.calls == []


@pytest.mark.parametrize("steps", [
    [{"id": "same", "action": "before"}, {"id": "same", "action": "after"}],
    [{"action": "before", "next": "missing"}],
])
def test_compile_rejects_invalid_topology(steps: list[dict[str, Any]]) -> None:
    with pytest.raises(PlatformError) as error:
        compile_flow(_context(steps))
    assert error.value.code == "FLOW_INVALID"


def test_every_repository_flow_compiles_with_stable_nodes() -> None:
    for flow_id, flow in load_flows(RESOURCES / "flows").items():
        actions = {
            name: RecordingAction(name)
            for name in (
                "action_get_logistics_companys", "action_get_logistics_info",
                "action_get_order_detail", "action_ask_set_receive_info", "action_cancel_order",
                "action_ask_order_id", "action_check_postsale_eligible", "action_apply_postsale",
            )
        }
        context = CompileContext(
            flow_id=flow_id, flow=flow, actions=actions, settings=Settings(_env_file=None),
            repository=cast(CustomerRepository, RecordingRepository()),
        )
        first = compile_flow(context)
        rebuilt = CompileContext(
            flow_id=flow_id, flow=Flow.model_validate(flow.model_dump(by_alias=True)),
            actions=actions, settings=context.settings, repository=context.repository,
        )
        second = compile_flow(rebuilt)
        assert set(first.get_graph().nodes) == set(second.get_graph().nodes)
        assert first.get_graph().edges == second.get_graph().edges


@pytest.mark.asyncio
async def test_order_collect_uses_action_prompt_and_preserves_options() -> None:
    context = _context([{"collect": "order_id", "next": "END"}])
    options = [{"action_id": "select_order:123", "label": "订单 123"}]
    context.actions["action_ask_order_id"] = RecordingAction(
        "action_ask_order_id", ActionOutcome(
            slots={"source": "orders"}, options=options, question="请选择订单",
            blocks=[{"type": "text", "text": "订单列表"}],
        )
    )
    context.actions["utter_ask_order_id"] = RecordingAction("wrong")
    graph = compile_flow(context, checkpointer=InMemorySaver())
    config = {"configurable": {"thread_id": "orders"}}
    await graph.ainvoke({"slots": {}, "blocks": []}, config)
    pending = await _pending(graph, config)
    assert pending["options"] == options
    assert pending["question"] == "请选择订单"
    assert pending["blocks"] == [{"type": "text", "text": "订单列表"}]
    result = await graph.ainvoke(Command(resume={"value": "123"}), config)
    assert result["slots"] == {"source": "orders", "order_id": "123"}


@pytest.mark.asyncio
async def test_empty_order_choices_write_false_and_finish_without_interrupt() -> None:
    context = _context([{"collect": "order_id", "next": [
        {"if": 'slots.order_id != "false"', "then": [{"action": "wrong"}]},
        {"else": "END"},
    ]}])
    context.actions["action_ask_order_id"] = RecordingAction(
        "action_ask_order_id", ActionOutcome(
            slots={"order_id": "false"}, blocks=[{"type": "text", "text": "暂无订单"}]
        )
    )
    graph = compile_flow(context, checkpointer=InMemorySaver())
    config = {"configurable": {"thread_id": "empty-orders"}}
    result = await graph.ainvoke({"slots": {}, "blocks": []}, config)
    assert result["slots"]["order_id"] == "false"
    assert result["blocks"] == [{"type": "text", "text": "暂无订单"}]
    assert not (await graph.aget_state(config)).next


@pytest.mark.asyncio
@pytest.mark.parametrize("prefix", ["action_ask_", "utter_ask_"])
async def test_other_collect_resolves_registered_prompts(prefix: str) -> None:
    context = _context([{"collect": "answer"}])
    context.actions[prefix + "answer"] = RecordingAction(
        prefix + "answer", ActionOutcome(question="请回答")
    )
    graph = compile_flow(context, checkpointer=InMemorySaver())
    config = {"configurable": {"thread_id": prefix}}
    await graph.ainvoke({"slots": {}, "blocks": []}, config)
    assert (await _pending(graph, config))["question"] == "请回答"


@pytest.mark.asyncio
@pytest.mark.parametrize("answer, expected", [("false", False), (False, False), ("true", True), (True, True)])
async def test_bool_collect_is_typed_before_branch_selection(answer: Any, expected: bool) -> None:
    context = _context([{"collect": "flag", "next": [
        {"if": "slots.flag", "then": [{"action": "before"}]},
        {"else": [{"action": "after"}]},
    ]}])
    context.domain = Domain.model_validate({"slots": {"flag": {"type": "bool"}}})
    graph = compile_flow(context, checkpointer=InMemorySaver())
    config = {"configurable": {"thread_id": "bool"}}
    await graph.ainvoke({"slots": {}, "blocks": []}, config)
    result = await graph.ainvoke(Command(resume={"value": answer}), config)
    assert result["slots"]["flag"] is expected
    action = "before" if expected else "after"
    assert result["blocks"][0]["text"] == f"first:{action}"


@pytest.mark.asyncio
@pytest.mark.parametrize("slot_type, invalid, valid, expected", [
    ("bool", "not a bool", "false", False),
    ("bool", 1, True, True),
    ("float", "nan", "12.5", 12.5),
    ("float", True, 3, 3.0),
    ("text", {"unexpected": True}, "text", "text"),
    ("categorical", None, "option", "option"),
])
async def test_invalid_slot_value_reinterrupts_and_can_be_corrected(
    slot_type: str, invalid: Any, valid: Any, expected: Any
) -> None:
    context = _context([{"collect": "answer"}])
    context.domain = Domain.model_validate({"slots": {"answer": {"type": slot_type}}})
    graph = compile_flow(context, checkpointer=InMemorySaver())
    config = {"configurable": {"thread_id": "invalid"}}
    await graph.ainvoke({"slots": {}, "blocks": []}, config)
    await graph.ainvoke(Command(resume={"value": invalid}), config)
    pending = await _pending(graph, config)
    assert pending["slot"] == "answer"
    assert pending["question"] != "请提供 answer"
    result = await graph.ainvoke(Command(resume={"value": valid}), config)
    assert result["slots"]["answer"] == expected


@pytest.mark.asyncio
async def test_domain_is_an_optional_compile_context_argument() -> None:
    context = CompileContext(
        flow_id="typed", flow=Flow.model_validate({"steps": [{"set_slots": {"flag": "false"}}]}),
        actions={}, settings=Settings(_env_file=None),
        repository=cast(CustomerRepository, RecordingRepository()),
        domain=Domain.model_validate({"slots": {"flag": {"type": "bool"}}}),
    )
    result = await compile_flow(context).ainvoke({"slots": {}, "blocks": []})
    assert result["slots"]["flag"] is False


@pytest.mark.asyncio
async def test_prefilled_order_skips_prompt_and_action_queries_with_the_current_user() -> None:
    repository = SimpleNamespace(get_order=AsyncMock(return_value=None))
    context = _context([
        {"collect": "order_id"}, {"action": "action_get_order_detail"}
    ], repository)
    context.actions["action_get_order_detail"] = GetOrderDetailAction()
    context.actions["action_ask_order_id"] = RecordingAction("wrong")
    context.domain = Domain.model_validate({"slots": {
        "order_id": {"type": "text"}, "user_id": {"type": "text"}
    }})
    graph = compile_flow(context, checkpointer=InMemorySaver())
    config = {"configurable": {"thread_id": "prefilled-order"}}
    result = await graph.ainvoke({"slots": {"user_id": "owner", "order_id": "123"}}, config)
    assert "__interrupt__" not in result
    assert result["slots"]["order_id"] == "123"
    assert result["blocks"][-1]["text"] == "未找到订单 123。"
    repository.get_order.assert_awaited_once_with("owner", "123")
    assert (await graph.aget_state(config)).next == ()


@pytest.mark.asyncio
@pytest.mark.parametrize("prefilled", [False, "false"])
async def test_prefilled_false_bool_is_valid_and_skips_interrupt(prefilled: Any) -> None:
    context = _context([{"collect": "flag"}])
    context.domain = Domain.model_validate({"slots": {"flag": {"type": "bool"}}})
    result = await compile_flow(context).ainvoke({"slots": {"flag": prefilled}})
    assert "__interrupt__" not in result
    assert result["slots"]["flag"] is False


@pytest.mark.asyncio
@pytest.mark.parametrize("prefilled, ask_before_filling", [
    ("old", True), ("", False), ("   ", False), (None, False), (12, False),
])
async def test_collect_reprompts_when_forced_or_prefilled_value_is_invalid(
    prefilled: Any, ask_before_filling: bool
) -> None:
    context = _context([{"collect": "answer", "ask_before_filling": ask_before_filling}])
    context.domain = Domain.model_validate({"slots": {"answer": {"type": "text"}}})
    graph = compile_flow(context, checkpointer=InMemorySaver())
    config = {"configurable": {"thread_id": "reprompt"}}
    await graph.ainvoke({"slots": {"answer": prefilled}}, config)
    assert (await _pending(graph, config))["slot"] == "answer"
    result = await graph.ainvoke(Command(resume="new"), config)
    assert result["slots"]["answer"] == "new"
