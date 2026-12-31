"""平台沙箱的明细额度、验收、库存流水和退款分摊。"""

from decimal import Decimal
from uuid import uuid4

from sqlalchemy import select

from zhanggui.commerce.fulfillment import (
    check_version, eligibility, forward, line_availability, move, parcel_for_update, ship,
)
from zhanggui.commerce.models import CommerceOrder, CommerceOrderLine, CommercePostsale, CommerceStockMovement
from zhanggui.commerce.operations import OperationRef
from zhanggui.commerce.service import inventory_for_update
from zhanggui.core.errors import PlatformError
from zhanggui.storage.models import utc_now_naive


def _invalid(message="当前售后状态不允许此操作，请查看最新进度。"):
    return PlatformError("INVALID_POSTSALE_STATE", message, 409)


def _missing():
    return PlatformError("RESOURCE_NOT_FOUND", "记录不存在或当前账号不可访问。", 404)


async def _apply(session, order, payload, days):
    line = await session.scalar(select(CommerceOrderLine).where(
        CommerceOrderLine.order_id == order.order_id,
        CommerceOrderLine.order_detail_id == payload.order_detail_id,
    ).with_for_update())
    if not line:
        raise _missing()
    check_version(payload.expected_version, line.line_version)
    active = await session.scalar(select(CommercePostsale).where(
        CommercePostsale.order_detail_id == line.order_detail_id, CommercePostsale.active_slot == 1,
    ).with_for_update())
    now = utc_now_naive()
    remaining, blocked = line_availability(line, active, eligibility(order, days, now))
    if blocked:
        raise PlatformError(*blocked, 409)
    if payload.quantity > remaining:
        raise PlatformError("POSTSALE_QUANTITY_EXCEEDED", f"本行最多可申请 {remaining} 件，请修改数量。", 409)
    claim = CommercePostsale(postsale_id=str(uuid4()), order_detail_id=line.order_detail_id, active_slot=1,
                             postsale_type=payload.postsale_type, reason=payload.reason, quantity=payload.quantity,
                             status="审核中", version=1, created_at=now, updated_at=now)
    session.add(claim)
    line.line_version += 1
    return claim.postsale_id


def _refund_amount(line, quantity):
    # 余分只分给最前面的若干件，已办结的换货同样消耗份额。
    unit, extra = divmod(int(line.line_amount * 100), line.quantity)
    bonus = min(quantity, max(0, extra - line.consumed_quantity))
    return Decimal(unit * quantity + bonus) / 100


async def _stock(session, op, line, now, *, on_hand=0, reserved=0):
    if not on_hand and not reserved:
        return
    balance = (await inventory_for_update(session, op.round_id, {line.sku_id}))[line.sku_id]
    if reserved > 0 and balance.on_hand - balance.locked - balance.reserved < reserved:
        raise PlatformError("REPLACEMENT_STOCK_SHORTAGE", "同款可用库存不足，本笔仍在审核中。", 409)
    if balance.reserved + reserved < 0 or balance.on_hand + on_hand < balance.locked + balance.reserved + reserved:
        raise PlatformError("COMMERCE_UNAVAILABLE", "库存或预留无法核实。", 503)
    balance.on_hand += on_hand
    balance.reserved += reserved
    balance.updated_at = now
    session.add(CommerceStockMovement(
        movement_id=str(uuid4()), operation_id=op.operation_id, round_id=op.round_id,
        order_detail_id=line.order_detail_id, postsale_id=op.postsale_id, sku_id=line.sku_id,
        on_hand_delta=on_hand, locked_delta=0, reserved_delta=reserved, created_at=now,
    ))


def _finish(claim, line, status, consumed=0):
    if consumed < 0 or line.consumed_quantity + consumed > line.quantity:
        raise _invalid()
    claim.active_slot = None
    claim.status = status
    line.consumed_quantity += consumed
    line.line_version += 1


