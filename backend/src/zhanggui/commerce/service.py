import base64
import hashlib
import json
from datetime import datetime, timezone
from decimal import Decimal
from typing import Any

from sqlalchemy import and_, func, literal, or_, select, union_all
from sqlalchemy.exc import SQLAlchemyError

from zhanggui.catalog.models import Category, Product, Sku
from zhanggui.commerce.expiry import lock_due_orders, lock_pending_orders, release_expired
from zhanggui.commerce.fulfillment import eligibility, line_availability
from zhanggui.commerce.models import (
    CommerceArchive, CommerceCarrier, CommerceInventory, CommerceOrder, CommerceOrderLine,
    CommercePackage, CommercePostsale, CommerceRegion, CommerceRound,
)
from zhanggui.commerce.provenance import archive_criteria
from zhanggui.commerce.schemas import CreateSandboxOrderRequest, QuoteItemInput
from zhanggui.core.errors import PlatformError
from zhanggui.storage.models import utc_now_naive

PRICING_DISCLAIMER = "沙箱演示参考价，非实时零售价"


def deterministic_demo_price(sku_id: str, category_name: str) -> Decimal:
    cat = category_name or ""
    if "笔记本" in cat or "电脑" in cat:
        low, high = 3999, 8999
    elif "显示器" in cat:
        low, high = 899, 3299
    elif "路由" in cat or "网络" in cat:
        low, high = 199, 1299
    elif "跑鞋" in cat or "鞋" in cat:
        low, high = 299, 1199
    elif "健身" in cat or "瑜伽" in cat or "运动" in cat:
        low, high = 79, 599
    elif "服装" in cat or "羽绒" in cat or "T恤" in cat:
        low, high = 99, 999
    elif "电源" in cat or "工控" in cat:
        low, high = 129, 699
    else:
        low, high = 149, 1599
    digest = int(hashlib.sha256(sku_id.encode("utf-8")).hexdigest()[:8], 16)
    price = low + (digest % (high - low + 1))
    return Decimal(price).quantize(Decimal("0.01"))


async def current_round(session, expected=None):
    current = await session.scalar(select(CommerceRound.round_id).where(
        CommerceRound.current_slot == 1, CommerceRound.ended_at.is_(None)).with_for_update(read=True))
    if not current:
        raise PlatformError("COMMERCE_UNAVAILABLE", "当前沙箱轮次暂不可读。", 503)
    if expected is not None and current != expected:
        raise PlatformError("ROUND_CHANGED", "沙箱轮次已变化，请刷新列表。", 409, {"round_id": current})
    return current


async def inventory_for_update(session, round_id: str, sku_ids: set[str]):
    """由业务事务按统一顺序锁定库存，缺行不能回退到轮次初始值。"""
    await current_round(session, round_id)
    rows = await session.scalars(select(CommerceInventory).where(
        CommerceInventory.round_id == round_id, CommerceInventory.sku_id.in_(sku_ids),
    ).order_by(CommerceInventory.sku_id).with_for_update())
    balances = {row.sku_id: row for row in rows}
    if balances.keys() != sku_ids or any(
        row.locked < 0 or row.reserved < 0 or row.on_hand < row.locked + row.reserved
        for row in balances.values()
    ):
        raise PlatformError("COMMERCE_UNAVAILABLE", "库存余额不完整，请稍后核对。", 503)
    return balances


def _snapshot_rows(value, fields):
    if not isinstance(value, list):
        return []
    return [{key: row[key] for key in fields if key in row and isinstance(row[key], (str, int, float))}
            for row in value if isinstance(row, dict)]


_NODE_FIELDS = ("stage", "title", "location", "detail", "time", "anomaly")


