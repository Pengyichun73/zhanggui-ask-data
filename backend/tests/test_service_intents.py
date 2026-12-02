import pytest

from zhanggui.core.config import Settings
from zhanggui.service.capability import CustomerServiceExecutor
from zhanggui.service.intents import ServiceIntent, detect_intent, extract_order_id
from zhanggui.core.errors import PlatformError


@pytest.mark.parametrize(
    "text, expected",
    [
        ("查一下我的订单", ServiceIntent.ORDER_LIST),
        ("订单详情 ORD20250101001", ServiceIntent.ORDER_DETAIL),
        ("这个订单的物流到哪了", ServiceIntent.LOGISTICS),
        ("我想申请退货", ServiceIntent.POSTSALE_CHECK),
        ("你好", ServiceIntent.UNKNOWN),
    ],
)
def test_detect_intent(text: str, expected: ServiceIntent) -> None:
    assert detect_intent(text) is expected


def test_extract_order_id() -> None:
    assert extract_order_id("订单 ORD20250101001 的物流") == "ORD20250101001"
    assert extract_order_id("没有订单号") is None


def test_missing_customer_database_reports_configuration() -> None:
    executor = CustomerServiceExecutor(Settings(), None)
    with pytest.raises(PlatformError) as error:
        import asyncio

        asyncio.run(executor.execute({"query": "我的订单"}, object()))
    assert error.value.code == "DEPENDENCY_UNAVAILABLE"
