"""Seed an isolated synthetic acceptance dataset without touching existing rows."""
from __future__ import annotations

import argparse
import asyncio
import hashlib
import json
from datetime import datetime, timedelta
from decimal import Decimal
from pathlib import Path

from sqlalchemy import text
from sqlalchemy.engine import URL, make_url
from sqlalchemy.ext.asyncio import AsyncEngine, create_async_engine

from zhanggui.auth.security import hash_password
from zhanggui.core.config import load_settings


BATCH_ID = "acceptance-seed-20261222-v1"
FINGERPRINT = hashlib.sha256(BATCH_ID.encode()).hexdigest()
CREATED_AT = datetime(2026, 12, 22, 12, 0, 0)
BUYERS = (
    ("acc_buyer_ent", "ACC-CUST-ENT", "高频采购验收用户", "铂金"),
    ("acc_buyer_vip", "ACC-CUST-VIP", "售后投诉验收用户", "黄金"),
    ("acc_buyer_std", "ACC-CUST-STD", "家庭用户验收用户", "白银"),
    ("acc_buyer_new", "ACC-CUST-NEW", "新用户验收用户", "青铜"),
)
MANAGERS = (
    ("acc_platform_admin", "platform_admin"),
    ("acc_catalog_admin", "catalog_admin"),
    ("acc_knowledge_admin", "knowledge_admin"),
    ("acc_ops_reader", "operations_reader"),
    ("acc_auditor", "auditor"),
)
ALL_USERS = tuple(username for username, *_ in BUYERS) + tuple(username for username, _ in MANAGERS)
ADDED_CATEGORIES = ("路由器", "笔记本电脑", "显示器", "运动户外")
REGION_ROWS = (
    {"region_id": "ACC20261222-R01", "province": "上海市", "region_name": "华东", "country": "中国"},
    {"region_id": "ACC20261222-R02", "province": "广东省", "region_name": "华南", "country": "中国"},
    {"region_id": "ACC20261222-R03", "province": "北京市", "region_name": "华北", "country": "中国"},
    {"region_id": "ACC20261222-R04", "province": "四川省", "region_name": "西南", "country": "中国"},
    {"region_id": "ACC20261222-R05", "province": "陕西省", "region_name": "西北", "country": "中国"},
)


def load_credentials(path: Path) -> dict[str, str]:
    value = json.loads(path.read_text(encoding="utf-8"))
    if set(value) != set(ALL_USERS):
        raise ValueError("credentials file must contain exactly the nine acceptance usernames")
    for username, password in value.items():
        if not isinstance(password, str) or not 12 <= len(password) <= 128:
            raise ValueError(f"invalid password length for {username}")
    return value


def writer_engine(settings, database: str, server_env: Path) -> AsyncEngine:
    values: dict[str, str] = {}
    for line in server_env.read_text(encoding="utf-8").splitlines():
        if "=" in line and not line.lstrip().startswith("#"):
            key, value = line.split("=", 1)
            values[key] = value.strip().strip("'")
    password = values.get("MYSQL_ROOT_PASSWORD")
    if not password:
        raise ValueError("MYSQL_ROOT_PASSWORD is missing from the temporary server env file")
    base = make_url(settings.customer_dsn)
    url = URL.create(
        "mysql+asyncmy", username="root", password=password,
        host=base.host, port=base.port, database=database,
        query={"allow_public_key_retrieval": "true"},
    )
    return create_async_engine(url, pool_pre_ping=True, pool_recycle=1800)


async def ensure_batch(connection) -> bool:
    await connection.execute(text("""
        CREATE TABLE IF NOT EXISTS acceptance_seed_batches (
            batch_id VARCHAR(128) PRIMARY KEY,
            fingerprint CHAR(64) NOT NULL,
            applied_at DATETIME NOT NULL
        ) ENGINE=InnoDB
    """))
    await connection.execute(text("""
        CREATE TABLE IF NOT EXISTS acceptance_seed_rows (
            batch_id VARCHAR(128) NOT NULL,
            table_name VARCHAR(64) NOT NULL,
            row_key VARCHAR(255) NOT NULL,
            PRIMARY KEY (batch_id, table_name, row_key)
        ) ENGINE=InnoDB
    """))
    row = (await connection.execute(text(
        "SELECT fingerprint FROM acceptance_seed_batches WHERE batch_id=:batch_id"
    ), {"batch_id": BATCH_ID})).first()
    if row and row[0] != FINGERPRINT:
        raise RuntimeError("acceptance batch exists with a different fingerprint")
    return row is not None


