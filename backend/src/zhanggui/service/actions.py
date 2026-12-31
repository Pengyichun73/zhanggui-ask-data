"""客服 Action 注册表。

只读 action 已实现；写入 action 注册为显式未实现，返回 ACTION_NOT_IMPLEMENTED，
不静默跳过、不写业务库。
"""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any, Protocol

from zhanggui.core.config import Settings
from zhanggui.core.errors import PlatformError
from zhanggui.service.repository import CustomerRepository, OrderSummary


@dataclass(frozen=True, slots=True)
class ActionOutcome:
    blocks: list[dict[str, Any]] = field(default_factory=list)
    slots: dict[str, Any] = field(default_factory=dict)
    options: list[dict[str, str]] = field(default_factory=list)
    question: str | None = None


class ActionHandler(Protocol):
    name: str

    async def run(
        self,
        repository: CustomerRepository,
        slots: dict[str, Any],
        settings: Settings,
    ) -> ActionOutcome: ...


def _order_option(order: OrderSummary) -> dict[str, str]:
    return {
        "action_id": f"select_order:{order.order_id}",
        "label": f"{order.order_status} · {order.order_id}",
        "description": order.item_summary or "无商品明细",
        "value": order.order_id,
    }


def _orders_block(orders: list[OrderSummary]) -> dict[str, Any]:
    return {
        "type": "table",
        "columns": [
            {"key": "order_id", "label": "订单号"},
            {"key": "order_status", "label": "状态"},
            {"key": "items", "label": "商品"},
            {"key": "amount", "label": "实付金额"},
        ],
        "rows": [
            {
                "order_id": order.order_id,
                "order_status": order.order_status,
                "items": order.item_summary,
                "amount": str(order.total_amount) if order.total_amount is not None else "-",
            }
            for order in orders
        ],
        "truncated": False,
        "rowCount": len(orders),
    }


class AskOrderIdAction:
    """按 goto 条件筛选订单，供用户选择。"""

    name = "action_ask_order_id"

    _MIN_STATUS = {
        "action_ask_order_id_shipped": 320,
        "action_ask_order_id_shipped_delivered": 320,
        "action_ask_order_id_before_completed_3_days": 0,
        "action_ask_order_id_before_delivered": 0,
        "action_ask_order_id_before_shipped": 0,
        "action_ask_order_id_after_delivered": 330,
    }

    async def run(
        self, repository: CustomerRepository, slots: dict[str, Any], settings: Settings
    ) -> ActionOutcome:
        user_id = str(slots.get("user_id") or "")
        if not user_id:
            raise PlatformError("CUSTOMER_SCOPE_REQUIRED", "请重新核对客户授权。", 403)
        goto = str(slots.get("goto") or "")
        max_status = {
            "action_ask_order_id_before_shipped": 310,
            "action_ask_order_id_before_delivered": 320,
        }.get(goto)
        statuses = {
            "action_ask_order_id_shipped": ("已发货",),
            "action_ask_order_id_shipped_delivered": ("已发货", "已签收"),
        }.get(goto)
        orders = await repository.list_orders(
            user_id, min_status_code=self._MIN_STATUS.get(goto, 0), max_status_code=max_status,
            status_names=statuses,
            completed_within_days=3 if goto == "action_ask_order_id_before_completed_3_days" else None,
            limit=10,
        )
        if not orders:
            return ActionOutcome(
                blocks=[{"type": "text", "text": "该用户名下暂无可选订单。"}],
                slots={"order_id": "false"},
            )
        return ActionOutcome(
            blocks=[
                {"type": "text", "text": f"共找到 {len(orders)} 个订单，请选择："},
                _orders_block(orders),
            ],
            options=[_order_option(order) for order in orders],
            question="请选择要查询的订单。",
        )


class GetOrderDetailAction:
    name = "action_get_order_detail"

    async def run(
        self, repository: CustomerRepository, slots: dict[str, Any], settings: Settings
    ) -> ActionOutcome:
        order_id = str(slots.get("order_id") or "")
        if not order_id or order_id == "false":
            return ActionOutcome(blocks=[{"type": "text", "text": "请先选择订单。"}])
        user_id = str(slots.get("user_id") or "")
        if not user_id:
            raise PlatformError("CUSTOMER_SCOPE_REQUIRED", "请重新核对客户授权。", 403)
        detail = await repository.get_order(user_id, order_id)
        if detail is None:
            return ActionOutcome(blocks=[{"type": "text", "text": f"未找到订单 {order_id}。"}])
        items = "；".join(
            f"{item['sku_name']}×{item['sku_count']}（{item['final_amount']}）"
            for item in detail.items
        )
        return ActionOutcome(
            blocks=[
                {
                    "type": "text",
                    "text": "\n".join(
                        [
                            f"订单号：{detail.order_id}",
                            f"订单状态：{detail.order_status}",
                            f"商品：{items or '-'}",
                            f"收货人：{detail.receiver_name or '-'} {detail.receiver_phone or ''}".rstrip(),
                            f"收货地址：{detail.address or '-'}",
                        ]
                    ),
                }
            ]
        )


