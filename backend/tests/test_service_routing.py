import json
from pathlib import Path
from types import SimpleNamespace

import pytest

from zhanggui.core.errors import PlatformError
from zhanggui.service.flow_executor import _select_flow
from zhanggui.service.intents import ServiceIntent, detect_intent
from zhanggui.unified.contracts import query_goals, technical_question


ROUTING_CASES = json.loads((Path(__file__).resolve().parents[2] / "evaluation/service/readonly-routing-v3.json").read_text(encoding="utf-8"))["cases"]


@pytest.mark.parametrize("case", ROUTING_CASES, ids=lambda case: case["id"])
def test_versioned_readonly_routing_dataset(case):
    if "expected_error" in case:
        calls = [lambda: query_goals(case["query"])]
        if case.get("also_check_standalone"):
            calls.append(lambda: _select_flow(SimpleNamespace(flows={}), "query", case["query"]))
        for call in calls:
            with pytest.raises(PlatformError) as caught:
                call()
            assert caught.value.code == case["expected_error"]
        return
    assert query_goals(case["query"]) == case["expected_goals"]


def test_standalone_negation_and_mixed_technical_clause():
    assert detect_intent("不需要物流，只查订单") == ServiceIntent.ORDER_LIST
    assert technical_question("订单中的设备没有画面") == "订单中的设备没有画面"