async def _delivery_dictionary(session, round_id: str):
    regions: dict[str, dict[str, list[str]]] = {}
    for row in await session.scalars(select(CommerceRegion).order_by(
            CommerceRegion.province, CommerceRegion.city, CommerceRegion.district)):
        if not all(value.strip() for value in (row.province, row.city, row.district)):
            raise PlatformError("COMMERCE_UNAVAILABLE", "平台地区字典不完整。", 503)
        regions.setdefault(row.province, {}).setdefault(row.city, []).append(row.district)
    carriers = list(await session.scalars(select(CommerceCarrier).order_by(CommerceCarrier.carrier_name)))
    defaults = [row.carrier_name for row in carriers if row.default_slot == 1]
    if not regions or len(defaults) != 1 or any(not row.carrier_name.strip() for row in carriers):
        raise PlatformError("COMMERCE_UNAVAILABLE", "平台地区或承运商字典尚未准备。", 503)
    return {
        "round_id": round_id, "pricing_disclaimer": PRICING_DISCLAIMER, "last_receiver": None,
        "carriers": [row.carrier_name for row in carriers], "default_carrier_name": defaults[0],
        "regions": [{"province": province, "cities": [
            {"city": city, "districts": districts} for city, districts in cities.items()
        ]} for province, cities in regions.items()],
    }


def resolve_delivery(payload: CreateSandboxOrderRequest, dictionary: dict[str, Any]) -> str:
    receiver = payload.receiver
    fields = []
    cities = next((row["cities"] for row in dictionary["regions"] if row["province"] == receiver.province), [])
    districts = next((row["districts"] for row in cities if row["city"] == receiver.city), [])
    if receiver.district not in districts:
        level = "province" if not cities else "city" if not districts else "district"
        fields.append({"path": ["body", "receiver", level], "code": "INVALID_INPUT", "message": "请重新选择地区。"})
    carrier = payload.carrier_name if payload.carrier_name is not None else dictionary["default_carrier_name"]
    if carrier not in dictionary["carriers"]:
        fields.append({"path": ["body", "carrier_name"], "code": "INVALID_INPUT", "message": "请重新选择承运商。"})
    if fields:
        raise PlatformError("INVALID_INPUT", "请重新核对收货地区和承运商。", 422, {"fields": fields})
    return carrier


async def locked_quote(session, round_id: str, items: list[QuoteItemInput]):
    sku_ids = {item.sku_id for item in items}
    rows = await session.execute(
        select(Sku.id, Product.name, Product.brand, Sku.model_code, Category.name.label("category_name"))
        .select_from(Sku).join(Product, Product.id == Sku.product_id).join(Category, Category.id == Product.category_id)
        .where(Sku.id.in_(sku_ids)).order_by(Sku.id).with_for_update(read=True)
    )
    catalog = {row.id: row for row in rows}
    missing = [item.sku_id for item in items if item.sku_id not in catalog]
    if missing:
        raise PlatformError("ITEM_UNAVAILABLE", "部分商品暂不可购买，请调整选择。", 409, {"sku_ids": missing})
    if any(not all((row.name, row.brand, row.model_code, row.category_name)) for row in catalog.values()):
        raise PlatformError("COMMERCE_UNAVAILABLE", "商品报价资料不完整，请稍后重读。", 503)

    pending = await lock_pending_orders(session, round_id, sku_ids)
    related = {line.sku_id for _, lines in pending.values() for line in lines}
    balances = await inventory_for_update(session, round_id, sku_ids | related)
    now = utc_now_naive()
    await release_expired(session, pending, balances, now)

    total = Decimal("0.00")
    result = []
    for item in items:
        row = catalog[item.sku_id]
        stock = balances[item.sku_id]
        available = stock.on_hand - stock.locked - stock.reserved
        price = deterministic_demo_price(item.sku_id, row.category_name)
        subtotal = price * item.quantity
        total += subtotal
        result.append({
            "sku_id": item.sku_id, "name": row.name, "brand": row.brand, "model_code": row.model_code,
            "category_name": row.category_name, "evidence_fingerprint": item.evidence_fingerprint,
            "quantity": item.quantity, "unit_price": float(price), "subtotal": float(subtotal),
            "stock_count": available, "shortage_quantity": max(item.quantity - available, 0),
        })
    quote = {
        "round_id": round_id, "server_time": _iso(now), "items": result, "total_amount": float(total),
        "pricing_disclaimer": PRICING_DISCLAIMER, "can_submit": all(not line["shortage_quantity"] for line in result),
    }
    return quote, balances


