from types import SimpleNamespace
from unittest.mock import AsyncMock

import pytest

from zhanggui.analytics.deterministic import compile_query, parse_query
from zhanggui.analytics.nodes import prepare_sql_prompt
from zhanggui.analytics.prompt_context import render_compact_schema
from zhanggui.core.errors import PlatformError


@pytest.mark.asyncio
async def test_missing_approved_metric_stops_before_warehouse_execution():
    repository = SimpleNamespace(list_metrics=AsyncMock(return_value=[]), list_tables=AsyncMock(return_value=[]),
                                 list_columns=AsyncMock(return_value=[]))
    warehouse = SimpleNamespace(context_info=AsyncMock(), execute=AsyncMock())

    with pytest.raises(PlatformError) as caught:
        await compile_query(parse_query("订单金额合计"), repository, warehouse)

    assert caught.value.code == "METRIC_DEFINITION_CONFLICT"
    warehouse.execute.assert_not_awaited()
    warehouse.context_info.assert_not_awaited()


def test_compact_prompt_rejects_budget_without_dropping_query_conditions():
    state = {"query": "统计华东地区2025年订单金额合计，保留原始条件", "table_infos": [], "metric_infos": []}
    context = SimpleNamespace(sql_context_max_chars=1)

    with pytest.raises(PlatformError) as caught:
        prepare_sql_prompt(state, context)

    assert caught.value.code == "ANALYTICS_CONTEXT_TOO_LARGE"
    assert state["query"] == "统计华东地区2025年订单金额合计，保留原始条件"


def test_compact_context_rejects_metric_with_missing_required_columns():
    metric = {"id": "GMV", "name": "GMV", "relevant_columns": ["fact_order.order_amount"]}

    with pytest.raises(PlatformError) as caught:
        render_compact_schema([], [metric], [], query="订单金额合计", enriched=True)

    assert caught.value.code == "ANALYTICS_CONTEXT_INCOMPLETE"