class GetLogisticsInfoAction:
    name = "action_get_logistics_info"

    async def run(
        self, repository: CustomerRepository, slots: dict[str, Any], settings: Settings
    ) -> ActionOutcome:
        order_id = str(slots.get("order_id") or "")
        if not order_id or order_id == "false":
            return ActionOutcome(blocks=[{"type": "text", "text": "请先选择订单。"}])
        user_id = str(slots.get("user_id") or "")
        if not user_id:
            raise PlatformError("CUSTOMER_SCOPE_REQUIRED", "请重新核对客户授权。", 403)
        records = await repository.get_logistics(user_id, order_id)
        if not records:
            return ActionOutcome(
                blocks=[{"type": "text", "text": f"订单 {order_id} 暂无物流记录。"}]
            )
        lines = [f"订单 {order_id} 的物流记录："]
        for record in records:
            lines.append(
                f"- {record.logistics_id}：{record.tracking or '暂无轨迹'}"
                f"（{record.category or '普通'}）"
            )
        return ActionOutcome(blocks=[{"type": "text", "text": "\n".join(lines)}])


class GetLogisticsCompaniesAction:
    name = "action_get_logistics_companys"

    async def run(
        self, repository: CustomerRepository, slots: dict[str, Any], settings: Settings
    ) -> ActionOutcome:
        companies = await repository.list_logistics_companies()
        if not companies:
            return ActionOutcome(blocks=[{"type": "text", "text": "暂无可用承运商。"}])
        return ActionOutcome(
            blocks=[{"type": "text", "text": "支持承运商：" + "、".join(companies)}]
        )


class CheckPostsaleEligibleAction:
    name = "action_check_postsale_eligible"

    async def run(
        self, repository: CustomerRepository, slots: dict[str, Any], settings: Settings
    ) -> ActionOutcome:
        order_id = str(slots.get("order_id") or "")
        if not order_id or order_id == "false":
            return ActionOutcome(blocks=[{"type": "text", "text": "请先选择要申请售后的订单。"}])
        user_id = str(slots.get("user_id") or "")
        if not user_id:
            raise PlatformError("CUSTOMER_SCOPE_REQUIRED", "请重新核对客户授权。", 403)
        detail = await repository.get_order(user_id, order_id)
        if detail is None:
            return ActionOutcome(blocks=[{"type": "text", "text": f"未找到订单 {order_id}。"}])
        if detail.status_code is None or detail.status_code < 330:
            return ActionOutcome(
                blocks=[
                    {
                        "type": "text",
                        "text": f"订单 {order_id} 当前状态为“{detail.order_status}”，需签收后才能申请售后。",
                    }
                ]
            )
        from datetime import datetime

        anchor = detail.delivered_time or detail.create_time
        if anchor is not None:
            days = (datetime.now() - anchor).days
            if days > settings.customer_postsale_window_days:
                return ActionOutcome(
                    blocks=[
                        {
                            "type": "text",
                            "text": f"订单 {order_id} 已超过 {settings.customer_postsale_window_days} 天售后期限。",
                        }
                    ]
                )
        return ActionOutcome(
            blocks=[
                {
                    "type": "text",
                    "text": f"订单 {order_id} 符合售后申请条件，可选：退款 / 退货 / 换货。",
                }
            ]
        )


class NotImplementedAction:
    """写入类动作占位：明确拒绝，不写库。"""

    def __init__(self, name: str) -> None:
        self.name = name

    async def run(
        self, repository: CustomerRepository, slots: dict[str, Any], settings: Settings
    ) -> ActionOutcome:
        raise PlatformError(
            "ACTION_NOT_IMPLEMENTED",
            f"动作 {self.name} 涉及真实业务写入，当前版本未开放。",
            501,
        )


class UtterAction:
    """响应类动作：直接返回预设文案，不触达数据库。"""

    def __init__(self, name: str, text: str) -> None:
        self.name = name
        self._text = text

    async def run(
        self, repository: CustomerRepository, slots: dict[str, Any], settings: Settings
    ) -> ActionOutcome:
        return ActionOutcome(blocks=[{"type": "text", "text": self._text}])


def build_action_registry() -> dict[str, ActionHandler]:
    handlers: list[ActionHandler] = [
        AskOrderIdAction(),
        GetOrderDetailAction(),
        GetLogisticsInfoAction(),
        GetLogisticsCompaniesAction(),
        CheckPostsaleEligibleAction(),
        UtterAction("utter_ask_postsale_type", "请选择售后类型：退款 / 退货 / 换货。"),
        UtterAction("utter_ask_postsale_reason", "请说明您申请售后的原因。"),
        NotImplementedAction("action_apply_postsale"),
        NotImplementedAction("action_cancel_order"),
        NotImplementedAction("action_ask_set_receive_info"),
        NotImplementedAction("action_ask_receive_id"),
        NotImplementedAction("action_ask_receive_province"),
        NotImplementedAction("action_ask_receive_city"),
        NotImplementedAction("action_ask_receive_district"),
    ]
    return {handler.name: handler for handler in handlers}
