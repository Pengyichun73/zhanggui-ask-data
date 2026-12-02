from pathlib import Path

import pytest
from pydantic import ValidationError

from zhanggui.core.errors import PlatformError
from zhanggui.service.flows.loader import load_domains, load_flows
from zhanggui.service.flows.schema import Domain, Flow
from zhanggui.service.flows.validator import validate_flow

RESOURCES = Path(__file__).resolve().parents[1] / "resources" / "service"

REGISTERED = {
    "action_ask_order_id",
    "action_get_order_detail",
    "action_get_logistics_info",
    "action_check_postsale_eligible",
    "action_get_logistics_companys",
    "action_apply_postsale",
    "action_cancel_order",
    "action_ask_set_receive_info",
    "action_ask_receive_id",
    "action_ask_receive_province",
    "action_ask_receive_city",
    "action_ask_receive_district",
    "utter_ask_postsale_type",
    "utter_ask_postsale_reason",
}


def _domain() -> Domain:
    return Domain.model_validate(
        {
            "slots": {"order_id": {"type": "text"}},
            "actions": ["action_check_postsale_eligible"],
        }
    )


def test_unknown_step_field_is_rejected() -> None:
    with pytest.raises(ValidationError):
        Flow.model_validate({"steps": [{"id": "a", "collect": "order_id", "bogus": 1}]})


def test_undeclared_slot_is_rejected() -> None:
    flow = Flow.model_validate({"steps": [{"id": "c", "collect": "postsale_order_id"}]})
    result = validate_flow("apply_postsale", flow, _domain(), set())
    assert [issue.code for issue in result.issues] == ["UNDECLARED_SLOT"]
    with pytest.raises(PlatformError) as error:
        result.raise_if_invalid()
    assert error.value.code == "FLOW_INVALID"


def test_unregistered_action_is_rejected() -> None:
    flow = Flow.model_validate({"steps": [{"id": "a", "action": "action_check_postsale_eligible"}]})
    result = validate_flow("x", flow, _domain(), set())
    assert [issue.code for issue in result.issues] == ["UNREGISTERED_ACTION"]


def test_dangling_target_is_rejected() -> None:
    flow = Flow.model_validate(
        {
            "steps": [
                {
                    "id": "a",
                    "action": "action_check_postsale_eligible",
                    "next": "missing",
                }
            ]
        }
    )
    result = validate_flow("y", flow, _domain(), {"action_check_postsale_eligible"})
    codes = {issue.code for issue in result.issues}
    assert "DANGLING_TARGET" in codes


def test_flow_without_terminal_is_rejected() -> None:
    flow = Flow.model_validate(
        {
            "steps": [
                {
                    "id": "a",
                    "action": "action_check_postsale_eligible",
                    "next": [{"if": "slots.order_id", "then": "a"}, {"else": "a"}],
                }
            ]
        }
    )
    result = validate_flow("loop", flow, _domain(), {"action_check_postsale_eligible"})
    assert "NO_TERMINAL" in {issue.code for issue in result.issues}


def test_condition_slot_must_be_declared() -> None:
    flow = Flow.model_validate(
        {
            "steps": [
                {
                    "id": "a",
                    "action": "action_check_postsale_eligible",
                    "next": [{"if": "slots.ghost", "then": "END"}],
                }
            ]
        }
    )
    result = validate_flow("z", flow, _domain(), {"action_check_postsale_eligible"})
    assert "UNDECLARED_SLOT" in {issue.code for issue in result.issues}


def test_repository_flows_all_validate() -> None:
    domain = load_domains(RESOURCES / "domains")
    flows = load_flows(RESOURCES / "flows")
    assert "apply_postsale" in flows
    for flow_id, flow in flows.items():
        result = validate_flow(flow_id, flow, domain, REGISTERED)
        assert result.ok, [issue.message for issue in result.issues]


def test_postsale_flow_uses_shared_order_id() -> None:
    flows = load_flows(RESOURCES / "flows")
    flow = flows["apply_postsale"]
    collected = [step.collect for step in flow.steps if step.collect]
    assert collected == ["order_id", "postsale_type", "postsale_reason"]


@pytest.mark.parametrize(
    "branches",
    [
        [{"if": "slots.order_id", "then": "END", "typo": True}],
        [{"if": "slots.order_id", "then": [{"collect": "order_id", "typo": True}]}],
        [{"else": {"collect": "order_id", "typo": True}}],
        [{"if": "slots.order_id"}],
        [{"then": "END"}],
        [{"else": None}],
        [{"if": "slots.order_id", "then": 12}],
        [{"if": "slots.order_id", "then": []}],
        [{"else": "END"}, {"if": "slots.order_id", "then": "END"}],
        [{"else": "END"}, {"else": "END"}],
        [{"if": "slots.order_id", "then": [{"collect": "order_id", "next": [
            {"if": "slots.order_id", "then": "END", "typo": True}
        ]}]}],
    ],
)
def test_invalid_branch_and_inline_structure_is_rejected(branches: list) -> None:
    with pytest.raises(ValidationError):
        Flow.model_validate({"steps": [{"collect": "order_id", "next": branches}]})


