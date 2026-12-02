"""客服意图识别。

先用确定性规则覆盖明确表达，规则不命中时才调用模型。
这样高频、关键词清晰的请求不会消耗模型额度，也不会因模型漂移改变行为。
"""

import re
from enum import StrEnum


class ServiceIntent(StrEnum):
    ORDER_LIST = "order_list"
    ORDER_DETAIL = "order_detail"
    LOGISTICS = "logistics"
    POSTSALE_CHECK = "postsale_check"
    UNKNOWN = "unknown"


# 旧库订单号形如 `ord03101db1213249ed`（前缀 + 十六进制），也兼容纯数字单号。
_ORDER_ID = re.compile(
    r"\b(?:[A-Za-z]{2,6}[0-9a-fA-F]{10,}|[A-Za-z]{0,4}\d{8,})\b", re.ASCII
)

_LOGISTICS = ("物流", "快递", "运单", "到哪", "配送进度", "签收")
_POSTSALE = ("售后", "退货", "换货", "退款")
_ORDER_LIST = ("我的订单", "订单列表", "查订单", "查询订单", "有哪些订单")
_ORDER_DETAIL = ("订单详情", "订单信息", "订单状态")


def extract_order_id(text: str) -> str | None:
    match = _ORDER_ID.search(text or "")
    return match.group(0) if match else None


def detect_intent(text: str) -> ServiceIntent:
    content = (text or "").strip()
    if not content:
        return ServiceIntent.UNKNOWN
    if any(keyword in content for keyword in _POSTSALE):
        return ServiceIntent.POSTSALE_CHECK
    if any(keyword in content for keyword in _LOGISTICS):
        return ServiceIntent.LOGISTICS
    if any(keyword in content for keyword in _ORDER_LIST):
        return ServiceIntent.ORDER_LIST
    if any(keyword in content for keyword in _ORDER_DETAIL) or extract_order_id(content):
        return ServiceIntent.ORDER_DETAIL
    return ServiceIntent.UNKNOWN
