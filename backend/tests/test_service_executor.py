from contextlib import asynccontextmanager
from decimal import Decimal
from types import SimpleNamespace
from unittest.mock import AsyncMock, patch

import pytest
from langgraph.checkpoint.memory import InMemorySaver

from zhanggui.core.config import Settings
from zhanggui.core.errors import PlatformError
from zhanggui.service.actions import NotImplementedAction
from zhanggui.service.flow_executor import CustomerFlowExecutor
from zhanggui.service.repository import OrderDetail, OrderSummary


@asynccontextmanager
async def session_factory():
    yield object()


@pytest.mark.asyncio
async def test_order_interrupt_resume_rebuilds_graph_without_reusing_session() -> None:
    saver = InMemorySaver()
    settings = Settings()
    executor = CustomerFlowExecutor(settings, session_factory, session_factory, checkpointer=saver)
    order = OrderSummary("order-1", None, None, "已发货", 320, Decimal("12"), "演示商品")
    detail = OrderDetail("order-1", "已发货", 320, None, None, None, None, None, [])
    repository = SimpleNamespace(list_orders=AsyncMock(return_value=[order]), get_order=AsyncMock(return_value=detail))
    context = SimpleNamespace(session_id="session", run_id="first", owner_id="owner")
    scopes = SimpleNamespace(grants=AsyncMock(return_value=[{"customer_id": "1001", "demo": True}]))
    with patch("zhanggui.service.flow_executor.CustomerRepository", return_value=repository), patch(
        "zhanggui.service.flow_executor.ScopeRepository", return_value=scopes,
    ):
        waiting = await executor.execute({"query": "查一下我的订单"}, context)
        assert waiting["status"] == "awaiting_input"
        assert waiting["interaction"]["options"][0]["value"] == "order-1"
        restored = CustomerFlowExecutor(settings, session_factory, session_factory, checkpointer=saver)
        completed = await restored.execute({"pending_action": waiting["pending_action"], "answer": "order-1"}, context)
    assert completed["service"]["slots"]["order_id"] == "order-1"
    assert "order-1" in completed["blocks"][-1]["text"]
    repository.get_order.assert_awaited_once()


@pytest.mark.asyncio
@pytest.mark.parametrize("query", ["取消订单", "flow:cancel_order", "flow:modify_order_receive_info", "flow:apply_postsale", "flow:switch_user_id"])
async def test_write_or_identity_switch_is_never_executed(query: str) -> None:
    executor = CustomerFlowExecutor(Settings(), session_factory, checkpointer=InMemorySaver())
    with pytest.raises(PlatformError) as caught:
        await executor.execute({"query": query}, SimpleNamespace(session_id="session", run_id="run"))
    assert caught.value.code == "ACTION_NOT_IMPLEMENTED"


@pytest.mark.asyncio
async def test_unimplemented_action_never_touches_repository() -> None:
    with pytest.raises(PlatformError) as caught:
        await NotImplementedAction("action_cancel_order").run(None, {}, Settings())
    assert caught.value.code == "ACTION_NOT_IMPLEMENTED"
