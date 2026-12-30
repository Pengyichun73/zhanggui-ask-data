import hashlib
from datetime import datetime
from decimal import Decimal
import uuid
from typing import Any

from sqlalchemy import delete, select, text
from sqlalchemy.exc import IntegrityError, SQLAlchemyError

from zhanggui.catalog.models import Category, DocumentLink, LegacySkuLink, Product, Sku
from zhanggui.commerce.models import CommerceSandboxOrder
from zhanggui.commerce.schemas import (
    CreatePostsaleRequest,
    CreateSandboxOrderRequest,
    QuoteItemInput,
    ReceiverInput,
)
from zhanggui.core.errors import PlatformError
from zhanggui.storage.models import utc_now_naive
from zhanggui.unified.models import CustomerGrant, KnowledgeApplicability, ProductModel, SkuModelMapping

PRICING_DISCLAIMER = "沙箱演示参考价，非实时零售价"
DEFAULT_CARRIER = "顺丰"
STAGE_LABELS = ["待发货", "已揽收", "干线中转", "派送中", "已签收"]


def _now_str() -> str:
    return datetime.now().strftime("%Y-%m-%d %H:%M:%S")


def _new_id(prefix: str) -> str:
    day = datetime.now().strftime("%Y%m%d")
    suffix = uuid.uuid4().hex[:6].upper()
    return f"{prefix}-{day}-{suffix}"


def _short_hash(value: str, length: int = 12) -> str:
    return hashlib.sha256(value.encode("utf-8")).hexdigest()[:length].upper()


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


def _map_category(category_name: str, existing: set[str]) -> str:
    if category_name in existing:
        return category_name
    rules = [
        ("路由", "路由器"),
        ("显示器", "显示器"),
        ("笔记本", "笔记本电脑"),
        ("跑鞋", "运动户外"),
        ("健身", "运动户外"),
        ("瑜伽", "运动户外"),
        ("运动", "运动户外"),
        ("服装", "服装"),
        ("鞋", "服装"),
        ("美妆", "美妆"),
        ("家具", "家具"),
        ("母婴", "母婴"),
        ("图书", "图书"),
        ("食品", "食品"),
        ("电源", "数码"),
    ]
    for needle, target in rules:
        if needle in (category_name or "") and target in existing:
            return target
    if "数码" in existing:
        return "数码"
    return sorted(existing)[0] if existing else "数码"


def _format_tracking(nodes: list[dict[str, Any]]) -> str:
    parts: list[str] = []
    for node in reversed(nodes):
        prefix = "【异常】" if node.get("anomaly") else ""
        parts.append(f"[{node.get('time', '')}] {prefix}{node.get('title', '')} {node.get('location', '')} {node.get('detail', '')}".strip())
    joined = " | ".join(parts)
    return joined[:480]


def _mask_phone(phone: str) -> str:
    p = phone.strip()
    if len(p) >= 7:
        return f"{p[:3]}****{p[-4:]}"
    return p


