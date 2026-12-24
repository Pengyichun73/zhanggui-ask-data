import uuid


async def accept_foundation(client):
    from sqlalchemy import text
    from zhanggui.core.config import load_settings
    from zhanggui.core.database import create_database_engine

    report = {"status": "running", "scope": "authenticated_foundation_readonly_subset",
              "checks": [], "requests": [], "mutations": [], "model_calls_executed": False,
              "module_results": {module: "pending" for module in ("M2", "M6", "M8", "M10")}}

    def record(identifier, condition, **details):
        report["checks"].append({"id": identifier, "status": "passed" if condition else "failed", **details})

    async def read(identifier, path, expected=200, **kwargs):
        response = await client.get(path, **kwargs)
        report["requests"].append({"id": identifier, "method": "GET", "path": path,
                                   "http_status": response.status_code})
        record(identifier, response.status_code == expected, http_status=response.status_code, expected_status=expected)
        if response.status_code != expected or expected != 200:
            return None
        return response.json()

    engine = create_database_engine(load_settings())
    try:
        async with engine.connect() as connection:
            categories = [dict(row) for row in (await connection.execute(text(
                "SELECT id,name FROM catalog_categories ORDER BY id"))).mappings()]
            rows = [dict(row) for row in (await connection.execute(text(
                "SELECT s.id AS sku_id,s.model_code,p.name,p.brand,p.category_id "
                "FROM catalog_skus s JOIN catalog_products p ON p.id=s.product_id "
                "ORDER BY p.name,s.id"))).mappings()]
        report["reference"] = {"category_count": len(categories), "sku_count": len(rows),
                               "sample_sku_ids": [row["sku_id"] for row in rows[:3]],
                               "method": "independent_parameter_free_readonly_sql"}
        actual = await read("M2.categories.http", "/api/v1/catalog/categories")
        if actual is not None:
            record("M2.categories.reference", sorted((item["id"], item["name"]) for item in actual["items"])
                   == sorted((item["id"], item["name"]) for item in categories))
        page = await read("M2.list.http", "/api/v1/catalog/skus", params={"limit": 3, "sort": "name_asc"})
        if page is not None:
            record("M2.list.reference", page["total"] == len(rows)
                   and [item["sku_id"] for item in page["items"]] == [item["sku_id"] for item in rows[:3]])
        second = await read("M2.pagination.http", "/api/v1/catalog/skus",
                            params={"limit": 3, "offset": 3, "sort": "name_asc"})
        if second is not None:
            record("M2.pagination.reference", second["total"] == len(rows)
                   and [item["sku_id"] for item in second["items"]] == [item["sku_id"] for item in rows[3:6]])
        if not rows:
            report["checks"].append({"id": "M2.samples", "status": "blocked", "reason": "no_current_products"})
        for index, row in enumerate(rows[:3]):
            detail = await read(f"M2.detail.{index}.http", "/api/v1/catalog/skus/" + row["sku_id"])
            if detail is not None:
                record(f"M2.detail.{index}.reference", all(detail.get(key) == value for key, value in row.items()))
            await read(f"M2.documents.{index}.http", "/api/v1/catalog/skus/" + row["sku_id"] + "/documents")
        if rows:
            sample = rows[0]
            filtered = await read("M2.filter.http", "/api/v1/catalog/skus",
                                  params={"category_id": sample["category_id"], "brand": sample["brand"], "limit": 100})
            expected = [row["sku_id"] for row in rows
                        if row["category_id"] == sample["category_id"] and row["brand"] == sample["brand"]]
            if filtered is not None:
                record("M2.filter.reference", filtered["total"] == len(expected)
                       and [item["sku_id"] for item in filtered["items"]] == expected[:100])
        for name, params in [("limit", {"limit": 0}), ("sort", {"sort": "invalid"}),
                             ("filters", {"filters": "{"})]:
            await read("M2.invalid." + name, "/api/v1/catalog/skus", 422, params=params)
        missing = "accept_missing_" + uuid.uuid4().hex
        await read("M2.missing", "/api/v1/catalog/skus/" + missing, 404)
        for name, path in [("sessions", "/api/v1/sessions"), ("runs", "/api/v1/runs")]:
            await read("M6.read." + name, path, params={"limit": 2})
            await read("M6.invalid." + name, path, 422, params={"limit": 0})
        await read("M6.missing_session", "/api/v1/sessions/" + str(uuid.uuid4()), 404)
        access = await read("M8.access", "/api/v1/admin/access")
        if access is not None:
            record("M8.super_admin_access", access.get("can_access_admin") is True
                   and "super_admin" in access.get("roles", []))
        await read("M8.readiness", "/api/v1/admin/service-readiness")
        await read("M8.audit", "/api/v1/admin/audit-logs", params={"limit": 2})
        await read("M8.audit.invalid_limit", "/api/v1/admin/audit-logs", 422, params={"limit": 0})
        await read("M10.missing_image", "/api/v1/catalog/images/" + uuid.uuid4().hex, 404)
        report["remaining"] = {
            "M2": "管理写入、规格边界、权限拒绝和缓存失效尚未执行",
            "M6": "任务创建、幂等、owner隔离、SSE、续接和取消尚未执行",
            "M8": "提案确认、冲突和普通用户权限矩阵尚未执行",
            "M10": "当前可用媒体内容、授权和缓存头尚未完整核对"}
    except Exception as error:
        report["checks"].append({"id": "foundation.execution", "status": "failed", "error_type": type(error).__name__})
    finally:
        if engine is not None:
            await engine.dispose()
    failed = [item for item in report["checks"] if item["status"] == "failed"]
    report["status"] = "failed" if failed else "pending"
    for module in report["module_results"]:
        if any(item["id"].startswith(module + ".") for item in failed):
            report["module_results"][module] = "failed"
    return report
