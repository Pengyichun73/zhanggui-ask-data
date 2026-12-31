"""在调用方的平台事务中整单释放到期占用，不单独提交。"""

from collections import defaultdict
from datetime import datetime, timedelta
from uuid import uuid4

from sqlalchemy import or_, select

from zhanggui.commerce.models import (
    CommerceInventory, CommerceOperation, CommerceOrder, CommerceOrderLine, CommerceStockMovement,
)
from zhanggui.core.errors import PlatformError
from zhanggui.storage.models import utc_now_naive

Pending = dict[str, tuple[CommerceOrder, list[CommerceOrderLine]]]


def _unavailable():
    return PlatformError("COMMERCE_UNAVAILABLE", "到期订单或库存占用无法核实，请稍后重读。", 503)


async def lock_pending_orders(session, round_id: str, sku_ids: set[str]) -> Pending:
    # 锁等待期间也可能刚好到期。先取相关待支付整单，再按统一顺序锁定所有涉及的 SKU。
    matching = select(CommerceOrderLine.order_id).where(CommerceOrderLine.sku_id.in_(sku_ids))
    return await _lock_orders(session, select(CommerceOrder).where(
        CommerceOrder.round_id == round_id, CommerceOrder.order_status == "待支付",
        CommerceOrder.order_id.in_(matching),
    ))


async def lock_due_orders(session, round_id: str, now: datetime, *, owner: str | None,
                          exact: str | None = None, keyword: str | None = None,
                          limit: int | None = None) -> Pending:
    # 必须先按可读范围和编号找出到期订单，不能先按旧状态过滤或分页。
    query = select(CommerceOrder).where(
        CommerceOrder.round_id == round_id, CommerceOrder.order_status == "待支付",
        or_(CommerceOrder.expires_at <= now, CommerceOrder.expires_at.is_(None)),
    )
    if owner is not None:
        query = query.where(CommerceOrder.owner_id == owner)
    if exact:
        query = query.where(CommerceOrder.order_id == exact)
    if keyword:
        query = query.where(CommerceOrder.order_id.icontains(keyword, autoescape=True))
    return await _lock_orders(session, query, limit=limit)


async def _lock_orders(session, query, *, limit: int | None = None) -> Pending:
    query = query.order_by(CommerceOrder.order_id)
    if limit is not None:
        query = query.limit(limit)
    orders = await session.scalars(query.with_for_update()
                                   .execution_options(populate_existing=True))
    pending: Pending = {order.order_id: (order, []) for order in orders}
    if pending:
        lines = await session.scalars(select(CommerceOrderLine).where(
            CommerceOrderLine.order_id.in_(pending.keys()),
        ).order_by(CommerceOrderLine.order_id, CommerceOrderLine.sku_id).with_for_update(read=True))
        for line in lines:
            pending[line.order_id][1].append(line)
    return pending


async def release_expired(session, pending: Pending, balances: dict[str, CommerceInventory], now: datetime):
    required = defaultdict(int)
    movements = []
    for order, lines in pending.values():
        if (not lines or order.payment_time is not None or order.cancelled_at is not None
                or order.expires_at != order.created_at + timedelta(minutes=30)):
            raise _unavailable()
        for line in lines:
            required[line.sku_id] += line.quantity
            balance = balances[line.sku_id]
            if (balance.round_id != order.round_id or line.quantity <= 0
                    or required[line.sku_id] > balance.locked):
                raise _unavailable()

    for order, lines in pending.values():
        if order.order_status != "待支付" or now < order.expires_at:
            continue
        order.order_status = "已取消"
        order.cancel_reason = "expired"
        order.cancelled_at = order.updated_at = now
        order.version += 1
        operation_id = str(uuid4())
        # 系统到期与买家的原操作分开记账，轮次内同一订单只能有一条到期回执。
        session.add(CommerceOperation(
            operation_id=operation_id, actor_id="system:expiry", round_id=order.round_id,
            idempotency_key=f"expire:{order.order_id}", action="expire", order_id=order.order_id,
            outcome="succeeded", created_at=now, updated_at=now,
        ))
        for line in lines:
            balance = balances[line.sku_id]
            balance.locked -= line.quantity
            balance.updated_at = now
            movements.append(CommerceStockMovement(
                movement_id=str(uuid4()), operation_id=operation_id, round_id=order.round_id,
                order_detail_id=line.order_detail_id, sku_id=line.sku_id,
                on_hand_delta=0, locked_delta=-line.quantity, reserved_delta=0, created_at=now,
            ))
    if movements:
        await session.flush()
        session.add_all(movements)
        await session.flush()


async def scan_due_orders(sessions, batch_size: int = 100) -> int:
    """在一个平台事务内处理当前轮次的一批到期订单。"""
    from zhanggui.commerce.service import current_round, inventory_for_update

    now = utc_now_naive()
    async with sessions() as session, session.begin():
        round_id = await current_round(session)
        pending = await lock_due_orders(session, round_id, now, owner=None, limit=batch_size)
        if not pending:
            return 0
        sku_ids = {line.sku_id for _, lines in pending.values() for line in lines}
        balances = await inventory_for_update(session, round_id, sku_ids)
        await release_expired(session, pending, balances, now)
        return len(pending)
