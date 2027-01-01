"""客服意图识别。

使用共享确定性规则；不明确的请求交由现有澄清流程处理。
"""

import re
from enum import StrEnum

from zhanggui.service.routing import active_position, selected_goals, selected_service_clauses


class ServiceIntent(StrEnum):
    ORDER_LIST = "order_list"
    ORDER_DETAIL = "order_detail"
    LOGISTICS = "logistics"
    POSTSALE_CHECK = "postsale_check"
    UNKNOWN = "unknown"


# 旧库订单号形如 `ord03101db1213249ed`（前缀 + 十六进制），也兼容带连字符单号 `ORD-ACC-20261222-0002` 与纯数字单号。
_ORDER_ID = re.compile(
    r"\b(?:[A-Za-z]{2,8}(?:-[A-Za-z0-9]{2,12}){2,}|[A-Za-z]{2,6}[0-9a-fA-F]{10,}|[A-Za-z]{0,4}\d{8,})\b", re.ASCII
)

_ORDER_LIST = ("我的订单", "订单列表", "查订单", "查询订单", "有哪些订单")
_LABELED_ID = re.compile(r"订单号\s*(?:为|是|[:：])?\s*([A-Za-z0-9_-]{1,50})(?![A-Za-z0-9_-])")


def order_candidates(text: str, *, explicit: bool = False) -> list[str]:
    """只读有效子句。多目标咨询中不把裸设备型号或日期当作订单号。"""
    found: dict[str, None] = {}
    for clause in selected_service_clauses(text or ""):
        labeled = set()
        for match in _LABELED_ID.finditer(clause):
            labeled.add(match.start(1))
            if active_position(clause, match.start()):
                found[match[1]] = None
        for match in _ORDER_ID.finditer(clause):
            if match.start() in labeled or not active_position(clause, match.start()):
                continue
            value = match[0]
            prefix = clause[:match.start()]
            if (not explicit or value.lower().startswith("ord")
                    or re.search(r"订单\s*[:：]?\s*$", prefix)
                    or value.isdigit() and re.search(r"订单|售后|物流", clause)):
                found[value] = None
    return list(found)


def extract_order_id(text: str) -> str | None:
    candidates = order_candidates(text)
    return candidates[0] if len(candidates) == 1 else None


def detect_intent(text: str) -> ServiceIntent:
    content = (text or "").strip()
    if not content:
        return ServiceIntent.UNKNOWN
    goals = selected_goals(content)
    selected_content = "；".join(selected_service_clauses(content))
    if "eligibility" in goals:
        return ServiceIntent.POSTSALE_CHECK
    if "logistics" in goals:
        return ServiceIntent.LOGISTICS
    if extract_order_id(selected_content):
        return ServiceIntent.ORDER_DETAIL
    if "order" in goals and any(keyword in selected_content for keyword in _ORDER_LIST):
        return ServiceIntent.ORDER_LIST
    if "order" in goals:
        return ServiceIntent.ORDER_DETAIL
    return ServiceIntent.UNKNOWN