async def _process(session, order, op, payload, action, now):
    pair = (await session.execute(select(CommerceOrderLine, CommercePostsale).join(CommercePostsale).where(
        CommerceOrderLine.order_id == order.order_id, CommercePostsale.postsale_id == op.postsale_id,
    ).with_for_update())).one_or_none()
    if not pair:
        raise _missing()
    line, claim = pair
    check_version(payload.expected_version, claim.version)
    if not claim.active_slot or order.order_status not in {"已签收", "已完成"}:
        raise _invalid()
    exchange = claim.postsale_type == "换货"
    note = (getattr(payload, "note", None) or "").strip()
    if action == "review" and payload.action == "complete":
        raise _invalid(f"本笔处于{claim.status}，请按详情中的允许动作继续，不能直接办结。")
    if action == "review" and claim.status == "审核中":
        if payload.action == "reject" and not note:
            raise PlatformError("INVALID_INPUT", "驳回时请说明原因。", 422)
        claim.review_note = note or None
        if payload.action == "reject":
            _finish(claim, line, "已驳回")
        else:
            if exchange:
                await _stock(session, op, line, now, reserved=claim.quantity)
            claim.status = "退款中" if claim.postsale_type == "退款" else "待退件"
    elif action == "return" and claim.status == "待退件":
        await ship(session, order, payload.carrier_name, now, "return", claim.postsale_id)
        claim.status = "退件运输"
    elif action in {"postsale_advance", "postsale_anomaly"}:
        if claim.status != {"return": "退件运输", "replacement": "补发运输"}[payload.leg]:
            raise _invalid()
        parcel = await parcel_for_update(session, order, payload.leg, claim.postsale_id)
        if not move(parcel, action.removeprefix("postsale_"), payload, now):
            return
    elif action == "inspect" and claim.status == "退件运输":
        accepted = payload.accepted_quantity
        if accepted > claim.quantity or (accepted != claim.quantity and not note):
            raise PlatformError("INVALID_INPUT", "验收量不能超过申请量，数量有差异时需填写说明。", 422)
        parcel = await parcel_for_update(session, order, "return", claim.postsale_id)
        move(parcel, "inspect", payload, now)
        if note:
            parcel.nodes_json = [*parcel.nodes_json[:-1], {**parcel.nodes_json[-1], "detail": note}]
        await _stock(session, op, line, now, on_hand=accepted,
                     reserved=accepted - claim.quantity if exchange else 0)
        claim.accepted_quantity = accepted
        if not accepted:
            _finish(claim, line, "零验收办结")
        else:
            claim.status = "待补发" if exchange else "退款中"
            if accepted != claim.quantity:
                line.line_version += 1
    elif action == "refund" and claim.status == "退款中" and not exchange:
        quantity = claim.quantity if claim.postsale_type == "退款" else claim.accepted_quantity
        if not quantity or claim.refund_amount is not None:
            raise _invalid()
        claim.refund_amount = _refund_amount(line, quantity)
        order.refund_amount = (order.refund_amount or Decimal(0)) + claim.refund_amount
        _finish(claim, line, "已退款" if claim.postsale_type == "退款" else "已退货退款", quantity)
    elif action == "reship" and exchange and claim.status == "待补发" and claim.accepted_quantity:
        await ship(session, order, payload.carrier_name, now, "replacement", claim.postsale_id)
        await _stock(session, op, line, now, on_hand=-claim.accepted_quantity, reserved=-claim.accepted_quantity)
        claim.status = "补发运输"
    elif action == "replacement_receipt" and exchange and claim.status == "补发运输" and claim.accepted_quantity:
        parcel = await parcel_for_update(session, order, "replacement", claim.postsale_id)
        move(parcel, "replacement_receipt", payload, now)
        _finish(claim, line, "已换货", claim.accepted_quantity)
    else:
        raise _invalid()
    claim.version += 1
    claim.updated_at = now


async def execute(operations, actor, action, payload, *, order_id=None, postsale_id=None):
    async def command(session, op):
        order = await session.scalar(select(CommerceOrder).where(
            CommerceOrder.round_id == op.round_id, CommerceOrder.order_id == op.order_id,
        ).with_for_update())
        if not order:
            raise _missing()
        kind = action.removeprefix("admin_")
        if kind == "apply_postsale":
            claim_id = await _apply(session, order, payload, operations.settings.customer_postsale_window_days)
            return order.order_id, claim_id
        if postsale_id:
            await _process(session, order, op, payload, kind, utc_now_naive())
        else:
            await forward(session, order, kind, payload, utc_now_naive())
        return order.order_id, postsale_id

    if postsale_id:
        return await operations.submit_claim(actor, action, postsale_id, payload, command)
    ref = OperationRef(round_id=payload.round_id, action=action, order_id=order_id,
                       order_detail_id=getattr(payload, "order_detail_id", None))
    return await operations.submit(actor, ref, payload, command)
