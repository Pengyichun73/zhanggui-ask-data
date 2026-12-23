from types import SimpleNamespace
from unittest.mock import AsyncMock

import pytest

from zhanggui.analytics.nodes import execute_sql, validate_sql
from zhanggui.core.errors import PlatformError
from zhanggui.mcp.policy import ensure_non_monetary_analytics_sql, ensure_non_monetary_result


@pytest.mark.parametrize("sql", [
    "SELECT order_amount FROM fact_order",
    "SELECT item_unit_price FROM catalog_item",
    "SELECT gross_revenue FROM daily_summary",
    "SELECT refund_count, refund_total FROM order_summary",
    "SELECT gmv FROM sales_summary",
])
def test_mcp_analytics_rejects_financial_sql_identifiers(sql):
    with pytest.raises(PlatformError) as caught:
        ensure_non_monetary_analytics_sql(sql)
    assert caught.value.code == "MCP_ANALYTICS_SCOPE_DENIED"


@pytest.mark.asyncio
async def test_mcp_analytics_sql_is_rejected_before_explain():
    warehouse = SimpleNamespace(explain=AsyncMock())
    runtime = SimpleNamespace(context=SimpleNamespace(warehouse=warehouse))

    with pytest.raises(PlatformError) as caught:
        await validate_sql({
            "query": "订单数",
            "sql": "SELECT order_amount FROM fact_order",
            "non_monetary_mcp": True,
        }, runtime)

    assert caught.value.code == "MCP_ANALYTICS_SCOPE_DENIED"
    warehouse.explain.assert_not_awaited()


@pytest.mark.asyncio
async def test_mcp_analytics_sql_is_rejected_before_execute():
    warehouse = SimpleNamespace(execute_readonly=AsyncMock())
    runtime = SimpleNamespace(context=SimpleNamespace(warehouse=warehouse))

    with pytest.raises(PlatformError) as caught:
        await execute_sql({
            "sql": "SELECT order_amount FROM fact_order",
            "non_monetary_mcp": True,
        }, runtime)

    assert caught.value.code == "MCP_ANALYTICS_SCOPE_DENIED"
    warehouse.execute_readonly.assert_not_awaited()


def test_result_may_explain_a_financial_data_gap_without_returning_financial_data():
    ensure_non_monetary_result({
        "blocks": [{"type": "text", "text": "价格、库存和重量：现有资料未覆盖。"}],
        "metrics": {"monetary_cost": None},
    })


@pytest.mark.parametrize("result", [
    {"blocks": [{"type": "text", "text": "价格为 199 元。"}]},
    {"amount": 199},
    {"blocks": [{"type": "text", "text": "退款金额：¥199"}]},
])
def test_result_rejects_financial_value_or_field(result):
    with pytest.raises(PlatformError) as caught:
        ensure_non_monetary_result(result)
    assert caught.value.code == "MCP_FINANCIAL_SCOPE_DENIED"
