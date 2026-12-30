"""客服办理 capability。

本期只接只读能力：订单列表、订单详情、物流查询、售后资格检查。
售后提交属于真实业务写入，需要明确的字段映射与授权，未在此处实现。
"""

import logging
from datetime import datetime
from typing import Any

from zhanggui.core.config import Settings
from zhanggui.core.errors import PlatformError
from zhanggui.service.intents import ServiceIntent, detect_intent, extract_order_id
from zhanggui.service.repository import CustomerRepository, OrderDetail, OrderSummary

logger = logging.getLogger(__name__)


def _money(value: Any) -> str:
    return f"{value}" if value is not None else "-"


def orders_block(orders: list[OrderSummary]) -> dict[str, Any]:
    return {
        "type": "table",
        "columns": [
            {"key": "order_id", "label": "订单号"},
            {"key": "order_status", "label": "状态"},
            {"key": "items", "label": "商品"},
            {"key": "amount", "label": "实付金额"},
            {"key": "created", "label": "下单时间"},
        ],
        "rows": [
            {
                "order_id": order.order_id,
                "order_status": order.order_status,
                "items": order.item_summary,
                "amount": _money(order.total_amount),
                "created": order.create_time.strftime("%Y-%m-%d %H:%M") if order.create_time else "-",
            }
            for order in orders
        ],
        "truncated": False,
        "rowCount": len(orders),
    }


def order_block(order: OrderDetail) -> dict[str, Any]:
    items = "；".join(
        f"{item['sku_name']}×{item['sku_count']}（{item['final_amount']}）" for item in order.items
    )
    lines = [
        f"订单号：{order.order_id}",
        f"订单状态：{order.order_status}",
        f"商品：{items or '-'}",
        f"收货人：{order.receiver_name or '-'} {order.receiver_phone or ''}".rstrip(),
        f"收货地址：{order.address or '-'}",
    ]
    return {"type": "text", "text": "\n".join(lines)}


class CustomerServiceExecutor:
    def __init__(self, settings: Settings, session_factory: Any, platform_sessions: Any = None) -> None:
        self._settings = settings
        self._sessions = session_factory
        self._platform_sessions = platform_sessions

    async def _resolve_customer_user_id(self, owner_id: str | None) -> str:
        if owner_id and self._platform_sessions is not None:
            try:
                from sqlalchemy import text

                async with self._platform_sessions() as pdb:
                    row = (
                        await pdb.execute(
                            text(
                                "SELECT customer_user_id FROM service_customer_grants "
                                "WHERE owner_id = :owner AND active = 1 "
                                "ORDER BY is_default DESC LIMIT 1"
                            ),
                            {"owner": owner_id},
                        )
                    ).first()
                    if row and row[0]:
                        return str(row[0])
            except Exception:
                logger.debug("service.customer_grant_lookup.skipped", exc_info=True)
        return self._settings.customer_default_user_id

    async def execute(self, payload: dict[str, Any], context: Any) -> dict[str, Any]:
        query = str(payload.get("query") or "").strip()
        if not query:
            raise PlatformError("QUERY_EMPTY", "查询内容不能为空。", 400)
        if self._sessions is None:
            raise PlatformError(
                "DEPENDENCY_UNAVAILABLE", "请配置 CUSTOMER_DATABASE_URL 后再使用客服办理。", 503
            )

        user_id = str(payload.get("user_id") or "")
        if not user_id:
            user_id = await self._resolve_customer_user_id(getattr(context, "owner_id", None))
        intent = detect_intent(query)
        order_id = str(payload.get("order_id") or extract_order_id(query) or "")

        async with self._sessions() as session:
            repository = CustomerRepository(session)
            if intent is ServiceIntent.ORDER_LIST:
                orders = await repository.list_orders(user_id)
                if not orders:
                    return {"blocks": [{"type": "text", "text": "该用户名下暂无可查询订单。"}]}
                return {
                    "blocks": [
                        {"type": "text", "text": f"共找到 {len(orders)} 个订单："},
                        orders_block(orders),
                    ]
                }

            if intent is ServiceIntent.ORDER_DETAIL:
                if not order_id:
                    orders = await repository.list_orders(user_id)
                    return {
                        "blocks": [
                            {"type": "text", "text": "请提供要查询的订单号；以下是该用户最近订单："},
                            orders_block(orders),
                        ]
                    }
                detail = await repository.get_order(user_id, order_id)
                if detail is None:
                    return {"blocks": [{"type": "text", "text": f"未找到订单 {order_id}。"}]}
                return {"blocks": [order_block(detail)]}

            if intent is ServiceIntent.LOGISTICS:
                if not order_id:
                    return {"blocks": [{"type": "text", "text": "请提供要查询物流的订单号。"}]}
                records = await repository.get_logistics(user_id, order_id)
                if not records:
                    return {"blocks": [{"type": "text", "text": f"订单 {order_id} 暂无物流记录。"}]}
                lines = [f"订单 {order_id} 的物流记录："]
                for record in records:
                    lines.append(
                        f"- {record.logistics_id}：{record.tracking or '暂无轨迹'}"
                        f"（{record.category or '普通'}）"
                    )
                return {"blocks": [{"type": "text", "text": "\n".join(lines)}]}

            if intent is ServiceIntent.POSTSALE_CHECK:
                return await self._check_postsale(repository, user_id, order_id)

        return {
            "blocks": [
                {
                    "type": "text",
                    "text": "我可以查询订单列表、订单详情、物流进度和售后资格。请说明要办理的事项。",
                }
            ]
        }

    async def _check_postsale(
        self, repository: CustomerRepository, user_id: str, order_id: str
    ) -> dict[str, Any]:
        if not order_id:
            return {"blocks": [{"type": "text", "text": "请提供要申请售后的订单号。"}]}
        detail = await repository.get_order(user_id, order_id)
        if detail is None:
            return {"blocks": [{"type": "text", "text": f"未找到订单 {order_id}。"}]}

        if detail.status_code is None or detail.status_code < 330:
            return {
                "blocks": [
                    {
                        "type": "text",
                        "text": f"订单 {order_id} 当前状态为“{detail.order_status}”，需签收后才能申请售后。",
                    }
                ]
            }

        anchor = detail.delivered_time or detail.create_time
        if anchor is not None:
            days = (datetime.now() - anchor).days
            if days > self._settings.customer_postsale_window_days:
                return {
                    "blocks": [
                        {
                            "type": "text",
                            "text": f"订单 {order_id} 已超过 {self._settings.customer_postsale_window_days} 天售后期限。",
                        }
                    ]
                }
        return {
            "blocks": [
                {
                    "type": "text",
                    "text": f"订单 {order_id} 符合售后申请条件。\n"
                    "可选类型：退款 / 退货 / 换货。\n"
                    "提交售后会写入业务库，当前版本仅完成资格校验，未执行写入。",
                }
            ]
        }