async def mark_rows(connection, table_name: str, keys: list[str]) -> None:
    if not keys:
        return
    await connection.execute(
        text("INSERT IGNORE INTO acceptance_seed_rows(batch_id,table_name,row_key) VALUES (:batch_id,:table_name,:row_key)"),
        [{"batch_id": BATCH_ID, "table_name": table_name, "row_key": key} for key in keys],
    )


async def finish_batch(connection) -> None:
    await connection.execute(text(
        "INSERT INTO acceptance_seed_batches(batch_id,fingerprint,applied_at) VALUES (:batch_id,:fingerprint,:applied_at)"
    ), {"batch_id": BATCH_ID, "fingerprint": FINGERPRINT, "applied_at": CREATED_AT})


async def load_catalog(platform: AsyncEngine) -> list[dict]:
    async with platform.connect() as connection:
        rows = [dict(row) for row in (await connection.execute(text("""
            SELECT s.id AS catalog_sku_id, p.name, p.brand, c.name AS category,
                   s.model_code,
                   EXISTS(
                     SELECT 1 FROM catalog_document_links l
                     JOIN knowledge_ingest_documents d ON d.id=l.document_id
                     WHERE l.sku_id=s.id AND l.confirmed=1
                       AND l.revision_id=d.published_revision_id
                   ) AS confirmed_document
            FROM catalog_skus s
            JOIN catalog_products p ON p.id=s.product_id
            JOIN catalog_categories c ON c.id=p.category_id
            ORDER BY c.name, s.id
        """))).mappings()]
    by_category: dict[str, list[dict]] = {}
    for row in rows:
        by_category.setdefault(row["category"], []).append(row)
    selected: list[dict] = []
    for category in sorted(by_category):
        candidates = sorted(by_category[category], key=lambda row: (not row["confirmed_document"], row["catalog_sku_id"]))
        selected.append(candidates[0])
    selected_ids = {row["catalog_sku_id"] for row in selected}
    rest = sorted(
        (row for row in rows if row["catalog_sku_id"] not in selected_ids and row["confirmed_document"]),
        key=lambda row: (row["category"], row["catalog_sku_id"]),
    )
    selected.extend(rest[: 100 - len(selected)])
    if len(selected) != 100 or len({row["category"] for row in selected}) != 11:
        raise RuntimeError("current catalog cannot provide 100 SKUs across all 11 categories")
    for index, row in enumerate(selected, 1):
        row["legacy_sku_id"] = f"ACC20261222-SKU-{index:03d}"
        row["price"] = Decimal(str(99 + (index % 17) * 37 + (index % 5) * 0.5)).quantize(Decimal("0.01"))
        row["sku_name"] = f"{row['brand']} {row['name']} {row['model_code']}"
    return selected


