"""客服交易域只读仓储。

表结构来自 `migrations/0003_customer_schema.sql`（原 `ecs` 库结构）。
所有查询参数化；本模块不执行任何写入。
"""

from dataclasses import dataclass
from datetime import datetime, timedelta
from decimal import Decimal
from typing import Any

from sqlalchemy import bindparam, text
from sqlalchemy.ext.asyncio import AsyncSession

from zhanggui.commerce.provenance import real_order_pairs
from zhanggui.core.errors import PlatformError


@dataclass(frozen=True, slots=True)
class OrderSummary:
    order_id: str
    create_time: datetime | None
    delivered_time: datetime | None
    order_status: str
    status_code: int | None
    total_amount: Decimal | None
    item_summary: str


@dataclass(frozen=True, slots=True)
class OrderDetail:
    order_id: str
    order_status: str
    status_code: int | None
    create_time: datetime | None
    delivered_time: datetime | None
    receiver_name: str | None
    receiver_phone: str | None
    address: str | None
    items: list[dict[str, Any]]


@dataclass(frozen=True, slots=True)
class LogisticsInfo:
    order_id: str
    logistics_id: str
    tracking: str | None
    create_time: datetime | None
    delivered_time: datetime | None
    category: str | None


class CustomerRepository:
    def __init__(self, session: AsyncSession, platform_sessions: Any) -> None:
        self._session = session
        self._platform = platform_sessions

    async def _recheck(self, user_id, pairs, order_id=None):
        if pairs != await real_order_pairs(self._platform, [user_id], order_id):
            raise PlatformError("CUSTOMER_SCOPE_CHANGED", "订单来源已变化，请重新查询。", 409)

    async def list_orders(
        self,
        user_id: str,
        *,
        min_status_code: int = 0,
        max_status_code: int | None = None,
        status_names: tuple[str, ...] | None = None,
        completed_within_days: int | None = None,
        limit: int = 10,
        sku_ids: tuple[str, ...] | None = None,
    ) -> list[OrderSummary]:
        pairs = await real_order_pairs(self._platform, [user_id])
        if not pairs:
            return []
        status_clause = "AND COALESCE(s.status_code, 0) >= :min_status_code AND BINARY o.order_id IN :verified"
        params: dict[str, Any] = {
            "user_id": user_id,
            "min_status_code": min_status_code,
            "limit": limit,
            "verified": [order for _, order in pairs],
        }
        if max_status_code is not None:
            status_clause += " AND COALESCE(s.status_code, 0) <= :max_status_code"
            params["max_status_code"] = max_status_code
        if status_names:
            placeholders = []
            for index, name in enumerate(status_names):
                key = f"status_{index}"
                placeholders.append(f":{key}")
                params[key] = name
            status_clause += f" AND o.order_status IN ({', '.join(placeholders)})"
        if completed_within_days is not None:
            status_clause += " AND (o.order_status <> '已完成' OR o.complete_time > :completed_after)"
            params["completed_after"] = datetime.now() - timedelta(days=completed_within_days)
        if sku_ids is not None:
            if not sku_ids:
                return []
            status_clause += ' AND EXISTS (SELECT 1 FROM order_detail match_line WHERE match_line.order_id = o.order_id AND match_line.sku_id IN :sku_ids)'
            params['sku_ids'] = sku_ids
        statement = text(
                f"""
                SELECT o.order_id, o.create_time, o.delivered_time, o.order_status,
                       s.status_code,
                       COALESCE(SUM(d.final_amount), 0) AS total_amount,
                       GROUP_CONCAT(CONCAT(d.sku_name, '×', d.sku_count) ORDER BY d.sku_name SEPARATOR ', ') AS item_summary
                FROM order_info o
                LEFT JOIN order_status s ON s.order_status = o.order_status
                LEFT JOIN order_detail d ON d.order_id = o.order_id
                WHERE BINARY o.user_id = :user_id
                  {status_clause}
                  AND o.order_status <> '已取消'
                GROUP BY o.order_id, o.create_time, o.delivered_time, o.order_status, s.status_code
                ORDER BY o.create_time DESC
                LIMIT :limit
                """
            )
        statement = statement.bindparams(bindparam("verified", expanding=True))
        if sku_ids is not None:
            statement = statement.bindparams(bindparam('sku_ids', expanding=True))
        rows = await self._session.execute(statement, params)
        await self._recheck(user_id, pairs)
        return [
            OrderSummary(
                order_id=row["order_id"],
                create_time=row["create_time"],
                delivered_time=row["delivered_time"],
                order_status=row["order_status"],
                status_code=row["status_code"],
                total_amount=row["total_amount"],
                item_summary=row["item_summary"] or "",
            )
            for row in rows.mappings()
        ]

    async def get_order(self, user_id: str, order_id: str) -> OrderDetail | None:
        pairs = await real_order_pairs(self._platform, [user_id], order_id) if order_id else ()
        if not pairs:
            return None
        row = (
            await self._session.execute(
                text(
                    """
                    SELECT o.order_id, o.order_status, s.status_code, o.create_time, o.delivered_time,
                           r.receiver_name, r.receiver_phone,
                           CONCAT_WS('', r.receive_province, r.receive_city, r.receive_district, r.receive_street_address) AS address
                    FROM order_info o
                    LEFT JOIN order_status s ON s.order_status = o.order_status
                    LEFT JOIN receive_info r ON r.receive_id = o.receive_id
                    WHERE BINARY o.order_id = :order_id AND BINARY o.user_id = :user_id
                    """
                ),
                {"order_id": order_id, "user_id": user_id},
            )
        ).mappings().first()
        if row is None:
            return None

        item_rows = await self._session.execute(
            text(
                """
                SELECT order_detail_id, sku_id, sku_name, sku_count, final_amount
                FROM order_detail WHERE order_id = :order_id ORDER BY sku_name
                """
            ),
            {"order_id": order_id},
        )
        await self._recheck(user_id, pairs, order_id)
        return OrderDetail(
            order_id=row["order_id"],
            order_status=row["order_status"],
            status_code=row["status_code"],
            create_time=row["create_time"],
            delivered_time=row["delivered_time"],
            receiver_name=row["receiver_name"],
            receiver_phone=row["receiver_phone"],
            address=row["address"],
            items=[
                {
                    "order_detail_id": item["order_detail_id"],
                    "sku_id": item["sku_id"],
                    "sku_name": item["sku_name"],
                    "sku_count": item["sku_count"],
                    "final_amount": str(item["final_amount"]),
                }
                for item in item_rows.mappings()
            ],
        )

    async def get_logistics(self, user_id: str, order_id: str) -> list[LogisticsInfo]:
        pairs = await real_order_pairs(self._platform, [user_id], order_id) if order_id else ()
        if not pairs:
            return []
        rows = await self._session.execute(
            text(
                """
                SELECT o.order_id, l.logistics_id, l.logistics_tracking, l.create_time,
                       l.delivered_time, l.logistics_category
                FROM order_info o
                JOIN order_logistics ol ON ol.order_id = o.order_id
                JOIN logistics l ON l.logistics_id = ol.logistics_id
                WHERE BINARY o.order_id = :order_id AND BINARY o.user_id = :user_id
                ORDER BY l.create_time
                """
            ),
            {"order_id": order_id, "user_id": user_id},
        )
        await self._recheck(user_id, pairs, order_id)
        return [
            LogisticsInfo(
                order_id=row["order_id"],
                logistics_id=row["logistics_id"],
                tracking=row["logistics_tracking"],
                create_time=row["create_time"],
                delivered_time=row["delivered_time"],
                category=row["logistics_category"],
            )
            for row in rows.mappings()
        ]

    async def list_logistics_companies(self) -> list[str]:
        rows = await self._session.execute(
            text("SELECT company_name FROM logistics_company ORDER BY company_name")
        )
        return [row[0] for row in rows.fetchall()]