class CommerceSandboxService:
    def __init__(self, platform_sessions: Any, customer_sessions: Any) -> None:
        self.platform_sessions = platform_sessions
        self.customer_sessions = customer_sessions

    def _require_ready(self) -> None:
        if self.platform_sessions is None or self.customer_sessions is None:
            raise PlatformError("COMMERCE_UNAVAILABLE", "沙箱交易数据连接尚未配置。", 503)

    async def get_regions_and_defaults(self, owner_id: str) -> dict[str, Any]:
        self._require_ready()
        async with self.customer_sessions() as cs:
            region_rows = (
                await cs.execute(text("SELECT province, city, district FROM region ORDER BY province, city, district"))
            ).mappings().all()
            carrier_rows = (
                await cs.execute(text("SELECT company_name FROM logistics_company ORDER BY company_name"))
            ).mappings().all()

        regions: list[dict[str, Any]] = []
        prov_map: dict[str, dict[str, list[str]]] = {}
        for row in region_rows:
            p, c, d = row["province"], row["city"], row["district"]
            prov_map.setdefault(p, {}).setdefault(c, []).append(d)
        for p, cities in prov_map.items():
            regions.append({
                "province": p,
                "cities": [{"city": c, "districts": ds} for c, ds in cities.items()],
            })

        last_receiver = None
        async with self.platform_sessions() as ps:
            grant_customer_id = await ps.scalar(
                select(CustomerGrant.customer_id)
                .where(
                    CustomerGrant.owner_id == owner_id,
                    CustomerGrant.source_system == "ecs",
                    CustomerGrant.active.is_(True),
                )
                .limit(1)
            )
        if grant_customer_id:
            async with self.customer_sessions() as cs:
                last_row = (
                    await cs.execute(
                        text(
                            "SELECT receiver_name, receiver_phone, receive_province, receive_city, "
                            "receive_district, receive_street_address "
                            "FROM receive_info WHERE user_id = :uid ORDER BY receive_id DESC LIMIT 1"
                        ),
                        {"uid": grant_customer_id},
                    )
                ).mappings().first()
                if last_row:
                    last_receiver = {
                        "receiver_name": last_row["receiver_name"],
                        "receiver_phone": last_row["receiver_phone"],
                        "province": last_row["receive_province"],
                        "city": last_row["receive_city"],
                        "district": last_row["receive_district"],
                        "street_address": last_row["receive_street_address"],
                    }

        return {
            "regions": regions,
            "carriers": [r["company_name"] for r in carrier_rows] or [DEFAULT_CARRIER],
            "last_receiver": last_receiver,
            "pricing_disclaimer": PRICING_DISCLAIMER,
        }

    async def quote(self, items: list[QuoteItemInput]) -> dict[str, Any]:
        self._require_ready()
        results: list[dict[str, Any]] = []
        total = Decimal("0.00")
        async with self.platform_sessions() as ps:
            sku_ids = [i.sku_id for i in items]
            rows = (
                await ps.execute(
                    select(Sku, Product, Category)
                    .join(Product, Sku.product_id == Product.id)
                    .join(Category, Product.category_id == Category.id)
                    .where(Sku.id.in_(sku_ids))
                )
            ).all()
            by_id = {sku.id: (sku, prod, cat) for sku, prod, cat in rows}
            legacy_rows = (
                await ps.execute(
                    select(LegacySkuLink).where(LegacySkuLink.sku_id.in_(sku_ids), LegacySkuLink.source_system == "ecs")
                )
            ).scalars().all()
            legacy_map = {row.sku_id: row.source_sku_id for row in legacy_rows}

        zg_stock_map: dict[str, tuple[Decimal, int]] = {}
        legacy_ids = list(set(legacy_map.values()))
        if legacy_ids:
            placeholders = ", ".join(f":l{i}" for i in range(len(legacy_ids)))
            params = {f"l{i}": lid for i, lid in enumerate(legacy_ids)}
            async with self.customer_sessions() as cs:
                existing_rows = (
                    await cs.execute(
                        text(f"SELECT sku_id, sku_price, sku_count FROM sku_info WHERE sku_id IN ({placeholders})"),
                        params,
                    )
                ).mappings().all()
                for row in existing_rows:
                    zg_stock_map[row["sku_id"]] = (Decimal(str(row["sku_price"])), int(row["sku_count"]))

        for item in items:
            found = by_id.get(item.sku_id)
            if found is None:
                raise PlatformError("CATALOG_SKU_NOT_FOUND", f"未找到商品 {item.sku_id}。", 404)
            sku, prod, cat = found
            legacy_id = legacy_map.get(sku.id)
            bridged = legacy_id in zg_stock_map if legacy_id else False
            if bridged and legacy_id:
                unit_price, stock_count = zg_stock_map[legacy_id]
                zg_sku_id = legacy_id
            else:
                unit_price = deterministic_demo_price(sku.id, cat.name)
                stock_count = 999
                zg_sku_id = f"SIMSKU-{_short_hash(sku.id, 12)}"
            subtotal = (unit_price * item.quantity).quantize(Decimal("0.01"))
            total += subtotal
            results.append({
                "sku_id": sku.id,
                "zg_sku_id": zg_sku_id,
                "name": prod.name,
                "brand": prod.brand,
                "model_code": sku.model_code,
                "category_name": cat.name,
                "quantity": item.quantity,
                "unit_price": float(unit_price),
                "subtotal": float(subtotal),
                "stock_count": stock_count,
                "bridged": bridged,
                "evidence_fingerprint": item.evidence_fingerprint,
            })
        return {
            "items": results,
            "total_amount": float(total.quantize(Decimal("0.01"))),
            "pricing_disclaimer": PRICING_DISCLAIMER,
        }

    async def _ensure_customer_grant(self, owner_id: str) -> str:
        async with self.platform_sessions() as ps, ps.begin():
            existing = await ps.scalar(
                select(CustomerGrant.customer_id)
                .where(
                    CustomerGrant.owner_id == owner_id,
                    CustomerGrant.source_system == "ecs",
                    CustomerGrant.active.is_(True),
                )
                .limit(1)
            )
            customer_id = existing or f"SIM-CUST-{_short_hash(owner_id, 10)}"
            if existing is None:
                ps.add(CustomerGrant(
                    owner_id=owner_id,
                    source_system="ecs",
                    customer_id=customer_id,
                    active=True,
                    demo=True,
                ))
        async with self.customer_sessions() as cs, cs.begin():
            await cs.execute(
                text("INSERT IGNORE INTO user_info (user_id) VALUES (:uid)"),
                {"uid": customer_id},
            )
        return customer_id

    async def _ensure_sku_and_manual_bridge(self, item: QuoteItemInput) -> dict[str, Any]:
        async with self.platform_sessions() as ps:
            row = (
                await ps.execute(
                    select(Sku, Product, Category)
                    .join(Product, Sku.product_id == Product.id)
                    .join(Category, Product.category_id == Category.id)
                    .where(Sku.id == item.sku_id)
                )
            ).first()
            if row is None:
                raise PlatformError("CATALOG_SKU_NOT_FOUND", f"未找到商品 {item.sku_id}。", 404)
            sku, prod, cat = row
            legacy_id = await ps.scalar(
                select(LegacySkuLink.source_sku_id)
                .where(LegacySkuLink.sku_id == sku.id, LegacySkuLink.source_system == "ecs")
                .limit(1)
            )
            doc_links = (
                await ps.execute(
                    select(DocumentLink).where(
                        DocumentLink.sku_id == sku.id,
                        DocumentLink.confirmed.is_(True),
                        DocumentLink.document_id.is_not(None),
                        DocumentLink.revision_id.is_not(None),
                    )
                )
            ).scalars().all()

        async with self.customer_sessions() as cs, cs.begin():
            cat_rows = (await cs.execute(text("SELECT product_category FROM product_category"))).scalars().all()
            existing_cats = set(cat_rows)
            zg_sku_id: str | None = None
            unit_price = deterministic_demo_price(sku.id, cat.name)
            if legacy_id:
                existing_row = (
                    await cs.execute(
                        text("SELECT sku_id, sku_price FROM sku_info WHERE sku_id = :sid"),
                        {"sid": legacy_id},
                    )
                ).mappings().first()
                if existing_row:
                    zg_sku_id = existing_row["sku_id"]
                    unit_price = Decimal(str(existing_row["sku_price"]))
            if zg_sku_id is None:
                zg_sku_id = f"SIMSKU-{_short_hash(sku.id, 12)}"
                mapped_cat = _map_category(cat.name, existing_cats)
                safe_name = f"{prod.brand} {sku.model_code} {prod.name}".strip()[:95]
                await cs.execute(
                    text(
                        "INSERT IGNORE INTO sku_info (sku_id, sku_name, sku_price, sku_category, sku_count) "
                        "VALUES (:sid, :sname, :price, :cat, 999)"
                    ),
                    {"sid": zg_sku_id, "sname": safe_name, "price": unit_price, "cat": mapped_cat},
                )

        # 补齐平台侧 service_product_models / service_sku_models / service_knowledge_applicability
        product_model_id = f"cat:{prod.id}"[:64]
        model_code = (sku.model_code or sku.id)[:191]
        async with self.platform_sessions() as ps, ps.begin():
            pm = await ps.scalar(select(ProductModel).where(ProductModel.model_code == model_code))
            if pm is None:
                pm = await ps.get(ProductModel, product_model_id)
            if pm is None:
                pm = ProductModel(id=product_model_id, model_code=model_code, display_name=prod.name[:255])
                ps.add(pm)
                await ps.flush()
            existing_map = await ps.get(SkuModelMapping, ("ecs", zg_sku_id))
            if existing_map is None:
                ps.add(SkuModelMapping(
                    source_system="ecs",
                    sku_id=zg_sku_id,
                    product_id=pm.id,
                    basis=f"沙箱下单自动桥接目录型号 {sku.id}",
                    confirmed=True,
                ))
            for dl in doc_links:
                if not dl.document_id or not dl.revision_id:
                    continue
                app_key = (pm.id, dl.document_id, dl.revision_id)
                if await ps.get(KnowledgeApplicability, app_key) is None:
                    ps.add(KnowledgeApplicability(
                        product_id=pm.id,
                        document_id=dl.document_id,
                        revision_id=dl.revision_id,
                        basis=f"沙箱下单自动同步原厂资料关联 ({sku.id})",
                        confirmed=True,
                    ))

        return {
            "catalog_sku_id": sku.id,
            "zg_sku_id": zg_sku_id,
            "name": prod.name,
            "brand": prod.brand,
            "model_code": sku.model_code,
            "category_name": cat.name,
            "quantity": item.quantity,
            "unit_price": float(unit_price),
            "subtotal": float((unit_price * item.quantity).quantize(Decimal("0.01"))),
            "evidence_fingerprint": item.evidence_fingerprint,
        }

    async def _ensure_receive_info(self, customer_id: str, receiver: ReceiverInput) -> str:
        async with self.customer_sessions() as cs, cs.begin():
            valid_region = await cs.scalar(
                text("SELECT 1 FROM region WHERE province = :p AND city = :c AND district = :d LIMIT 1"),
                {"p": receiver.province, "c": receiver.city, "d": receiver.district},
            )
            if not valid_region:
                raise PlatformError("INVALID_REGION", "所选省市区不在可用区域字典中，请重新选择。", 422)
            existing_id = await cs.scalar(
                text(
                    "SELECT receive_id FROM receive_info "
                    "WHERE user_id = :uid AND receiver_name = :rn AND receiver_phone = :rp "
                    "AND receive_province = :p AND receive_city = :c AND receive_district = :d "
                    "AND receive_street_address = :addr LIMIT 1"
                ),
                {
                    "uid": customer_id,
                    "rn": receiver.receiver_name.strip(),
                    "rp": receiver.receiver_phone.strip(),
                    "p": receiver.province,
                    "c": receiver.city,
                    "d": receiver.district,
                    "addr": receiver.street_address.strip(),
                },
            )
            if existing_id:
                return str(existing_id)
            rcv_id = f"SIMRCV-{uuid.uuid4().hex[:12].upper()}"
            await cs.execute(
                text(
                    "INSERT INTO receive_info "
                    "(receive_id, user_id, receiver_name, receiver_phone, receive_province, receive_city, receive_district, receive_street_address) "
                    "VALUES (:rid, :uid, :rn, :rp, :p, :c, :d, :addr)"
                ),
                {
                    "rid": rcv_id,
                    "uid": customer_id,
                    "rn": receiver.receiver_name.strip(),
                    "rp": receiver.receiver_phone.strip(),
                    "p": receiver.province,
                    "c": receiver.city,
                    "d": receiver.district,
                    "addr": receiver.street_address.strip(),
                },
            )
            return rcv_id

    async def create_order(self, owner_id: str, payload: CreateSandboxOrderRequest) -> dict[str, Any]:
        self._require_ready()
        # 幂等检查
        async with self.platform_sessions() as ps:
            prior = await ps.scalar(
                select(CommerceSandboxOrder).where(
                    CommerceSandboxOrder.owner_id == owner_id,
                    CommerceSandboxOrder.idempotency_key == payload.idempotency_key,
                )
            )
            if prior is not None:
                return await self.get_order_detail(prior.order_id, owner_id, is_admin=True)

        customer_id = await self._ensure_customer_grant(owner_id)
        receive_id = await self._ensure_receive_info(customer_id, payload.receiver)
        bridged_items = [await self._ensure_sku_and_manual_bridge(item) for item in payload.items]

        order_id = _new_id("SIM")
        now_dt = datetime.now().replace(microsecond=0)
        order_status = "待发货" if payload.pay_immediately else "待支付"
        carrier = payload.carrier_name or DEFAULT_CARRIER

        nodes: list[dict[str, Any]] = [
            {
                "stage": 0,
                "title": "沙箱订单已创建" + ("并完成模拟支付" if payload.pay_immediately else "（待支付）"),
                "location": payload.receiver.city,
                "detail": "演示参考价下单，未发生真实扣款；等待商家发货。",
                "time": _now_str(),
                "anomaly": False,
            }
        ]
        receiver_summary = (
            f"{payload.receiver.receiver_name} · {_mask_phone(payload.receiver.receiver_phone)} · "
            f"{payload.receiver.province}{payload.receiver.city}{payload.receiver.district}{payload.receiver.street_address}"
        )[:255]

        try:
            async with self.customer_sessions() as cs, cs.begin():
                valid_carrier = await cs.scalar(
                    text("SELECT company_name FROM logistics_company WHERE company_name = :c"),
                    {"c": carrier},
                )
                if not valid_carrier:
                    carrier = DEFAULT_CARRIER
                await cs.execute(
                    text(
                        "INSERT INTO order_info (order_id, create_time, payment_time, user_id, receive_id, order_status) "
                        "VALUES (:oid, :ct, :pt, :uid, :rid, :st)"
                    ),
                    {
                        "oid": order_id,
                        "ct": now_dt,
                        "pt": now_dt if payload.pay_immediately else None,
                        "uid": customer_id,
                        "rid": receive_id,
                        "st": order_status,
                    },
                )
                for idx, item in enumerate(bridged_items, start=1):
                    detail_id = f"{order_id}-L{idx:02d}"[:50]
                    unit_price = Decimal(str(item["unit_price"]))
                    qty = int(item["quantity"])
                    total_amt = (unit_price * qty).quantize(Decimal("0.01"))
                    await cs.execute(
                        text(
                            "INSERT INTO order_detail "
                            "(order_detail_id, order_id, sku_id, sku_name, sku_count, total_amount, discount_amount, final_amount) "
                            "VALUES (:did, :oid, :sid, :sname, :qty, :tot, 0.00, :fin)"
                        ),
                        {
                            "did": detail_id,
                            "oid": order_id,
                            "sid": item["zg_sku_id"],
                            "sname": f"{item['brand']} {item['model_code']} {item['name']}"[:95],
                            "qty": qty,
                            "tot": total_amt,
                            "fin": total_amt,
                        },
                    )
                    await cs.execute(
                        text("UPDATE sku_info SET sku_count = GREATEST(0, sku_count - :qty) WHERE sku_id = :sid"),
                        {"qty": qty, "sid": item["zg_sku_id"]},
                    )
                    item["order_detail_id"] = detail_id

            async with self.platform_sessions() as ps, ps.begin():
                ps.add(CommerceSandboxOrder(
                    order_id=order_id,
                    owner_id=owner_id,
                    customer_id=customer_id,
                    source_type=payload.source_type,
                    source_plan_id=payload.source_plan_id,
                    idempotency_key=payload.idempotency_key,
                    carrier_name=carrier,
                    logistics_id=None,
                    stage_index=0,
                    anomaly_code=None,
                    anomaly_note=None,
                    receiver_summary=receiver_summary,
                    destination_city=payload.receiver.city,
                    nodes_json=nodes,
                    items_json=bridged_items,
                    created_at=utc_now_naive(),
                    updated_at=utc_now_naive(),
                ))
        except IntegrityError:
            async with self.platform_sessions() as ps:
                prior = await ps.scalar(
                    select(CommerceSandboxOrder).where(
                        CommerceSandboxOrder.owner_id == owner_id,
                        CommerceSandboxOrder.idempotency_key == payload.idempotency_key,
                    )
                )
                if prior is not None:
                    return await self.get_order_detail(prior.order_id, owner_id, is_admin=True)
            raise PlatformError("ORDER_CREATE_CONFLICT", "订单创建发生并发冲突，请重试。", 409) from None
        except SQLAlchemyError as exc:
            raise PlatformError("ORDER_CREATE_FAILED", f"写入沙箱订单失败：{exc.__class__.__name__}", 503) from None

        return await self.get_order_detail(order_id, owner_id, is_admin=True)

    async def _get_sandbox_row(self, order_id: str, owner_id: str, is_admin: bool) -> CommerceSandboxOrder:
        if not order_id.startswith("SIM-"):
            raise PlatformError("SANDBOX_ONLY", "仅允许操作沙箱演示订单（SIM- 前缀）。", 403)
        async with self.platform_sessions() as ps:
            row = await ps.get(CommerceSandboxOrder, order_id)
        if row is None:
            raise PlatformError("ORDER_NOT_FOUND", "未找到该沙箱演示订单。", 404)
        if not is_admin and row.owner_id != owner_id:
            raise PlatformError("ORDER_FORBIDDEN", "当前账号无权操作该订单。", 403)
        return row

    async def _build_order_payload(self, row: CommerceSandboxOrder) -> dict[str, Any]:
        async with self.customer_sessions() as cs:
            oi = (
                await cs.execute(
                    text(
                        "SELECT order_id, order_status, create_time, payment_time, delivered_time, complete_time "
                        "FROM order_info WHERE order_id = :oid"
                    ),
                    {"oid": row.order_id},
                )
            ).mappings().first()
            details = (
                await cs.execute(
                    text(
                        "SELECT order_detail_id, sku_id, sku_name, sku_count, final_amount "
                        "FROM order_detail WHERE order_id = :oid ORDER BY order_detail_id"
                    ),
                    {"oid": row.order_id},
                )
            ).mappings().all()
            postsale_rows = (
                await cs.execute(
                    text(
                        "SELECT p.postsale_id, p.order_detail_id, p.postsale_type, p.postsale_reason, "
                        "p.postsale_status, p.refund_amount, p.create_time, p.complete_time, "
                        "(SELECT pl.logistics_id FROM postsale_logistics pl WHERE pl.postsale_id = p.postsale_id LIMIT 1) AS return_logistics_id "
                        "FROM postsale p JOIN order_detail d ON d.order_detail_id = p.order_detail_id "
                        "WHERE d.order_id = :oid ORDER BY p.create_time DESC"
                    ),
                    {"oid": row.order_id},
                )
            ).mappings().all()

        order_status = oi["order_status"] if oi else "已清理"
        total_amount = sum(float(d["final_amount"]) for d in details) if details else sum(float(i.get("subtotal", 0)) for i in (row.items_json or []))
        has_active_postsale = any(p["postsale_status"] in {"审核中", "退款中", "退货中", "换退货", "换发货"} for p in postsale_rows)

        return {
            "order_id": row.order_id,
            "owner_id": row.owner_id,
            "customer_id": row.customer_id,
            "source_type": row.source_type,
            "source_plan_id": row.source_plan_id,
            "order_status": order_status,
            "stage_index": row.stage_index,
            "stage_label": STAGE_LABELS[min(max(row.stage_index, 0), 4)],
            "carrier_name": row.carrier_name,
            "logistics_id": row.logistics_id,
            "anomaly_code": row.anomaly_code,
            "anomaly_note": row.anomaly_note,
            "receiver_summary": row.receiver_summary,
            "destination_city": row.destination_city,
            "total_amount": round(total_amount, 2),
            "pricing_disclaimer": PRICING_DISCLAIMER,
            "create_time": oi["create_time"].isoformat() if oi and oi["create_time"] else row.created_at.isoformat(),
            "payment_time": oi["payment_time"].isoformat() if oi and oi["payment_time"] else None,
            "delivered_time": oi["delivered_time"].isoformat() if oi and oi["delivered_time"] else None,
            "complete_time": oi["complete_time"].isoformat() if oi and oi["complete_time"] else None,
            "items": row.items_json or [],
            "nodes": row.nodes_json or [],
            "postsales": [
                {
                    "postsale_id": p["postsale_id"],
                    "order_detail_id": p["order_detail_id"],
                    "postsale_type": p["postsale_type"],
                    "postsale_reason": p["postsale_reason"],
                    "postsale_status": p["postsale_status"],
                    "refund_amount": float(p["refund_amount"] or 0),
                    "return_logistics_id": p["return_logistics_id"],
                    "create_time": p["create_time"].isoformat() if p["create_time"] else None,
                    "complete_time": p["complete_time"].isoformat() if p["complete_time"] else None,
                }
                for p in postsale_rows
            ],
            "capabilities": {
                "can_pay": order_status == "待支付",
                "can_cancel": order_status in {"待支付", "待发货"},
                "can_advance": order_status in {"待发货", "已发货"} and row.stage_index < 4,
                "can_toggle_anomaly": order_status == "已发货" and 1 <= row.stage_index <= 3,
                "can_confirm_receipt": order_status in {"已发货", "已签收"},
                "can_apply_postsale": order_status in {"已签收", "已完成"} and not has_active_postsale,
            },
        }

    async def get_order_detail(self, order_id: str, owner_id: str, is_admin: bool) -> dict[str, Any]:
        self._require_ready()
        row = await self._get_sandbox_row(order_id, owner_id, is_admin)
        return await self._build_order_payload(row)

    async def list_orders(self, owner_id: str, is_admin_scope: bool, status_filter: str | None = None, limit: int = 30) -> dict[str, Any]:
        self._require_ready()
        async with self.platform_sessions() as ps:
            stmt = select(CommerceSandboxOrder).order_by(CommerceSandboxOrder.created_at.desc()).limit(min(max(limit, 1), 100))
            if not is_admin_scope:
                stmt = stmt.where(CommerceSandboxOrder.owner_id == owner_id)
            rows = (await ps.execute(stmt)).scalars().all()
        items = [await self._build_order_payload(row) for row in rows]
        if status_filter == "anomaly":
            items = [i for i in items if i["anomaly_code"] is not None]
        elif status_filter:
            items = [i for i in items if i["order_status"] == status_filter]
        return {"items": items, "total": len(items)}

    async def pay_order(self, order_id: str, owner_id: str, is_admin: bool) -> dict[str, Any]:
        row = await self._get_sandbox_row(order_id, owner_id, is_admin)
        detail = await self._build_order_payload(row)
        if not detail["capabilities"]["can_pay"]:
            raise PlatformError("INVALID_ORDER_STATE", "当前订单状态不支持模拟支付。", 409)
        now_dt = datetime.now().replace(microsecond=0)
        nodes = list(row.nodes_json or [])
        nodes.append({
            "stage": 0,
            "title": "已完成模拟支付",
            "location": row.destination_city,
            "detail": "沙箱模拟支付成功，订单已流转至待发货。",
            "time": _now_str(),
            "anomaly": False,
        })
        async with self.customer_sessions() as cs, cs.begin():
            await cs.execute(
                text("UPDATE order_info SET order_status = '待发货', payment_time = :pt WHERE order_id = :oid"),
                {"pt": now_dt, "oid": order_id},
            )
        async with self.platform_sessions() as ps, ps.begin():
            target = await ps.get(CommerceSandboxOrder, order_id)
            if target:
                target.nodes_json = nodes
                target.updated_at = utc_now_naive()
        return await self.get_order_detail(order_id, owner_id, is_admin=True)

    async def cancel_order(self, order_id: str, owner_id: str, is_admin: bool) -> dict[str, Any]:
        row = await self._get_sandbox_row(order_id, owner_id, is_admin)
        detail = await self._build_order_payload(row)
        if not detail["capabilities"]["can_cancel"]:
            raise PlatformError("INVALID_ORDER_STATE", "已发货或已完结的订单不可取消。", 409)
        nodes = list(row.nodes_json or [])
        nodes.append({
            "stage": row.stage_index,
            "title": "沙箱订单已取消",
            "location": row.destination_city,
            "detail": "演示库存已回补。",
            "time": _now_str(),
            "anomaly": False,
        })
        async with self.customer_sessions() as cs, cs.begin():
            await cs.execute(text("UPDATE order_info SET order_status = '已取消' WHERE order_id = :oid"), {"oid": order_id})
            od_rows = (
                await cs.execute(text("SELECT sku_id, sku_count FROM order_detail WHERE order_id = :oid"), {"oid": order_id})
            ).mappings().all()
            for od in od_rows:
                await cs.execute(
                    text("UPDATE sku_info SET sku_count = sku_count + :qty WHERE sku_id = :sid"),
                    {"qty": int(od["sku_count"]), "sid": od["sku_id"]},
                )
        async with self.platform_sessions() as ps, ps.begin():
            target = await ps.get(CommerceSandboxOrder, order_id)
            if target:
                target.nodes_json = nodes
                target.updated_at = utc_now_naive()
        return await self.get_order_detail(order_id, owner_id, is_admin=True)

    async def advance_logistics(self, order_id: str, owner_id: str, is_admin: bool, carrier_name: str | None = None) -> dict[str, Any]:
        row = await self._get_sandbox_row(order_id, owner_id, is_admin)
        detail = await self._build_order_payload(row)
        if not detail["capabilities"]["can_advance"]:
            raise PlatformError("INVALID_ORDER_STATE", "当前订单状态无法推进物流。", 409)
        next_stage = min(row.stage_index + 1, 4)
        now_dt = datetime.now().replace(microsecond=0)
        nodes = list(row.nodes_json or [])
        carrier = carrier_name or row.carrier_name or DEFAULT_CARRIER
        logistics_id = row.logistics_id
        anomaly_code = row.anomaly_code
        anomaly_note = row.anomaly_note

        if next_stage == 1:
            logistics_id = logistics_id or _new_id("SIMEXP")
            nodes.append({
                "stage": 1,
                "title": f"{carrier} 已揽收",
                "location": "广东省深圳市",
                "detail": f"华南智能分拨中心完成沙箱模拟揽收，运单号 {logistics_id}。",
                "time": _now_str(),
                "anomaly": False,
            })
            async with self.customer_sessions() as cs, cs.begin():
                valid_carrier = await cs.scalar(
                    text("SELECT company_name FROM logistics_company WHERE company_name = :c"),
                    {"c": carrier},
                )
                if not valid_carrier:
                    carrier = DEFAULT_CARRIER
                await cs.execute(
                    text(
                        "INSERT IGNORE INTO logistics (logistics_id, create_time, delivered_time, logistics_tracking, logistics_category) "
                        "VALUES (:lid, :ct, NULL, :tr, NULL)"
                    ),
                    {"lid": logistics_id, "ct": now_dt, "tr": _format_tracking(nodes)},
                )
                await cs.execute(
                    text("INSERT IGNORE INTO order_logistics (order_id, logistics_id) VALUES (:oid, :lid)"),
                    {"oid": order_id, "lid": logistics_id},
                )
                await cs.execute(
                    text("UPDATE order_info SET order_status = '已发货' WHERE order_id = :oid"),
                    {"oid": order_id},
                )
        elif next_stage == 2:
            nodes.append({
                "stage": 2,
                "title": "干线中转",
                "location": "湖北省武汉市",
                "detail": f"华中枢纽转运中心干线发车，预计发往 {row.destination_city}。",
                "time": _now_str(),
                "anomaly": False,
            })
            async with self.customer_sessions() as cs, cs.begin():
                if logistics_id:
                    await cs.execute(
                        text("UPDATE logistics SET logistics_tracking = :tr WHERE logistics_id = :lid"),
                        {"tr": _format_tracking(nodes), "lid": logistics_id},
                    )
        elif next_stage == 3:
            nodes.append({
                "stage": 3,
                "title": "派送中",
                "location": row.destination_city,
                "detail": f"{row.destination_city} 营业部快递员正在派件，请保持电话畅通。",
                "time": _now_str(),
                "anomaly": False,
            })
            anomaly_code = None
            anomaly_note = None
            async with self.customer_sessions() as cs, cs.begin():
                if logistics_id:
                    await cs.execute(
                        text("UPDATE logistics SET logistics_tracking = :tr WHERE logistics_id = :lid"),
                        {"tr": _format_tracking(nodes), "lid": logistics_id},
                    )
        else:
            nodes.append({
                "stage": 4,
                "title": "已签收",
                "location": row.destination_city,
                "detail": "沙箱模拟签收完成，可进入工作台核对售后资格或提交模拟售后。",
                "time": _now_str(),
                "anomaly": False,
            })
            anomaly_code = None
            anomaly_note = None
            async with self.customer_sessions() as cs, cs.begin():
                if logistics_id:
                    await cs.execute(
                        text("UPDATE logistics SET delivered_time = :dt, logistics_tracking = :tr WHERE logistics_id = :lid"),
                        {"dt": now_dt, "tr": _format_tracking(nodes), "lid": logistics_id},
                    )
                await cs.execute(
                    text("UPDATE order_info SET order_status = '已签收', delivered_time = :dt WHERE order_id = :oid"),
                    {"dt": now_dt, "oid": order_id},
                )

        async with self.platform_sessions() as ps, ps.begin():
            target = await ps.get(CommerceSandboxOrder, order_id)
            if target:
                target.carrier_name = carrier
                target.logistics_id = logistics_id
                target.stage_index = next_stage
                target.anomaly_code = anomaly_code
                target.anomaly_note = anomaly_note
                target.nodes_json = nodes
                target.updated_at = utc_now_naive()
        return await self.get_order_detail(order_id, owner_id, is_admin=True)

    async def toggle_anomaly(self, order_id: str, owner_id: str, is_admin: bool, enabled: bool, reason: str | None = None) -> dict[str, Any]:
        row = await self._get_sandbox_row(order_id, owner_id, is_admin)
        detail = await self._build_order_payload(row)
        if not detail["capabilities"]["can_toggle_anomaly"]:
            raise PlatformError("INVALID_ORDER_STATE", "仅运输中（已揽收/中转/派送中）订单可模拟物流异常。", 409)
        nodes = list(row.nodes_json or [])
        if enabled:
            note = (reason or "受极端天气与干线枢纽分拣高峰影响，预计延迟 12-24 小时").strip()[:160]
            anomaly_code = "transit_delay"
            anomaly_note = note
            nodes.append({
                "stage": row.stage_index,
                "title": "干线中转滞留异常",
                "location": "湖北省武汉市" if row.stage_index == 2 else row.destination_city,
                "detail": note,
                "time": _now_str(),
                "anomaly": True,
            })
        else:
            anomaly_code = None
            anomaly_note = None
            nodes.append({
                "stage": row.stage_index,
                "title": "物流异常已解除",
                "location": row.destination_city,
                "detail": "包裹已重新排班发车，恢复正常时效。",
                "time": _now_str(),
                "anomaly": False,
            })
        if row.logistics_id:
            async with self.customer_sessions() as cs, cs.begin():
                await cs.execute(
                    text("UPDATE logistics SET logistics_tracking = :tr WHERE logistics_id = :lid"),
                    {"tr": _format_tracking(nodes), "lid": row.logistics_id},
                )
        async with self.platform_sessions() as ps, ps.begin():
            target = await ps.get(CommerceSandboxOrder, order_id)
            if target:
                target.anomaly_code = anomaly_code
                target.anomaly_note = anomaly_note
                target.nodes_json = nodes
                target.updated_at = utc_now_naive()
        return await self.get_order_detail(order_id, owner_id, is_admin=True)

    async def confirm_receipt(self, order_id: str, owner_id: str, is_admin: bool) -> dict[str, Any]:
        row = await self._get_sandbox_row(order_id, owner_id, is_admin)
        detail = await self._build_order_payload(row)
        if not detail["capabilities"]["can_confirm_receipt"]:
            raise PlatformError("INVALID_ORDER_STATE", "当前订单状态不可确认签收或完成。", 409)
        now_dt = datetime.now().replace(microsecond=0)
        nodes = list(row.nodes_json or [])
        if detail["order_status"] == "已发货":
            nodes.append({
                "stage": 4,
                "title": "已确认签收",
                "location": row.destination_city,
                "detail": "用户手动确认收货（沙箱模拟）。",
                "time": _now_str(),
                "anomaly": False,
            })
            async with self.customer_sessions() as cs, cs.begin():
                if row.logistics_id:
                    await cs.execute(
                        text("UPDATE logistics SET delivered_time = :dt, logistics_tracking = :tr WHERE logistics_id = :lid"),
                        {"dt": now_dt, "tr": _format_tracking(nodes), "lid": row.logistics_id},
                    )
                await cs.execute(
                    text("UPDATE order_info SET order_status = '已签收', delivered_time = :dt WHERE order_id = :oid"),
                    {"dt": now_dt, "oid": order_id},
                )
            async with self.platform_sessions() as ps, ps.begin():
                target = await ps.get(CommerceSandboxOrder, order_id)
                if target:
                    target.stage_index = 4
                    target.anomaly_code = None
                    target.anomaly_note = None
                    target.nodes_json = nodes
                    target.updated_at = utc_now_naive()
        else:
            nodes.append({
                "stage": 4,
                "title": "订单已完成",
                "location": row.destination_city,
                "detail": "交易闭环已确认完结。",
                "time": _now_str(),
                "anomaly": False,
            })
            async with self.customer_sessions() as cs, cs.begin():
                await cs.execute(
                    text("UPDATE order_info SET order_status = '已完成', complete_time = :ct WHERE order_id = :oid"),
                    {"ct": now_dt, "oid": order_id},
                )
            async with self.platform_sessions() as ps, ps.begin():
                target = await ps.get(CommerceSandboxOrder, order_id)
                if target:
                    target.nodes_json = nodes
                    target.updated_at = utc_now_naive()
        return await self.get_order_detail(order_id, owner_id, is_admin=True)

    async def create_postsale(self, order_id: str, owner_id: str, is_admin: bool, payload: CreatePostsaleRequest) -> dict[str, Any]:
        row = await self._get_sandbox_row(order_id, owner_id, is_admin)
        detail = await self._build_order_payload(row)
        if not detail["capabilities"]["can_apply_postsale"]:
            raise PlatformError("INVALID_ORDER_STATE", "仅已签收且无进行中售后的订单可发起模拟售后。", 409)
        now_dt = datetime.now().replace(microsecond=0)
        postsale_id = _new_id("SIMPS")
        async with self.customer_sessions() as cs, cs.begin():
            oi = (
                await cs.execute(text("SELECT receive_id FROM order_info WHERE order_id = :oid"), {"oid": order_id})
            ).mappings().first()
            if payload.order_detail_id:
                od = (
                    await cs.execute(
                        text("SELECT order_detail_id, final_amount FROM order_detail WHERE order_id = :oid AND order_detail_id = :did"),
                        {"oid": order_id, "did": payload.order_detail_id},
                    )
                ).mappings().first()
            else:
                od = (
                    await cs.execute(
                        text("SELECT order_detail_id, final_amount FROM order_detail WHERE order_id = :oid ORDER BY order_detail_id LIMIT 1"),
                        {"oid": order_id},
                    )
                ).mappings().first()
            if not oi or not od:
                raise PlatformError("ORDER_NOT_FOUND", "未找到对应的订单明细行。", 404)
            refund_amt = Decimal(str(od["final_amount"])) if payload.postsale_type in {"退款", "退货"} else Decimal("0.00")
            await cs.execute(
                text(
                    "INSERT INTO postsale "
                    "(postsale_id, create_time, complete_time, order_detail_id, refund_amount, postsale_type, postsale_reason, postsale_status, receive_id) "
                    "VALUES (:pid, :ct, NULL, :did, :amt, :ptype, :reason, '审核中', :rid)"
                ),
                {
                    "pid": postsale_id,
                    "ct": now_dt,
                    "did": od["order_detail_id"],
                    "amt": refund_amt,
                    "ptype": payload.postsale_type,
                    "reason": payload.reason.strip()[:240],
                    "rid": oi["receive_id"],
                },
            )
            await cs.execute(text("UPDATE order_info SET order_status = '售后中' WHERE order_id = :oid"), {"oid": order_id})

        nodes = list(row.nodes_json or [])
        nodes.append({
            "stage": row.stage_index,
            "title": f"已提交模拟{payload.postsale_type}申请",
            "location": row.destination_city,
            "detail": f"售后单 {postsale_id}：{payload.reason.strip()}",
            "time": _now_str(),
            "anomaly": False,
        })
        async with self.platform_sessions() as ps, ps.begin():
            target = await ps.get(CommerceSandboxOrder, order_id)
            if target:
                target.nodes_json = nodes
                target.updated_at = utc_now_naive()
        return await self.get_order_detail(order_id, owner_id, is_admin=True)

    async def review_postsale(self, postsale_id: str, action: str, note: str | None = None) -> dict[str, Any]:
        if not postsale_id.startswith("SIMPS-"):
            raise PlatformError("SANDBOX_ONLY", "仅允许审核沙箱演示售后单（SIMPS- 前缀）。", 403)
        now_dt = datetime.now().replace(microsecond=0)
        async with self.customer_sessions() as cs, cs.begin():
            ps_row = (
                await cs.execute(
                    text(
                        "SELECT p.postsale_id, p.postsale_type, p.postsale_status, d.order_id "
                        "FROM postsale p JOIN order_detail d ON d.order_detail_id = p.order_detail_id "
                        "WHERE p.postsale_id = :pid"
                    ),
                    {"pid": postsale_id},
                )
            ).mappings().first()
            if not ps_row:
                raise PlatformError("POSTSALE_NOT_FOUND", "未找到该售后单。", 404)
            order_id = ps_row["order_id"]
            ptype = ps_row["postsale_type"]
            if action == "approve":
                next_status = {"退款": "退款中", "退货": "退货中", "换货": "换退货"}.get(ptype, "退款中")
                await cs.execute(
                    text("UPDATE postsale SET postsale_status = :st WHERE postsale_id = :pid"),
                    {"st": next_status, "pid": postsale_id},
                )
                if ptype in {"退货", "换货"}:
                    ret_id = _new_id("SIMRET")
                    lcat = "退货" if ptype == "退货" else "换货退货"
                    await cs.execute(
                        text(
                            "INSERT IGNORE INTO logistics (logistics_id, create_time, delivered_time, logistics_tracking, logistics_category) "
                            "VALUES (:lid, :ct, NULL, :tr, :lcat)"
                        ),
                        {"lid": ret_id, "ct": now_dt, "tr": f"[{_now_str()}] 已生成逆向{lcat}运单 {ret_id}（沙箱模拟）", "lcat": lcat},
                    )
                    await cs.execute(
                        text("INSERT IGNORE INTO postsale_logistics (postsale_id, logistics_id) VALUES (:pid, :lid)"),
                        {"pid": postsale_id, "lid": ret_id},
                    )
            elif action == "reject":
                await cs.execute(
                    text("UPDATE postsale SET postsale_status = '审核未通过', complete_time = :ct WHERE postsale_id = :pid"),
                    {"ct": now_dt, "pid": postsale_id},
                )
                await cs.execute(text("UPDATE order_info SET order_status = '已签收' WHERE order_id = :oid"), {"oid": order_id})
            else:
                final_status = {"退款": "已退款", "退货": "已退货", "换货": "已换货"}.get(ptype, "已退款")
                await cs.execute(
                    text("UPDATE postsale SET postsale_status = :st, complete_time = :ct WHERE postsale_id = :pid"),
                    {"st": final_status, "ct": now_dt, "pid": postsale_id},
                )
                await cs.execute(
                    text("UPDATE order_info SET order_status = '已完成', complete_time = :ct WHERE order_id = :oid"),
                    {"ct": now_dt, "oid": order_id},
                )
                await cs.execute(
                    text(
                        "UPDATE logistics l JOIN postsale_logistics pl ON pl.logistics_id = l.logistics_id "
                        "SET l.delivered_time = :dt WHERE pl.postsale_id = :pid AND l.delivered_time IS NULL"
                    ),
                    {"dt": now_dt, "pid": postsale_id},
                )
        return await self.get_order_detail(order_id, "admin", is_admin=True)

    async def cleanup_sandbox_orders(self) -> dict[str, int]:
        self._require_ready()
        deleted_orders = 0
        async with self.customer_sessions() as cs, cs.begin():
            await cs.execute(text("DELETE FROM postsale_logistics WHERE postsale_id LIKE 'SIMPS-%' OR logistics_id LIKE 'SIMRET-%'"))
            await cs.execute(text("DELETE FROM postsale WHERE postsale_id LIKE 'SIMPS-%'"))
            await cs.execute(text("DELETE FROM order_logistics WHERE order_id LIKE 'SIM-%'"))
            await cs.execute(text("DELETE FROM logistics WHERE logistics_id LIKE 'SIMEXP-%' OR logistics_id LIKE 'SIMRET-%'"))
            await cs.execute(text("DELETE FROM order_detail WHERE order_id LIKE 'SIM-%'"))
            res = await cs.execute(text("DELETE FROM order_info WHERE order_id LIKE 'SIM-%'"))
            deleted_orders = int(res.rowcount or 0)
        async with self.platform_sessions() as ps, ps.begin():
            res2 = await ps.execute(delete(CommerceSandboxOrder).where(CommerceSandboxOrder.order_id.like("SIM-%")))
            deleted_sandbox = int(res2.rowcount or 0)
        return {"deleted_orders": max(deleted_orders, deleted_sandbox)}