def build_business_rows(skus: list[dict]) -> dict[str, list[dict]]:
    sku_by_index = {index: row for index, row in enumerate(skus)}
    category_representatives: dict[str, dict] = {}
    for row in skus:
        category_representatives.setdefault(row["category"], row)
    categories = sorted(category_representatives)
    region_cycle = tuple(row["region_id"] for row in REGION_ROWS)
    user_plan = (("ACC-CUST-ENT", 80), ("ACC-CUST-VIP", 60), ("ACC-CUST-STD", 40))
    addresses = {
        "ACC-CUST-ENT": ("陕西省", "咸阳市", "三原县", "验收演示路1号"),
        "ACC-CUST-VIP": ("广东省", "东莞市", "东坑镇", "验收演示路2号"),
        "ACC-CUST-STD": ("浙江省", "丽水市", "云和县", "验收演示路3号"),
        "ACC-CUST-NEW": ("上海", "上海市", "\u5609\u5b9a\u533a", "验收演示路4号"),
    }
    rows = {key: [] for key in ("users", "receives", "orders", "details", "logistics", "order_logistics", "postsales", "postsale_logistics", "complaints", "complaint_dict", "sku_info")}
    rows["users"] = [{"user_id": customer_id} for _, customer_id, _, _ in BUYERS]
    for index, (_, customer_id, _, _) in enumerate(BUYERS, 1):
        province, city, district, street = addresses[customer_id]
        rows["receives"].append({
            "receive_id": f"RCV-ACC-20261222-{index:02d}", "user_id": customer_id,
            "receiver_name": f"验收用户{index}", "receiver_phone": f"1390000{index:04d}",
            "receive_province": province, "receive_city": city,
            "receive_district": district, "receive_street_address": street,
        })
    rows["sku_info"] = [{
        "sku_id": row["legacy_sku_id"], "sku_name": row["sku_name"],
        "sku_price": row["price"], "sku_category": row["category"], "sku_count": 999,
    } for row in skus]
    base = datetime(2026, 6, 1, 10, 0, 0)
    order_index = 0
    order_lines: list[dict] = []
    for customer_id, count in user_plan:
        for local_index in range(count):
            order_index += 1
            created = base + timedelta(days=round((order_index - 1) * 204 / 179), hours=local_index % 8)
            if local_index >= count - 3:
                status = "已签收"
            elif local_index % 17 == 0:
                status = "已取消"
            elif local_index % 11 == 0:
                status = "待支付"
            elif local_index % 13 == 0:
                status = "待发货"
            elif local_index % 7 == 0:
                status = "售后中"
            elif local_index % 3 == 0:
                status = "已发货"
            else:
                status = "已签收"
            if created.date() >= datetime(2026, 12, 21).date() and status in {"已签收", "售后中"}:
                status = "已发货"
            order_id = f"ORD-ACC-20261222-{order_index:04d}"
            receive_id = next(row["receive_id"] for row in rows["receives"] if row["user_id"] == customer_id)
            payment = None if status in {"待支付", "已取消"} else created + timedelta(hours=1)
            delivered = created + timedelta(days=2, hours=2) if status in {"已签收", "售后中"} else None
            complete = delivered + timedelta(hours=6) if delivered and status == "已签收" else None
            rows["orders"].append({
                "order_id": order_id, "create_time": created, "payment_time": payment,
                "delivered_time": delivered, "complete_time": complete,
                "user_id": customer_id, "receive_id": receive_id, "order_status": status,
            })
            order_total = Decimal("0")
            order_category = categories[(order_index - 1) % len(categories)]
            category_skus = [sku for sku in skus if sku["category"] == order_category]
            for line_index in range(3):
                sku = category_skus[(order_index * 3 + line_index) % len(category_skus)]
                quantity = 1 + ((order_index + line_index) % 3)
                total = (sku["price"] * quantity).quantize(Decimal("0.01"))
                discount = Decimal("10.00") if line_index == 0 and order_index % 4 == 0 else Decimal("0.00")
                final = total - discount
                detail = {
                    "order_detail_id": f"OD-ACC-20261222-{order_index:04d}-{line_index + 1}",
                    "order_id": order_id, "sku_id": sku["legacy_sku_id"], "sku_name": sku["sku_name"],
                    "sku_count": quantity, "total_amount": total, "discount_amount": discount, "final_amount": final,
                }
                rows["details"].append(detail)
                order_lines.append((detail, created, delivered, status, customer_id, receive_id))
                order_total += final
    normal_shipments: dict[str, str] = {}
    for order, created, delivered, status, customer_id, _ in order_lines[::3]:
        if status in {"待支付", "已取消", "待发货"}:
            continue
        logistics_id = f"EXP-ACC-20261222-{len(normal_shipments) + 1:04d}"
        delayed = len(normal_shipments) % 9 == 0
        rows["logistics"].append({
            "logistics_id": logistics_id, "create_time": created + timedelta(hours=2),
            "delivered_time": delivered, "logistics_tracking":
                ("验收演示：运输中，节点延迟待处理" if delayed else "验收演示：已揽收→转运→派送"),
            "logistics_category": None,
        })
        rows["order_logistics"].append({"order_id": order["order_id"], "logistics_id": logistics_id})
        normal_shipments[order["order_id"]] = logistics_id
    postsale_statuses = ("审核中", "退款中", "退货中", "换退货", "换发货", "审核未通过", "已退款", "已退货")
    selected_lines = []
    for customer_id in ("ACC-CUST-ENT", "ACC-CUST-VIP", "ACC-CUST-STD"):
        eligible_lines = [item for item in order_lines if item[4] == customer_id and item[2] is not None and item[3] not in {"已取消", "待支付"}]
        overdue_lines = [item for item in eligible_lines if item[2].date() < datetime(2026, 12, 7).date()]
        in_window_lines = [item for item in eligible_lines if item[2].date() >= datetime(2026, 12, 7).date()]
        selected_lines.extend(overdue_lines[:6])
        if customer_id == "ACC-CUST-STD":
            selected_lines.extend(in_window_lines[-6:])
    for index, (detail, created, delivered, status, customer_id, receive_id) in enumerate(selected_lines, 1):
        postsale_status = postsale_statuses[(index - 1) % len(postsale_statuses)]
        postsale_type = ("退款", "退货", "换货")[index % 3]
        post_id = f"PS-ACC-20261222-{index:03d}"
        post_created = (delivered or created) + timedelta(days=1)
        rows["postsales"].append({
            "postsale_id": post_id, "create_time": post_created,
            "complete_time": post_created + timedelta(days=2) if postsale_status in {"已退款", "已退货"} else None,
            "order_detail_id": detail["order_detail_id"], "refund_amount": detail["final_amount"] if postsale_type == "退款" else Decimal("0.00"),
            "postsale_type": postsale_type, "postsale_reason": "验收演示：维修检测/外观破损/功能异常" if index % 4 == 0 else "验收演示：用户申请售后",
            "postsale_status": postsale_status, "receive_id": receive_id,
        })
        return_id = f"EXP-ACC-20261222-R{index:03d}"
        rows["logistics"].append({"logistics_id": return_id, "create_time": post_created + timedelta(hours=3), "delivered_time": None,
                                  "logistics_tracking": "验收演示：售后逆向物流", "logistics_category": ("退货" if postsale_type != "换货" else "换货退货")})
        rows["postsale_logistics"].append({"postsale_id": post_id, "logistics_id": return_id})
    delayed_ids = [row["logistics_id"] for row in rows["logistics"] if row["logistics_id"].startswith("EXP-ACC-") and "延迟" in row["logistics_tracking"]]
    complaint_types = ("验收演示：物流破损", "验收演示：物流延误", "验收演示：错发商品", "验收演示：派送异常")
    for index, logistics_id in enumerate(delayed_ids[:12], 1):
        order_id = next(link["order_id"] for link in rows["order_logistics"] if link["logistics_id"] == logistics_id)
        customer_id = next(order["user_id"] for order in rows["orders"] if order["order_id"] == order_id)
        rows["complaints"].append({"logistics_id": logistics_id, "logistics_complaint": complaint_types[(index - 1) % len(complaint_types)],
                                    "complaint_time": CREATED_AT - timedelta(days=index), "user_id": customer_id})
    rows["complaint_dict"] = [{"logistics_status": "验收演示", "logistics_complaint": value} for value in complaint_types]
    rows["dw"] = build_dw_rows(skus, rows, category_representatives, region_cycle)
    return rows


