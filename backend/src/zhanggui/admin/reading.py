import base64
import hashlib
import json
import re
from datetime import datetime
from typing import Generic, TypeVar

from pydantic import BaseModel, ConfigDict, Field
from sqlalchemy import bindparam, select, text

from zhanggui.catalog.models import Product, Sku
from zhanggui.core.errors import PlatformError


class ReadRecord(BaseModel):
    model_config = ConfigDict(extra="forbid")


class ExpressRecord(ReadRecord):
    order_id: str
    logistics_id: str
    create_time: datetime
    delivered_time: datetime | None
    logistics_category: str | None


class CustomerRecord(ReadRecord):
    customer_reference: str


class ProductRecord(ReadRecord):
    sku_id: str
    name: str
    brand: str
    model_code: str
    catalog_version: int


class OrderLineRecord(ReadRecord):
    order_id: str
    order_detail_id: str
    sku_name: str
    sku_count: int
    order_status: str
    create_time: datetime
    logistics_count: int
    signed_count: int


Record = TypeVar("Record", bound=ReadRecord)


class ReadPage(BaseModel, Generic[Record]):
    model_config = ConfigDict(extra="forbid")
    items: list[Record] = Field(max_length=100)
    next_cursor: str | None = Field(max_length=1024)


def scope_key(kind, owner, exact, limit, grants=()):
    return hashlib.sha256(json.dumps([kind, owner, exact, limit, sorted(grants)], ensure_ascii=False).encode()).hexdigest()


def decode_cursor(cursor, scope, width):
    if cursor is None:
        return None
    try:
        if not re.fullmatch(r"[A-Za-z0-9_-]{1,1024}", cursor):
            raise ValueError
        payload = json.loads(base64.urlsafe_b64decode(cursor + "=" * (-len(cursor) % 4)))
        if not isinstance(payload, list) or len(payload) != 2 or payload[0] != scope:
            raise ValueError
        keys = payload[1]
        if not isinstance(keys, list) or len(keys) != width or any(not isinstance(key, str) or not 1 <= len(key) <= 64 for key in keys):
            raise ValueError
        return keys
    except (ValueError, TypeError, UnicodeError):
        raise PlatformError("READ_CURSOR_INVALID", "分页条件已变化或游标无效，请返回第一页。", 422) from None


def page(rows, keys, scope, limit, render):
    selected = rows[:limit]
    cursor = base64.urlsafe_b64encode(json.dumps([scope, keys(selected[-1])], separators=(",", ":")).encode()).decode().rstrip("=") if len(rows) > limit else None
    return {"items": [render(row) for row in selected], "next_cursor": cursor}


async def express_page(session, owner, exact, cursor, limit):
    scope = scope_key("express", owner, exact, limit)
    after = decode_cursor(cursor, scope, 2)
    clauses = ["ol.order_id = :exact"] if exact else []
    if after:
        clauses.append("(ol.order_id > :order_id OR (ol.order_id = :order_id AND ol.logistics_id > :logistics_id))")
    statement = """SELECT ol.order_id, ol.logistics_id, l.create_time, l.delivered_time, l.logistics_category
        FROM order_logistics ol JOIN logistics l ON l.logistics_id = ol.logistics_id"""
    statement += (" WHERE " + " AND ".join(clauses)) if clauses else ""
    statement += " ORDER BY ol.order_id, ol.logistics_id LIMIT :take"
    rows = list((await session.execute(text(statement), {"exact": exact, "order_id": after[0] if after else None,
        "logistics_id": after[1] if after else None, "take": limit + 1})).mappings())
    return page(rows, lambda row: [row["order_id"], row["logistics_id"]], scope, limit, dict)


async def customers_page(session, owner, exact, cursor, limit):
    scope = scope_key("customers", owner, exact, limit)
    after = decode_cursor(cursor, scope, 1)
    clauses = (["user_id = :exact"] if exact else []) + (["user_id > :after"] if after else [])
    statement = "SELECT user_id FROM user_info" + (" WHERE " + " AND ".join(clauses) if clauses else "") + " ORDER BY user_id LIMIT :take"
    rows = list((await session.execute(text(statement), {"exact": exact, "after": after[0] if after else None, "take": limit + 1})).mappings())
    return page(rows, lambda row: [row["user_id"]], scope, limit, lambda row: {
        "customer_reference": hashlib.sha256((owner + ":" + row["user_id"]).encode()).hexdigest()})


async def products_page(session, owner, exact, cursor, limit):
    scope = scope_key("products", owner, exact, limit)
    after = decode_cursor(cursor, scope, 1)
    statement = select(Sku, Product).join(Product, Sku.product_id == Product.id).order_by(Sku.id).limit(limit + 1)
    if exact:
        statement = statement.where(Sku.id == exact)
    if after:
        statement = statement.where(Sku.id > after[0])
    rows = list((await session.execute(statement)).all())
    return page(rows, lambda row: [row[0].id], scope, limit, lambda row: {
        "sku_id": row[0].id, "name": row[1].name, "brand": row[1].brand,
        "model_code": row[0].model_code, "catalog_version": row[0].catalog_version})


async def personal_orders_page(session, owner, customer_ids, exact, cursor, limit):
    scope = scope_key("my-orders", owner, exact, limit, customer_ids)
    after = decode_cursor(cursor, scope, 2)
    if not customer_ids:
        return {"items": [], "next_cursor": None}
    clauses = ["o.user_id IN :customers"] + (["o.order_id = :exact"] if exact else [])
    if after:
        clauses.append("(o.order_id > :after_order OR (o.order_id = :after_order AND d.order_detail_id > :after_line))")
    statement = text("""SELECT d.order_detail_id, d.order_id, d.sku_name, d.sku_count, o.order_status,
        o.create_time, (SELECT COUNT(*) FROM order_logistics ol WHERE ol.order_id = o.order_id) AS logistics_count,
        (SELECT COUNT(*) FROM order_logistics ol JOIN logistics l ON l.logistics_id = ol.logistics_id
            WHERE ol.order_id = o.order_id AND l.delivered_time IS NOT NULL) AS signed_count
        FROM order_detail d JOIN order_info o ON o.order_id = d.order_id WHERE """ + " AND ".join(clauses)
        + " ORDER BY o.order_id, d.order_detail_id LIMIT :take").bindparams(bindparam("customers", expanding=True))
    rows = list((await session.execute(statement, {"customers": customer_ids, "exact": exact,
        "after_order": after[0] if after else None, "after_line": after[1] if after else None, "take": limit + 1})).mappings())
    return page(rows, lambda row: [row["order_id"], row["order_detail_id"]], scope, limit, dict)