@pytest.mark.parametrize(
    "steps",
    [
        [{"id": "same", "collect": "order_id"}, {"id": "same", "collect": "order_id"}],
        [{"collect": "order_id"}, {"id": "step_0", "collect": "order_id"}],
        [{"id": "same", "collect": "order_id", "next": [
            {"else": [{"id": "same", "collect": "order_id"}]}
        ]}],
        [{"collect": "order_id", "next": [
            {"if": "slots.order_id", "then": [{"id": "same", "collect": "order_id"}]},
            {"else": [{"id": "same", "collect": "order_id"}]},
        ]}],
    ],
)
def test_duplicate_step_ids_are_rejected(steps: list) -> None:
    result = validate_flow("duplicates", Flow.model_validate({"steps": steps}), _domain(), set())
    assert "DUPLICATE_STEP_ID" in {issue.code for issue in result.issues}


@pytest.mark.parametrize("step_id", ["END", "__start__", "__end__"])
def test_reserved_step_ids_are_rejected(step_id: str) -> None:
    flow = Flow.model_validate({"steps": [{"id": step_id, "collect": "order_id"}]})
    result = validate_flow("reserved", flow, _domain(), set())
    assert "RESERVED_STEP_ID" in {issue.code for issue in result.issues}


def test_unreachable_step_after_explicit_end_is_rejected() -> None:
    flow = Flow.model_validate({"steps": [
        {"id": "start", "collect": "order_id", "next": "END"},
        {"id": "unreachable", "collect": "order_id"},
    ]})
    result = validate_flow("unreachable", flow, _domain(), set())
    assert any(issue.code == "UNREACHABLE_STEP" and issue.step_id == "unreachable"
               for issue in result.issues)


def test_implicit_sequence_does_not_hide_a_nonterminating_tail() -> None:
    flow = Flow.model_validate({"steps": [
        {"id": "start", "collect": "order_id"},
        {"id": "loop", "collect": "order_id", "next": "loop"},
    ]})
    result = validate_flow("no_end", flow, _domain(), set())
    assert "NO_TERMINAL" in {issue.code for issue in result.issues}


def test_terminal_on_one_branch_does_not_hide_a_closed_loop_on_another() -> None:
    flow = Flow.model_validate({"steps": [
        {"id": "start", "collect": "order_id", "next": [
            {"if": "slots.order_id", "then": "END"}, {"else": "loop"}
        ]},
        {"id": "loop", "collect": "order_id", "next": "loop"},
    ]})
    result = validate_flow("partial_end", flow, _domain(), set())
    assert any(issue.code == "NO_TERMINAL" and issue.step_id == "loop"
               for issue in result.issues)


def test_loop_with_an_exit_is_allowed() -> None:
    flow = Flow.model_validate({"steps": [{"collect": "order_id", "next": [
        {"if": "slots.order_id", "then": "step_0"}, {"else": "END"}
    ]}]})
    assert validate_flow("retry", flow, _domain(), set()).ok


def test_nested_inline_semantics_are_validated() -> None:
    flow = Flow.model_validate({"steps": [{"collect": "order_id", "next": [
        {"else": [{"id": "nested", "set_slots": {"ghost": True}, "next": [
            {"if": "slots.missing", "then": "unknown"},
            {"else": [{"action": "action_missing"}]},
        ]}]}
    ]}]})
    result = validate_flow("nested", flow, _domain(), set())
    codes = {issue.code for issue in result.issues}
    assert {"UNDECLARED_SLOT", "UNDECLARED_ACTION", "DANGLING_TARGET"} <= codes
    assert any("ghost" in issue.message for issue in result.issues)
    assert any("missing" in issue.message for issue in result.issues)


def test_inline_explicit_jump_controls_reachability() -> None:
    flow = Flow.model_validate({"steps": [
        {"id": "start", "collect": "order_id", "next": [
            {"else": [{"id": "inline", "set_slots": {"order_id": "123"}, "next": "tail"}]}
        ]},
        {"id": "tail", "collect": "order_id"},
    ]})
    assert validate_flow("inline_exit", flow, _domain(), set()).ok


def test_unreachable_inline_sibling_is_rejected() -> None:
    flow = Flow.model_validate({"steps": [{"collect": "order_id", "next": [
        {"else": [
            {"collect": "order_id", "next": "END"},
            {"id": "skipped", "collect": "order_id"},
        ]}
    ]}]})
    result = validate_flow("inline_dead", flow, _domain(), set())
    assert any(issue.code == "UNREACHABLE_STEP" and issue.step_id == "skipped"
               for issue in result.issues)