def build_dw_rows(skus, rows, representatives, region_cycle):
    customer_rows = [{"customer_id": f"ACC20261222-C{index:03d}", "customer_name": name, "gender": gender, "member_level": level}
                     for index, (name, gender, level) in enumerate((("高频采购验收用户", "未知", "铂金"), ("售后投诉验收用户", "未知", "黄金"), ("家庭用户验收用户", "未知", "白银"), ("新用户验收用户", "未知", "青铜")), 1)]
    customer_map = {"ACC-CUST-ENT": customer_rows[0]["customer_id"], "ACC-CUST-VIP": customer_rows[1]["customer_id"], "ACC-CUST-STD": customer_rows[2]["customer_id"]}
    product_rows = []
    product_map = {}
    for index, category in enumerate(sorted(representatives), 1):
        sku = representatives[category]
        product_id = f"ACC20261222-P{index:03d}"
        product_rows.append({"product_id": product_id, "product_name": sku["name"], "category": category, "brand": sku["brand"]})
        for catalog_sku in skus:
            if catalog_sku["category"] == category:
                product_map[catalog_sku["legacy_sku_id"]] = product_id
    date_rows = []
    date = datetime(2026, 6, 1).date()
    end = datetime(2026, 12, 22).date()
    while date <= end:
        date_rows.append({"date_id": int(date.strftime("%Y%m%d")), "year": date.year, "quarter": f"Q{(date.month - 1) // 3 + 1}", "month": date.month, "day": date.day})
        date += timedelta(days=1)
    region_rows = list(REGION_ROWS)
    fact_rows = []
    for index, order in enumerate(rows["orders"], 1):
        details = [detail for detail in rows["details"] if detail["order_id"] == order["order_id"]]
        category_sku = details[0]["sku_id"]
        customer_id = customer_map[order["user_id"]]
        product_id = product_map[category_sku]
        fact_rows.append({"order_id": order["order_id"], "customer_id": customer_id, "product_id": product_id,
                          "date_id": int(order["create_time"].strftime("%Y%m%d")), "region_id": region_cycle[(index - 1) % len(region_cycle)],
                          "order_quantity": sum(detail["sku_count"] for detail in details),
                          "order_amount": float(sum((detail["final_amount"] for detail in details), Decimal("0.00")))})
    return {"customers": customer_rows, "products": product_rows, "dates": date_rows, "regions": region_rows, "facts": fact_rows}


