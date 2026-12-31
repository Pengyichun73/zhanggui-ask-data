"""正向履约和售后包裹共用同一组运输节点。"""

from datetime import timezone
from uuid import uuid4

from sqlalchemy import select

from zhanggui.commerce.models import CommerceCarrier, CommercePackage
from zhanggui.core.errors import PlatformError
from zhanggui.unified.contracts import evaluate_eligibility

STAGES = ("待发货", "已揽收", "干线中转", "派送中", "已签收")


def check_version(expected, actual):
    if expected != actual:
        raise PlatformError("VERSION_CONFLICT", "版本已变化，请核对最新记录后重新决定。", 409)


def eligibility(order, days, now):
    if order.order_status not in {"已签收", "已完成"}:
        return "INVALID_POSTSALE_STATE", "签收后才能申请售后。"
    result = evaluate_eligibility(330, order.delivered_time, days, now=now)
    if result["eligibility"] == "undetermined":
        return "POSTSALE_ELIGIBILITY_UNKNOWN", "签收时间无法核实，请稍后重新核对。"
    if result["eligibility"] != "eligible":
        return "POSTSALE_WINDOW_CLOSED", "已超过原签收时间对应的售后窗口。"
    return None


def line_availability(line, active, window):
    occupied = 0 if not active else (active.quantity if active.accepted_quantity is None else active.accepted_quantity)
    available = line.quantity - line.consumed_quantity - occupied
    if available < 0:
        raise PlatformError("COMMERCE_UNAVAILABLE", "明细额度无法核实。", 503)
    if active:
        return available, ("POSTSALE_ACTIVE", "本行有进行中的售后，请先查看该笔。")
    if not available:
        return 0, ("POSTSALE_QUANTITY_EXCEEDED", "本行已无剩余申请量。")
    return available, window


def _record(parcel, now, title=None, detail=None):
    parcel.updated_at = now
    parcel.nodes_json = [*parcel.nodes_json, {
        "stage": STAGES[parcel.stage_index], "title": title or STAGES[parcel.stage_index],
        "time": now.replace(tzinfo=timezone.utc).isoformat(), "detail": detail or "",
        "anomaly": bool(parcel.anomaly_code),
    }]


async def ship(session, order, carrier, now, leg="forward", claim_id=None):
    if not await session.get(CommerceCarrier, carrier, with_for_update={"read": True}):
        raise PlatformError("INVALID_INPUT", "请重新选择平台承运商。", 422)
    parcel = CommercePackage(logistics_id=str(uuid4()), order_id=order.order_id, postsale_id=claim_id,
                             leg=leg, carrier_name=carrier, stage_index=1, nodes_json=[], created_at=now)
    _record(parcel, now)
    session.add(parcel)


def move(parcel, action, payload, now):
    if not parcel or parcel.stage_index not in (1, 2, 3):
        raise PlatformError("INVALID_ORDER_STATE", "当前包裹不在运输中。", 409)
    if action == "anomaly":
        if bool(parcel.anomaly_code) == payload.enabled:
            return False
        parcel.anomaly_code = "exception" if payload.enabled else None
        parcel.anomaly_note = payload.reason if payload.enabled else None
        _record(parcel, now, "标记异常" if payload.enabled else "解除异常", payload.reason)
        return True
    if parcel.anomaly_code:
        raise PlatformError("LOGISTICS_BLOCKED", "请先解除当前包裹的物流异常。", 409)
    if (action == "advance") != (parcel.stage_index < 3):
        raise PlatformError("INVALID_ORDER_STATE", "请按当前配送节点办理。", 409)
    parcel.stage_index += 1
    _record(parcel, now, "已验收" if action == "inspect" else None)
    return True


async def parcel_for_update(session, order, leg, claim_id=None):
    return (await session.scalars(select(CommercePackage).where(
        CommercePackage.order_id == order.order_id, CommercePackage.leg == leg,
        CommercePackage.postsale_id == claim_id,
    ).with_for_update())).one_or_none()


async def forward(session, order, action, payload, now):
    check_version(payload.expected_version, order.version)
    invalid = PlatformError("INVALID_ORDER_STATE", "订单状态已变化，请核对最新履约进度。", 409)
    if action == "complete":
        if order.order_status != "已签收" or not order.delivered_time:
            raise invalid
        order.order_status, order.complete_time = "已完成", now
    elif action == "advance" and order.order_status == "待发货":
        if not order.payment_time or await parcel_for_update(session, order, "forward"):
            raise invalid
        order.carrier_name = payload.carrier_name or order.carrier_name
        await ship(session, order, order.carrier_name, now)
        order.order_status = "已发货"
    else:
        if order.order_status != "已发货" or order.delivered_time or getattr(payload, "carrier_name", None):
            raise invalid
        parcel = await parcel_for_update(session, order, "forward")
        if not move(parcel, "anomaly" if action == "toggle_anomaly" else action, payload, now):
            return
        if action == "confirm_receipt":
            order.order_status, order.delivered_time = "已签收", now
    order.version += 1
    order.updated_at = now
