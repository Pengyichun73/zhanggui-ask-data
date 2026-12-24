import asyncio
import json
import uuid

import httpx
from sqlalchemy import select
from sqlalchemy.ext.asyncio import async_sessionmaker

from zhanggui.catalog.models import Product, Sku, SpecAttribute, SpecValue
from zhanggui.core.config import load_settings
from zhanggui.core.database import create_database_engine


async def accept_specifications(sku_id):
    settings = load_settings()
    engine = create_database_engine(settings)
    sessions = async_sessionmaker(engine, expire_on_commit=False)
    report = {"scope": "demo_specification_governance", "status": "running", "sku_id": sku_id,
              "checks": [], "requests": [], "mutations": []}

    def check(identifier, condition):
        report["checks"].append({"id": identifier, "status": "passed" if condition else "failed"})
        if not condition:
            raise AssertionError(identifier)

    headers = {"origin": settings.app_auth_origins.split(",")[0].strip(), "x-catalog-intent": "catalog-admin.v1"}
    if settings.app_auth_require_gateway and settings.trusted_gateway_secret:
        headers.update({"x-zhanggui-gateway-key": settings.trusted_gateway_secret.get_secret_value(),
                        "x-zhanggui-subject": "backend-acceptance-local"})
    try:
        async with sessions() as session:
            product = await session.scalar(select(Product).join(Sku, Product.id == Sku.product_id).where(Sku.id == sku_id))
            check("spec.demo_guard", product is not None and product.brand == "后端验收演示")
            reference = (await session.execute(select(SpecAttribute, SpecValue).join(
                SpecValue, SpecValue.attribute_id == SpecAttribute.id).where(
                SpecValue.quality == "known", SpecValue.source_url.is_not(None),
                SpecValue.source_excerpt.is_not(None), SpecValue.page_start.is_not(None))
                .order_by(SpecAttribute.id, SpecValue.sku_id).limit(1))).first()
            if reference is None:
                report.update(status="blocked", reason="no_existing_evidenced_specification")
                return report
            attribute, reference_value = reference
            attribute_id, unit, value_type = attribute.id, attribute.canonical_unit, attribute.value_type
        async with httpx.AsyncClient(base_url="http://127.0.0.1:8000", headers=headers, timeout=30, trust_env=False) as client:
            check("spec.real_identity", (await establish_acceptance_session(client, {})).get("authenticated") is True)
            if product.category_id != attribute.category_id:
                suffix = uuid.uuid4().hex
                created = await client.post("/api/v1/catalog/admin/products", json={
                    "idempotency_key": "accept_spec_product_" + suffix, "category_id": attribute.category_id,
                    "name": "验收演示规格商品 " + suffix, "brand": "后端验收演示", "model_code": "SPEC-" + suffix,
                    "description": "复制现有规格证据测试管理链路，不代表真实品牌商品。",
                    "source_title": "后端规格验收演示", "source_note": "人工构造的演示商品，不作为真实知识来源。"})
                check("spec.demo_create", created.status_code == 200)
                sku_id = created.json()["sku_id"]
                report["sku_id"] = sku_id
                report["mutations"].append({"type": "demo_product", "sku_id": sku_id,
                                            "retention": "retained_labeled_demo"})
            detail = await client.get("/api/v1/catalog/skus/" + sku_id)
            check("spec.detail", detail.status_code == 200)
            version = detail.json()["catalog_version"]
            value = reference_value.boolean_value if value_type == "boolean" else str(reference_value.numeric_value) if value_type == "number" else reference_value.text_value
            payload = {"idempotency_key": "accept_spec_" + uuid.uuid4().hex, "expected_version": version,
                       "value": value, "unit": unit, "source_title": reference_value.source_title,
                       "source_url": reference_value.source_url, "page": reference_value.page_start,
                       "excerpt": reference_value.source_excerpt, "reviewed": True}
            report["copied_reference"] = {"sku_id": reference_value.sku_id, "attribute_id": attribute_id,
                                          "note": "仅复制已有证据验证演示商品管理接口，不证明演示型号真实存在。"}
            path = "/api/v1/catalog/admin/skus/" + sku_id + "/specifications/" + attribute_id

            async def submit(identifier, body, expected):
                response = await client.put(path, json=body)
                report["requests"].append({"id": identifier, "method": "PUT", "path": path,
                                           "status": response.status_code, "response": response.json()})
                check(identifier, response.status_code == expected)
                return response.json()

            await submit("spec.review_required", {**payload, "reviewed": False}, 422)
            written = await submit("spec.write", payload, 200)
            report["mutations"].append({"type": "demo_specification", "sku_id": sku_id,
                                        "attribute_id": attribute_id, "retention": "retained_labeled_demo"})
            repeated = await submit("spec.idempotent", payload, 200)
            check("spec.same_receipt", repeated == written)
            await submit("spec.stale_version", {**payload, "idempotency_key": "accept_spec_stale_" + uuid.uuid4().hex}, 409)
            fresh = await client.get("/api/v1/catalog/skus/" + sku_id)
            check("spec.version_readback", fresh.status_code == 200 and fresh.json()["catalog_version"] == written["catalog_version"])
            async with sessions() as session:
                record = await session.get(SpecValue, (sku_id, attribute_id))
                check("spec.sql_reference", record is not None and record.quality == "known"
                      and record.raw_value == str(value) and record.raw_unit == unit
                      and record.source_excerpt == payload["excerpt"])
            report.update(status="passed", attribute_id=attribute_id, value_type=value_type)
    except Exception as error:
        report.update(status="failed", error_type=type(error).__name__)
    finally:
        await engine.dispose()
    return report