async def insert_rows(connection, sql: str, rows: list[dict]) -> None:
    if rows:
        await connection.execute(text(sql), rows)


async def seed_platform(engine: AsyncEngine, credentials: dict[str, str], skus: list[dict]) -> str:
    async with engine.begin() as connection:
        if await ensure_batch(connection):
            return "already_applied"
        usernames = [row["username"] for row in (await connection.execute(text("SELECT username FROM app_accounts WHERE username LIKE 'acc_%'"))).mappings()]
        if usernames:
            raise RuntimeError(f"unexpected acceptance username conflict: {usernames}")
        account_rows = []
        for username in ALL_USERS:
            account_rows.append({"id": hashlib.md5((BATCH_ID + username).encode()).hexdigest(), "username": username,
                                 "display_name": username, "owner_id": f"acceptance:20261222:{username}",
                                 "password_hash": hash_password(credentials[username]), "active": 1,
                                 "must_change_password": 1, "failed_attempts": 0, "locked_until": None,
                                 "created_at": CREATED_AT, "updated_at": CREATED_AT})
        await insert_rows(connection, "INSERT INTO app_accounts(id,username,display_name,owner_id,password_hash,active,must_change_password,failed_attempts,locked_until,created_at,updated_at) VALUES (:id,:username,:display_name,:owner_id,:password_hash,:active,:must_change_password,:failed_attempts,:locked_until,:created_at,:updated_at)", account_rows)
        await mark_rows(connection, "app_accounts", [row["id"] for row in account_rows])
        role_rows = [{"owner_id": row["owner_id"], "role": "customer_user", "active": 1, "version": 1, "granted_by": BATCH_ID, "reason": "Synthetic Acceptance Dataset", "created_at": CREATED_AT, "updated_at": CREATED_AT} for row in account_rows[:4]]
        role_rows += [{"owner_id": f"acceptance:20261222:{username}", "role": role, "active": 1, "version": 1, "granted_by": BATCH_ID, "reason": "Synthetic Acceptance Dataset", "created_at": CREATED_AT, "updated_at": CREATED_AT} for username, role in MANAGERS]
        await insert_rows(connection, "INSERT INTO admin_role_bindings(owner_id,role,active,version,granted_by,reason,created_at,updated_at) VALUES (:owner_id,:role,:active,:version,:granted_by,:reason,:created_at,:updated_at)", role_rows)
        await mark_rows(connection, "admin_role_bindings", [row["owner_id"] + "|" + row["role"] for row in role_rows])
        grants = [{"owner_id": f"acceptance:20261222:{username}", "source_system": "ecs", "customer_id": customer_id, "active": 1, "demo": 1} for username, customer_id, *_ in BUYERS]
        await insert_rows(connection, "INSERT INTO service_customer_grants(owner_id,source_system,customer_id,active,demo) VALUES (:owner_id,:source_system,:customer_id,:active,:demo)", grants)
        await mark_rows(connection, "service_customer_grants", [row["owner_id"] + "|ecs|" + row["customer_id"] for row in grants])
        links = [{"source_system": "ecs", "source_sku_id": row["legacy_sku_id"], "sku_id": row["catalog_sku_id"], "basis": f"{BATCH_ID}; exact catalog SKU; synthetic acceptance mapping; current_document_confirmed={bool(row['confirmed_document'])}", "demo_mapping": 1} for row in skus]
        await insert_rows(connection, "INSERT INTO catalog_legacy_sku_links(source_system,source_sku_id,sku_id,basis,demo_mapping) VALUES (:source_system,:source_sku_id,:sku_id,:basis,:demo_mapping)", links)
        await mark_rows(connection, "catalog_legacy_sku_links", ["ecs|" + row["source_sku_id"] for row in links])
        await finish_batch(connection)
    return "applied"


