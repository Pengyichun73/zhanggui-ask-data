"""Create only catalog products that are absent, without linking knowledge documents."""

from __future__ import annotations

import argparse
import json
import os
import sys
from datetime import datetime
from pathlib import Path

import requests


ROOT = Path(__file__).resolve().parents[1]
INDEX = ROOT / "知识库" / "all-220-catalog-index.csv"
OUTPUT = ROOT / ".deploy" / "catalog-product-creation" / "missing-12.json"
TARGETS = {
    "book-10-tamendexinanliandasuiyue": ("books", "她们的西南联大岁月", "团结出版社", "ISBN 978-7-5234-2105-5"),
    "book-12-wozaidianzhayuanqudangwodi": ("books", "我在电诈园区当卧底", "民主与建设出版社", "ISBN 978-7-5139-5497-6"),
    "book-16-womenruhelijiezhegeshijie": ("books", "我们如何理解这个世界", "南京大学出版社", "ISBN 978-7-305-29874-5"),
    "book-18-liujingzewokaishengmian": ("books", "六经责我开生面", "花城出版社", "ISBN 978-7-5749-0828-4"),
    "book-19-gangganglikaideshijie": ("books", "刚刚离开的世界", "国文出版社", "ISBN 978-7-5125-2123-0"),
    "masterkong-iced-black-tea-500ml": ("food", "冰红茶柠檬口味 (500ml)", "康师傅", "500ml"),
    "masterkong-braised-beef-noodle-105g": ("food", "红烧牛肉面 (袋装 105g)", "康师傅", "105g"),
    "wantwant-milk-can-245ml": ("food", "旺仔牛奶复原乳 (245ml 罐装)", "旺旺", "245ml"),
    "weilong-big-gluten-65g": ("food", "大面筋辣条 (65g)", "卫龙", "65g"),
    "dell-d2421h": ("monitors", "戴尔 D2421H", "戴尔", "D2421H"),
    "lenovo-27-ips-100hz": ("monitors", "联想 27英寸 IPS 100Hz", "联想", "27英寸 IPS 100Hz"),
    "h3c-er3208g3": ("routers", "H3C ER3208G3", "H3C", "ER3208G3"),
}


def api_error(response: requests.Response) -> str:
    try:
        return json.dumps(response.json(), ensure_ascii=False)
    except ValueError:
        return response.text[:500]


def list_skus(session: requests.Session, base_url: str) -> list[dict]:
    items = []
    offset = 0
    while True:
        response = session.get(
            base_url + "/api/v1/catalog/skus",
            params={"limit": 100, "offset": offset},
            timeout=30,
        )
        response.raise_for_status()
        body = response.json()
        page = body.get("items", body if isinstance(body, list) else [])
        items.extend(page)
        if len(page) < 100:
            return items
        offset += len(page)


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--base-url", default=os.environ.get("ZG_API_BASE_URL", "http://127.0.0.1:18080"))
    parser.add_argument("--origin", default=os.environ.get("ZG_APP_ORIGIN", "http://127.0.0.1:5190"))
    parser.add_argument("--subject", default=os.environ.get("ZG_GATEWAY_SUBJECT", "local-user"))
    parser.add_argument("--output", type=Path, default=OUTPUT)
    args = parser.parse_args()
    password = os.environ.get("ZG_ADMIN_PASSWORD")
    gateway = os.environ.get("ZG_GATEWAY_SECRET")
    username = os.environ.get("ZG_ADMIN_USERNAME", "admin")
    if not password or not gateway:
        raise SystemExit("需要通过环境变量提供 ZG_ADMIN_PASSWORD 和 ZG_GATEWAY_SECRET。")

    session = requests.Session()
    headers = {
        "X-" + "Zhanggui-Gateway-Key": gateway,
        "X-Zhanggui-Subject": args.subject,
        "Origin": args.origin,
    }
    login = session.post(
        args.base_url + "/api/v1/auth/login",
        headers=headers,
        json={"username": username, "password": password},
        timeout=30,
    )
    login.raise_for_status()
    set_cookie = login.headers.get("Set-Cookie", "")
    if not set_cookie:
        raise RuntimeError("登录响应没有会话 Cookie")
    session.headers.update(headers)
    session.headers["Cookie"] = set_cookie.split(";", 1)[0]
    existing = list_skus(session, args.base_url)
    existing_keys = {(item.get("name"), item.get("brand"), item.get("model_code")) for item in existing}
    session.headers["X-Catalog-Intent"] = "catalog-admin.v1"
    report = {
        "schema_version": "catalog-missing-products.v1",
        "started_at": datetime.now().astimezone().isoformat(),
        "catalog_hard_binding": False,
        "existing_before": len(existing),
        "items": [],
    }
    for product_id, (category, name, brand, model) in TARGETS.items():
        item = {"product_id": product_id, "category_id": category, "name": name, "brand": brand, "model_code": model}
        if (name, brand, model) in existing_keys:
            item["status"] = "already_exists"
            report["items"].append(item)
            print(f"EXISTS {product_id}", flush=True)
            continue
        payload = {
            "idempotency_key": f"thesis-missing-product-{product_id}"[:128],
            "category_id": category,
            "name": name,
            "brand": brand,
            "model_code": model,
            "series": None,
            "variant_label": None,
            "description": "毕业设计商品目录登记；知识资料与商品保持业务对应，不建立强制资料绑定。",
            "source_title": "毕业设计商品目录登记",
            "source_url": None,
            "source_note": "商品目录登记与知识库资料保持业务对应，但不建立强制资料绑定。",
        }
        response = session.post(args.base_url + "/api/v1/catalog/admin/products", json=payload, timeout=30)
        if response.status_code >= 400:
            item.update(status="create_failed", error=api_error(response))
        else:
            item.update(status="created", result=response.json())
        report["items"].append(item)
        print(f"{item['status'].upper()} {product_id}", flush=True)

    session.headers.pop("X-Catalog-Intent", None)
    after = list_skus(session, args.base_url)
    report["existing_after"] = len(after)
    report["created"] = sum(item.get("status") == "created" for item in report["items"])
    report["already_exists"] = sum(item.get("status") == "already_exists" for item in report["items"])
    report["failed"] = sum(item.get("status") == "create_failed" for item in report["items"])
    report["finished_at"] = datetime.now().astimezone().isoformat()
    args.output.parent.mkdir(parents=True, exist_ok=True)
    args.output.write_text(json.dumps(report, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    print(json.dumps({key: report[key] for key in ("created", "already_exists", "failed", "existing_before", "existing_after")}, ensure_ascii=False))


if __name__ == "__main__":
    try:
        main()
    except requests.RequestException as error:
        print(f"HTTP_ERROR: {error}", file=sys.stderr)
        raise