async def quote_in_transaction(session, round_id: str, items: list[QuoteItemInput]) -> dict[str, Any]:
    quote, _ = await locked_quote(session, round_id, items)
    return quote


class CommerceSandboxService:
    def __init__(self, platform_sessions: Any, settings=None, manager=False) -> None:
        self.settings = settings
        self.manager = manager
        self.platform_sessions = platform_sessions

    def _require_ready(self) -> None:
        if self.platform_sessions is None:
            raise PlatformError("COMMERCE_UNAVAILABLE", "平台沙箱暂不可用。", 503)

    async def get_regions_and_defaults(self, expected_round: str | None = None) -> dict[str, Any]:
        self._require_ready()
        try:
            async with self.platform_sessions() as session, session.begin():
                return await _delivery_dictionary(session, await current_round(session, expected_round))
        except (SQLAlchemyError, TimeoutError, OSError):
            raise PlatformError("COMMERCE_UNAVAILABLE", "平台地区和承运商暂不可读。", 503) from None

    async def check_delivery(self, payload: CreateSandboxOrderRequest) -> str:
        return resolve_delivery(payload, await self.get_regions_and_defaults(payload.round_id))

    async def quote(self, items: list[QuoteItemInput]) -> dict[str, Any]:
        self._require_ready()
        try:
            async with self.platform_sessions() as session, session.begin():
                return await quote_in_transaction(session, await current_round(session), items)
        except (SQLAlchemyError, TimeoutError, OSError):
            raise PlatformError("COMMERCE_UNAVAILABLE", "暂时无法核对价格和库存，请稍后重读。", 503) from None

    async def get_order_detail(self, order_id: str, owner_id: str, is_admin: bool,
                               source: str | None, round_id: str | None) -> dict[str, Any]:
        if (source == "sandbox") != (round_id is not None):
            raise PlatformError("INVALID_INPUT", "仅当前沙箱详情需要原轮次。", 422)
        try:
            page = await self.list_orders(owner_id, is_admin, None, 2, source, order_id, None, round_id)
        except PlatformError as exc:
            if exc.code != "ROUND_CHANGED":
                raise
            raise PlatformError("RESOURCE_NOT_FOUND", "记录不存在或当前账号不可访问。", 404) from None
        if not page["items"]:
            raise PlatformError("RESOURCE_NOT_FOUND", "记录不存在或当前账号不可访问。", 404)
        if len(page["items"]) != 1:
            raise PlatformError("ORDER_SOURCE_REQUIRED", "请先从订单列表选择来源。", 409)
        return {**page["items"][0], "server_time": page["server_time"]}

    async def list_orders(self, owner_id: str, is_admin_scope: bool, status_filter: str | None,
                          limit: int, source: str | None, exact: str | None, cursor: str | None,
                          expected_round: str | None = None, *, keyword: str | None = None) -> dict[str, Any]:
        self._require_ready()
        try:
            async with self.platform_sessions() as session, session.begin():
                current = await current_round(session, expected_round)
                if source != "archive":
                    pending = await lock_due_orders(
                        session, current, utc_now_naive(), owner=None if is_admin_scope else owner_id,
                        exact=exact, keyword=keyword,
                    )
                    if pending:
                        sku_ids = {line.sku_id for _, lines in pending.values() for line in lines}
                        balances = await inventory_for_update(session, current, sku_ids)
                        await release_expired(session, pending, balances, utc_now_naive())
                scope = hashlib.sha256(json.dumps(
                    [owner_id, is_admin_scope, source, status_filter, exact, current, limit]
                ).encode()).hexdigest()
                branches = []
                for name, model in (("sandbox", CommerceOrder), ("archive", CommerceArchive)):
                    if source and name != source:
                        continue
                    stmt = select(model.order_id, model.created_at, literal(name).label("source"))
                    if name == "sandbox":
                        stmt = stmt.where(CommerceOrder.round_id == current)
                    else:
                        stmt = stmt.where(*await archive_criteria(session))
                    if not is_admin_scope:
                        stmt = stmt.where(model.owner_id == owner_id)
                    if exact:
                        stmt = stmt.where(model.order_id == exact)
                    if keyword:
                        stmt = stmt.where(model.order_id.icontains(keyword, autoescape=True))
                    if status_filter == "anomaly":
                        if name == "sandbox":
                            stmt = stmt.where(CommerceOrder.order_id.in_(select(CommercePackage.order_id).where(
                                CommercePackage.anomaly_code.is_not(None))))
                        else:
                            stmt = stmt.where(CommerceArchive.snapshot_json["anomaly_code"].as_string().is_not(None))
                    elif status_filter:
                        stmt = stmt.where(model.order_status == status_filter)
                    branches.append(stmt)
                view = union_all(*branches).subquery()
                total = await session.scalar(select(func.count()).select_from(view))
                c = view.c
                query = select(view)
                if cursor is not None:
                    try:
                        if not cursor or len(cursor) > 1024:
                            raise ValueError
                        raw = base64.b64decode(cursor + "=" * (-len(cursor) % 4), altchars=b"-_", validate=True)
                        payload = json.loads(raw)
                        if not isinstance(payload, list):
                            raise ValueError
                        token, timestamp, origin, order_id, token_round = payload
                        if not isinstance(token_round, str) or not 1 <= len(token_round) <= 36:
                            raise ValueError
                        if token_round != current:
                            raise PlatformError("ROUND_CHANGED", "沙箱轮次已变化，请刷新列表。", 409, {"round_id": current})
                        if (token != scope or origin not in ("sandbox", "archive") or (source and origin != source)
                                or not isinstance(order_id, str) or not 1 <= len(order_id) <= 50):
                            raise ValueError
                        when = datetime.fromisoformat(timestamp) if timestamp is not None else None
                        if when and when.tzinfo is not None:
                            raise ValueError
                    except (ValueError, TypeError, UnicodeError):
                        raise PlatformError("INVALID_CURSOR", "订单游标已失效，请重读首页。", 400) from None
                    after = or_(c.source > origin, and_(c.source == origin, c.order_id < order_id))
                    query = query.where(and_(c.created_at.is_(None), after) if when is None else or_(
                        c.created_at.is_(None), c.created_at < when, and_(c.created_at == when, after)))
                if keyword:
                    query = query.order_by((c.order_id == keyword).desc())
                rows = (await session.execute(query.order_by(
                    c.created_at.desc(), c.source, c.order_id.desc()).limit(limit + 1))).all()
                next_cursor = None
                if len(rows) > limit:
                    last = rows[limit - 1]
                    data = [scope, last.created_at.isoformat() if last.created_at else None, last.source, last.order_id, current]
                    next_cursor = base64.urlsafe_b64encode(json.dumps(data).encode()).decode().rstrip("=")
                rows = rows[:limit]
                orders = [row.order_id for row in rows if row.source == "sandbox"]
                archives = [row.order_id for row in rows if row.source == "archive"]
                items = {}
                if orders:
                    lines = (await session.scalars(select(CommerceOrderLine).where(
                        CommerceOrderLine.order_id.in_(orders)).order_by(CommerceOrderLine.order_detail_id))).all()
                    packages = (await session.scalars(select(CommercePackage).where(
                        CommercePackage.order_id.in_(orders)).order_by(CommercePackage.created_at))).all()
                    claims = (await session.scalars(select(CommercePostsale).join(CommerceOrderLine).where(
                        CommerceOrderLine.order_id.in_(orders)).order_by(CommercePostsale.created_at))).all()
                    for order in await session.scalars(select(CommerceOrder).where(
                            CommerceOrder.order_id.in_(orders), CommerceOrder.round_id == current)):
                        if order.order_status == "待支付" and (not order.expires_at or order.expires_at <= utc_now_naive()):
                            raise PlatformError("COMMERCE_UNAVAILABLE", "订单到期状态待核对，请稍后重读。", 503)
                        line_ids = {line.order_detail_id for line in lines if line.order_id == order.order_id}
                        if not line_ids or any(not isinstance(line.snapshot_json, dict)
                                               for line in lines if line.order_id == order.order_id):
                            raise PlatformError("COMMERCE_UNAVAILABLE", "成交明细不完整，请稍后核对。", 503)
                        postsales = [claim for claim in claims if claim.order_detail_id in line_ids]
                        claim_ids = {claim.postsale_id for claim in postsales}
                        parcels = [{
                            "leg": parcel.leg, "logistics_id": parcel.logistics_id, "postsale_id": parcel.postsale_id,
                            "carrier_name": parcel.carrier_name, "stage_index": parcel.stage_index,
                            "anomaly_code": parcel.anomaly_code, "anomaly_note": parcel.anomaly_note,
                            "nodes": _snapshot_rows(parcel.nodes_json, _NODE_FIELDS),
                        } for parcel in packages if parcel.order_id == order.order_id
                            and (parcel.postsale_id in claim_ids or (parcel.postsale_id is None and parcel.leg == "forward"))]
                        active = {claim.order_detail_id: claim for claim in postsales if claim.active_slot}
                        window = (eligibility(order, self.settings.customer_postsale_window_days, utc_now_naive())
                                  if self.settings else ("POSTSALE_ELIGIBILITY_UNKNOWN", "请进入订单详情核对。"))
                        def availability(line):
                            claim = active.get(line.order_detail_id)
                            remaining, blocked = line_availability(line, claim, window)
                            return {"eligible_quantity": remaining,
                                    "active_postsale_id": claim.postsale_id if claim else None,
                                    "can_apply_postsale": not is_admin_scope and not blocked,
                                    "postsale_unavailable_reason": blocked[1] if blocked else None}

                        items["sandbox", order.order_id] = {
                            "source": "sandbox", "order_id": order.order_id, "round_id": current,
                            "source_type": order.source_type, "source_plan_id": order.source_plan_id,
                            "order_status": order.order_status, "version": order.version,
                            "total_amount": float(order.total_amount), "create_time": _iso(order.created_at),
                            "expires_at": _iso(order.expires_at), "payment_time": _iso(order.payment_time),
                            "delivered_time": _iso(order.delivered_time), "complete_time": _iso(order.complete_time),
                            "cancelled_at": _iso(order.cancelled_at), "cancel_reason": order.cancel_reason,
                            "refunded_amount": float(order.refund_amount) if order.refund_amount is not None else None,
                            "receiver_summary": order.receiver_summary, "destination_city": order.destination_city,
                            "carrier_name": order.carrier_name, "packages": parcels,
                            "nodes": next((p["nodes"] for p in parcels if p["leg"] == "forward"), []),
                            "postsales": [{
                                "postsale_id": claim.postsale_id, "order_detail_id": claim.order_detail_id,
                                "postsale_type": claim.postsale_type, "postsale_status": claim.status,
                                "quantity": claim.quantity, "version": claim.version, "accepted_quantity": claim.accepted_quantity,
                                "reason": claim.reason, "review_note": claim.review_note,
                                "inspection_note": next((node.get("detail") for parcel in parcels
                                    if parcel["postsale_id"] == claim.postsale_id and parcel["leg"] == "return"
                                    for node in parcel["nodes"] if node.get("title") == "已验收"), None),
                                "refund_amount": float(claim.refund_amount) if claim.refund_amount is not None else None,
                                "create_time": _iso(claim.created_at),
                            } for claim in postsales],
                            "items": [{"order_detail_id": line.order_detail_id, "catalog_sku_id": line.sku_id,
                                       "name": line.snapshot_json.get("name"), "quantity": line.quantity,
                                       "line_version": line.line_version, "unit_price": float(line.unit_price),
                                       "brand": line.snapshot_json.get("brand"), "model_code": line.snapshot_json.get("model_code"),
                                       "subtotal": float(line.line_amount), **availability(line)}
                                      for line in lines if line.order_id == order.order_id],
                        }
                if archives:
                    for row in await session.scalars(select(CommerceArchive).where(CommerceArchive.order_id.in_(archives))):
                        snapshot = row.snapshot_json
                        missing = snapshot.get("missing_fields")
                        amount = snapshot.get("total_amount")
                        source_type = snapshot.get("source_type")
                        items["archive", row.order_id] = {
                            "source": "archive", "order_id": row.order_id, "order_status": row.order_status,
                            "create_time": _iso(row.created_at), "source_type": source_type if isinstance(source_type, str) else None,
                            "total_amount": amount if type(amount) in (int, float) else None,
                            "items": _snapshot_rows(snapshot.get("items"), (
                                "order_detail_id", "catalog_sku_id", "name", "brand", "model_code",
                                "quantity", "unit_price", "subtotal")),
                            "nodes": _snapshot_rows(snapshot.get("nodes"), _NODE_FIELDS),
                            "postsales": _snapshot_rows(snapshot.get("postsales"), (
                                "postsale_id", "order_detail_id", "postsale_type", "postsale_status", "quantity",
                                "refund_amount", "create_time", "complete_time")),
                            "missing_fields": [field for field in missing if isinstance(field, str)] if isinstance(missing, list) else [],
                            "read_only_reason": "旧轮次归档仅供查看。",
                        }
                result = []
                for row in rows:
                    item = items[row.source, row.order_id]
                    is_current_owner = row.source == "sandbox" and not is_admin_scope
                    manager = is_admin_scope and self.manager and row.source == "sandbox"
                    can_ship = is_current_owner or manager
                    parcel = next((p for p in item.get("packages", []) if p["leg"] == "forward"), None)
                    stage = parcel["stage_index"] if parcel and item["order_status"] == "已发货" else 0
                    normal = bool(stage and not parcel["anomaly_code"])
                    item["capabilities"] = {
                        "can_pay": is_current_owner and item["order_status"] == "待支付",
                        "can_cancel": is_current_owner and item["order_status"] in {"待支付", "待发货"},
                        "can_advance": can_ship and (item["order_status"] == "待发货" or (normal and stage in (1, 2))),
                        "can_toggle_anomaly": can_ship and stage in (1, 2, 3),
                        "can_confirm_receipt": is_current_owner and normal and stage == 3,
                        "can_complete": is_current_owner and item["order_status"] == "已签收",
                        "can_apply_postsale": is_current_owner and any(line["can_apply_postsale"] for line in item["items"]),
                    }
                    if row.source == "sandbox":
                        for claim in item["postsales"]:
                            state = claim["postsale_status"]
                            leg = {"退件运输": "return", "补发运输": "replacement"}.get(state)
                            package = next((p for p in item["packages"]
                                            if p["postsale_id"] == claim["postsale_id"] and p["leg"] == leg), None)
                            moving = package["stage_index"] if package else 0
                            ready = bool(moving and not package["anomaly_code"])
                            claim["capabilities"] = {
                                "can_review": manager and state == "审核中",
                                "can_return": is_current_owner and state == "待退件",
                                "can_inspect": manager and ready and moving == 3 and leg == "return",
                                "can_refund": manager and state == "退款中",
                                "can_reship": manager and state == "待补发",
                                "can_postsale_advance": can_ship and ready and moving in (1, 2),
                                "can_postsale_anomaly": can_ship and moving in (1, 2, 3),
                                "can_replacement_receipt": is_current_owner and ready and moving == 3 and leg == "replacement",
                            }
                    result.append(item)
                return {"round_id": current, "items": result, "total": total, "next_cursor": next_cursor,
                        "server_time": _iso(utc_now_naive())}
        except (SQLAlchemyError, TimeoutError, OSError):
            raise PlatformError("COMMERCE_UNAVAILABLE", "平台沙箱订单暂不可读，请核对迁移和连接。", 503) from None


def _iso(value: datetime | None) -> str | None:
    return value.replace(tzinfo=timezone.utc).isoformat() if value is not None else None