async def seed_customer(engine: AsyncEngine, rows: dict[str, list[dict]]) -> str:
    async with engine.begin() as connection:
        if await ensure_batch(connection):
            return "already_applied"
        for table, pattern in (("user_info", "user_id LIKE 'ACC-CUST-%'"), ("order_info", "order_id LIKE 'ORD-ACC-20261222-%'"), ("sku_info", "sku_id LIKE 'ACC20261222-SKU-%'")):
            if await connection.scalar(text(f"SELECT COUNT(*) FROM {table} WHERE {pattern}")):
                raise RuntimeError(f"unexpected acceptance row conflict in {table}")
        existing_categories = {row[0] for row in (await connection.execute(text("SELECT product_category FROM product_category WHERE product_category IN :names").bindparams(__import__('sqlalchemy').bindparam('names', expanding=True)), {"names": list(ADDED_CATEGORIES)})).all()}
        new_categories = [{"product_category": name} for name in ADDED_CATEGORIES if name not in existing_categories]
        await insert_rows(connection, "INSERT INTO product_category(product_category) VALUES (:product_category)", new_categories)
        await mark_rows(connection, "product_category", [row["product_category"] for row in new_categories])
        await insert_rows(connection, "INSERT INTO user_info(user_id) VALUES (:user_id)", rows["users"])
        await mark_rows(connection, "user_info", [row["user_id"] for row in rows["users"]])
        await insert_rows(connection, "INSERT INTO receive_info(receive_id,user_id,receiver_name,receiver_phone,receive_province,receive_city,receive_district,receive_street_address) VALUES (:receive_id,:user_id,:receiver_name,:receiver_phone,:receive_province,:receive_city,:receive_district,:receive_street_address)", rows["receives"])
        await mark_rows(connection, "receive_info", [row["receive_id"] for row in rows["receives"]])
        await insert_rows(connection, "INSERT INTO sku_info(sku_id,sku_name,sku_price,sku_category,sku_count) VALUES (:sku_id,:sku_name,:sku_price,:sku_category,:sku_count)", rows["sku_info"])
        await mark_rows(connection, "sku_info", [row["sku_id"] for row in rows["sku_info"]])
        await insert_rows(connection, "INSERT INTO order_info(order_id,create_time,payment_time,delivered_time,complete_time,user_id,receive_id,order_status) VALUES (:order_id,:create_time,:payment_time,:delivered_time,:complete_time,:user_id,:receive_id,:order_status)", rows["orders"])
        await mark_rows(connection, "order_info", [row["order_id"] for row in rows["orders"]])
        await insert_rows(connection, "INSERT INTO order_detail(order_detail_id,order_id,sku_id,sku_name,sku_count,total_amount,discount_amount,final_amount) VALUES (:order_detail_id,:order_id,:sku_id,:sku_name,:sku_count,:total_amount,:discount_amount,:final_amount)", rows["details"])
        await mark_rows(connection, "order_detail", [row["order_detail_id"] for row in rows["details"]])
        await insert_rows(connection, "INSERT INTO logistics(logistics_id,create_time,delivered_time,logistics_tracking,logistics_category) VALUES (:logistics_id,:create_time,:delivered_time,:logistics_tracking,:logistics_category)", rows["logistics"])
        await mark_rows(connection, "logistics", [row["logistics_id"] for row in rows["logistics"]])
        await insert_rows(connection, "INSERT INTO order_logistics(order_id,logistics_id) VALUES (:order_id,:logistics_id)", rows["order_logistics"])
        await mark_rows(connection, "order_logistics", [row["order_id"] + "|" + row["logistics_id"] for row in rows["order_logistics"]])
        await insert_rows(connection, "INSERT INTO postsale(postsale_id,create_time,complete_time,order_detail_id,refund_amount,postsale_type,postsale_reason,postsale_status,receive_id) VALUES (:postsale_id,:create_time,:complete_time,:order_detail_id,:refund_amount,:postsale_type,:postsale_reason,:postsale_status,:receive_id)", rows["postsales"])
        await mark_rows(connection, "postsale", [row["postsale_id"] for row in rows["postsales"]])
        await insert_rows(connection, "INSERT INTO postsale_logistics(postsale_id,logistics_id) VALUES (:postsale_id,:logistics_id)", rows["postsale_logistics"])
        await mark_rows(connection, "postsale_logistics", [row["postsale_id"] + "|" + row["logistics_id"] for row in rows["postsale_logistics"]])
        await insert_rows(connection, "INSERT IGNORE INTO logistics_complaint(logistics_status,logistics_complaint) VALUES (:logistics_status,:logistics_complaint)", rows["complaint_dict"])
        await mark_rows(connection, "logistics_complaint", [row["logistics_status"] + "|" + row["logistics_complaint"] for row in rows["complaint_dict"]])
        await insert_rows(connection, "INSERT INTO logistics_complaints_record(logistics_id,logistics_complaint,complaint_time,user_id) VALUES (:logistics_id,:logistics_complaint,:complaint_time,:user_id)", rows["complaints"])
        await mark_rows(connection, "logistics_complaints_record", [row["logistics_id"] + "|" + row["logistics_complaint"] for row in rows["complaints"]])
        await finish_batch(connection)
    return "applied"


