"""新沙箱创建命令。路由须等支付、取消和到期保护完整接入后开放。"""

from datetime import timedelta
from decimal import Decimal
from uuid import uuid4

from sqlalchemy import select

from zhanggui.commerce.expiry import release_expired
from zhanggui.commerce.models import CommerceOrder, CommerceOrderLine, CommerceStockMovement
from zhanggui.commerce.operations import OperationRef, OperationService
from zhanggui.commerce.schemas import CreateSandboxOrderRequest, OrderCommandRequest
from zhanggui.commerce.service import _delivery_dictionary, inventory_for_update, locked_quote, resolve_delivery
from zhanggui.core.errors import PlatformError
from zhanggui.storage.models import utc_now_naive


def _confirm(payload: CreateSandboxOrderRequest, quote: dict):
    expected = {item.sku_id: item.expected_unit_price for item in payload.items}
    changes, shortages = [], []
    for line in quote["items"]:
        sku_id = line["sku_id"]
        if expected[sku_id] != Decimal(str(line["unit_price"])):
            changes.append({"sku_id": sku_id, "expected_unit_price": float(expected[sku_id]),
                            "current_unit_price": line["unit_price"]})
        if line["shortage_quantity"]:
            shortages.append({key: line[key] for key in ("sku_id", "quantity", "stock_count", "shortage_quantity")})
    if changes or shortages:
        raise PlatformError("CHECKOUT_CONFLICT", "单价或库存已变化，请核对后重新确认。", 409, {
            "price_changes": changes, "shortages": shortages, "latest_quote": quote,
        })


async def create_order(operations: OperationService, actor: str, payload: CreateSandboxOrderRequest):
    ref = OperationRef(round_id=payload.round_id, action="create")

    async def create(session, operation):
        # 原操作先于字典和现价校验。重放不进入此分支。
        dictionary = await _delivery_dictionary(session, ref.round_id)
        carrier = resolve_delivery(payload, dictionary)
        quote, balances = await locked_quote(session, ref.round_id, payload.items)
        _confirm(payload, quote)

        now = utc_now_naive()
        paid = payload.pay_immediately
        receiver = payload.receiver
        order_id = str(uuid4())
        session.add(CommerceOrder(
            order_id=order_id, owner_id=actor, round_id=ref.round_id, version=1,
            source_type=payload.source_type, source_plan_id=payload.source_plan_id,
            order_status="待发货" if paid else "待支付", carrier_name=carrier,
            receiver_summary=f"虚拟收货人 · {receiver.province} {receiver.city} {receiver.district}",
            destination_city=receiver.city, total_amount=Decimal(str(quote["total_amount"])),
            payment_time=now if paid else None, expires_at=None if paid else now + timedelta(minutes=30),
            created_at=now, updated_at=now,
        ))
        await session.flush()
        movements = []
        for item in quote["items"]:
            sku_id, quantity = item["sku_id"], item["quantity"]
            detail_id = str(uuid4())
            session.add(CommerceOrderLine(
                order_detail_id=detail_id, order_id=order_id, sku_id=sku_id, line_version=1,
                quantity=quantity, consumed_quantity=0, unit_price=Decimal(str(item["unit_price"])),
                line_amount=Decimal(str(item["subtotal"])), snapshot_json={key: item[key] for key in (
                    "name", "brand", "model_code", "category_name", "evidence_fingerprint")},
            ))
            stock = balances[sku_id]
            on_hand_delta, locked_delta = (-quantity, 0) if paid else (0, quantity)
            stock.on_hand += on_hand_delta
            stock.locked += locked_delta
            stock.updated_at = now
            movements.append(CommerceStockMovement(
                movement_id=str(uuid4()), operation_id=operation.operation_id, round_id=ref.round_id,
                order_detail_id=detail_id, sku_id=sku_id, on_hand_delta=on_hand_delta,
                locked_delta=locked_delta, reserved_delta=0, created_at=now,
            ))
        await session.flush()
        session.add_all(movements)
        return order_id, None

    return await operations.submit(actor, ref, payload, create)


async def _change_order(operations: OperationService, actor: str, ref: OperationRef, payload: OrderCommandRequest):
    async def change(session, operation):
        order = await session.scalar(select(CommerceOrder).where(
            CommerceOrder.round_id == ref.round_id, CommerceOrder.order_id == ref.order_id,
            CommerceOrder.owner_id == actor,
        ).with_for_update().execution_options(populate_existing=True))
        if not order:
            raise PlatformError("RESOURCE_NOT_FOUND", "记录不存在或当前账号不可访问。", 404)
        lines = list(await session.scalars(select(CommerceOrderLine).where(
            CommerceOrderLine.order_id == order.order_id,
        ).order_by(CommerceOrderLine.sku_id).with_for_update(read=True)))
        if not lines:
            raise PlatformError("COMMERCE_UNAVAILABLE", "原订单明细不完整。", 503)
        balances = await inventory_for_update(session, ref.round_id, {line.sku_id for line in lines})
        now = utc_now_naive()
        if order.cancel_reason == "expired":
            raise PlatformError("ORDER_EXPIRED", "订单已到期，已释放库存。", 409)
        if order.order_status == "待支付":
            await release_expired(session, {order.order_id: (order, lines)}, balances, now)
            if order.cancel_reason == "expired":
                raise PlatformError("ORDER_EXPIRED", "订单已到期，已释放库存。", 409)
        if payload.expected_version != order.version:
            raise PlatformError("VERSION_CONFLICT", "订单已变化，请刷新后重新决定。", 409)
        paying = ref.action == "pay"
        unpaid = order.order_status == "待支付"
        if not unpaid and (paying or order.order_status != "待发货" or order.payment_time is None):
            raise PlatformError("INVALID_ORDER_STATE", "当前状态不允许执行此操作。", 409)
        for line in lines:
            balance = balances[line.sku_id]
            on_hand = -line.quantity if paying else 0 if unpaid else line.quantity
            locked = -line.quantity if unpaid else 0
            balance.on_hand += on_hand
            balance.locked += locked
            balance.updated_at = now
            session.add(CommerceStockMovement(
                movement_id=str(uuid4()), operation_id=operation.operation_id, round_id=ref.round_id,
                order_detail_id=line.order_detail_id, sku_id=line.sku_id, on_hand_delta=on_hand,
                locked_delta=locked, reserved_delta=0, created_at=now,
            ))
        if paying:
            order.order_status = "待发货"
            order.payment_time = now
        else:
            order.order_status = "已取消"
            order.cancel_reason = "user"
            order.cancelled_at = now
            if not unpaid:
                order.refund_amount = order.total_amount
        order.version += 1
        order.updated_at = now
        return order.order_id, None

    return await operations.submit(actor, ref, payload, change)


async def pay_order(operations: OperationService, actor: str, order_id: str, payload: OrderCommandRequest):
    ref = OperationRef(round_id=payload.round_id, action="pay", order_id=order_id)
    return await _change_order(operations, actor, ref, payload)


async def cancel_order(operations: OperationService, actor: str, order_id: str, payload: OrderCommandRequest):
    ref = OperationRef(round_id=payload.round_id, action="cancel", order_id=order_id)
    return await _change_order(operations, actor, ref, payload)