async def seed_dw(engine: AsyncEngine, dw: dict[str, list[dict]]) -> str:
    async with engine.begin() as connection:
        if await ensure_batch(connection):
            return "already_applied"
        if await connection.scalar(text("SELECT COUNT(*) FROM fact_order WHERE order_id LIKE 'ORD-ACC-20261222-%'")):
            raise RuntimeError("unexpected acceptance fact_order conflict")
        await insert_rows(connection, "INSERT INTO dim_customer(customer_id,customer_name,gender,member_level) VALUES (:customer_id,:customer_name,:gender,:member_level)", dw["customers"])
        await mark_rows(connection, "dim_customer", [row["customer_id"] for row in dw["customers"]])
        await insert_rows(connection, "INSERT INTO dim_product(product_id,product_name,category,brand) VALUES (:product_id,:product_name,:category,:brand)", dw["products"])
        await mark_rows(connection, "dim_product", [row["product_id"] for row in dw["products"]])
        await insert_rows(connection, "INSERT INTO dim_date(date_id,year,quarter,month,day) VALUES (:date_id,:year,:quarter,:month,:day)", dw["dates"])
        await mark_rows(connection, "dim_date", [str(row["date_id"]) for row in dw["dates"]])
        await insert_rows(connection, "INSERT INTO dim_region(region_id,province,region_name,country) VALUES (:region_id,:province,:region_name,:country)", dw["regions"])
        await mark_rows(connection, "dim_region", [row["region_id"] for row in dw["regions"]])
        await insert_rows(connection, "INSERT INTO fact_order(order_id,customer_id,product_id,date_id,region_id,order_quantity,order_amount) VALUES (:order_id,:customer_id,:product_id,:date_id,:region_id,:order_quantity,:order_amount)", dw["facts"])
        await mark_rows(connection, "fact_order", [row["order_id"] for row in dw["facts"]])
        await finish_batch(connection)
    return "applied"


async def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--credentials", type=Path, required=True)
    parser.add_argument("--server-env", type=Path, required=True)
    args = parser.parse_args()
    settings = load_settings()
    credentials = load_credentials(args.credentials)
    platform = writer_engine(settings, "zg_platform", args.server_env)
    customer = writer_engine(settings, "ecs", args.server_env)
    dw_engine = writer_engine(settings, "zg_dw", args.server_env)
    try:
        skus = await load_catalog(platform)
        rows = build_business_rows(skus)
        result = {
            "batch_id": BATCH_ID,
            "platform": await seed_platform(platform, credentials, skus),
            "customer": await seed_customer(customer, rows),
            "dw": await seed_dw(dw_engine, rows["dw"]),
            "catalog_skus_selected": len(skus),
            "confirmed_document_skus": sum(bool(row["confirmed_document"]) for row in skus),
            "categories": sorted({row["category"] for row in skus}),
            "counts": {"accounts": 9, "buyers": 4, "managers": 5, "users": len(rows["users"]), "orders": len(rows["orders"]), "details": len(rows["details"]), "logistics": len(rows["logistics"]), "postsales": len(rows["postsales"]), "complaints": len(rows["complaints"]), "dw_facts": len(rows["dw"]["facts"]), "dw_dates": len(rows["dw"]["dates"])},
        }
        print(json.dumps(result, ensure_ascii=False))
    finally:
        for engine in (platform, customer, dw_engine):
            await engine.dispose()


if __name__ == "__main__":
    asyncio.run(main())
