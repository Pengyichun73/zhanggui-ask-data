import base64, io, json, uuid
import httpx
from PIL import Image

async def accept_remaining_surface(admin):
    from sqlalchemy import text
    from zhanggui.core.config import load_settings
    from zhanggui.core.database import create_database_engine
    settings = load_settings()
    engine = create_database_engine(settings)
    report = {"scope": "remaining_b_surface_and_mcp_http", "status": "running", "checks": [], "requests": [], "mutations": [], "model_requests_attempted": 0}
    suffix = uuid.uuid4().hex[:16]
    sku_id = None
    credential_id = None
    image_id = None

    def check(identifier, condition, **details):
        report["checks"].append({"id": identifier, "status": "passed" if condition else "failed", **details})
        if not condition:
            raise AssertionError(identifier)

    async def request(identifier, method, path, expected=200, **kwargs):
        response = await admin.request(method, path, **kwargs)
        item = {"id": identifier, "method": method, "path": path.split("?")[0], "http_status": response.status_code}
        if response.status_code >= 400:
            try:
                code = response.json().get("error", {}).get("code")
                if isinstance(code, str):
                    item["error_code"] = code
            except (ValueError, AttributeError):
                pass
        report["requests"].append(item)
        check(identifier, response.status_code == expected, http_status=response.status_code, expected_status=expected)
        return response

    try:
        identity = (await request("identity", "GET", "/api/v1/auth/me")).json()["user"]
        check("identity.super_admin", "super_admin" in identity.get("roles", []))
        origin = admin.headers["origin"]
        admin.headers["x-catalog-intent"] = "catalog-admin.v1"
        admin.headers["x-mcp-intent"] = "mcp-keys.v1"
        category = (await request("categories", "GET", "/api/v1/catalog/categories")).json()["items"][0]["id"]
        created = (await request("product.create", "POST", "/api/v1/catalog/admin/products", json={
            "idempotency_key": "surface_" + suffix, "category_id": category, "name": "后端验收演示商品 " + suffix,
            "brand": "验收演示品牌", "model_code": "ACCEPT-" + suffix, "description": "仅用于后端验收，不是真实商品。",
            "source_title": "后端验收演示来源", "source_note": "不代表真实品牌或市场商品。"})).json()
        sku_id = created["sku_id"]
        version = created["catalog_version"]
        report["mutations"].append({"type": "demo_sku", "sku_id": sku_id, "retention": "retained_labeled_demo"})
        governance = (await request("governance.read", "GET", "/api/v1/catalog/admin/governance?offset=0")).json()
        check("governance.shape", isinstance(governance, dict) and ("items" in governance or "rows" in governance or "documents" in governance), keys=sorted(governance)[:12])
        await request("document.invalid_link", "PUT", f"/api/v1/catalog/admin/skus/{sku_id}/documents/not-a-link", 409, json={
            "idempotency_key": "bad_" + suffix, "expected_version": version, "revision_id": "a" * 64, "reviewed": True})
        gallery = (await request("gallery.empty", "GET", f"/api/v1/catalog/admin/skus/{sku_id}/gallery")).json()
        check("gallery.initial_empty", gallery.get("images") == [])
        image = Image.new("RGB", (24, 24), (18, 92, 160))
        stream = io.BytesIO()
        image.save(stream, "PNG")
        metadata = base64.urlsafe_b64encode(json.dumps({
            "idempotency_key": "image_" + suffix, "expected_version": version, "alt": "后端验收演示图",
            "source_note": "程序生成的验收图片，不是商品实拍。", "license": "acceptance-demo"}, ensure_ascii=False).encode()).decode()
        uploaded = (await request("image.upload", "POST", f"/api/v1/catalog/admin/skus/{sku_id}/images", headers={"x-catalog-image-metadata": metadata, "content-type": "image/png"}, content=stream.getvalue())).json()
        image_id = uploaded["images"][0]["id"]
        version = uploaded["catalog_version"]
        check("image.uploaded", len(uploaded["images"]) == 1 and uploaded["images"][0]["isDefault"] is True)
        media = await request("image.read", "GET", f"/api/v1/catalog/images/{image_id}")
        check("image.content", media.headers["content-type"].startswith("image/webp") and media.content[:4] == b"RIFF")
        await request("image.bad_metadata", "POST", f"/api/v1/catalog/admin/skus/{sku_id}/images", 422, headers={"x-catalog-image-metadata": "bad"}, content=stream.getvalue())
        reordered = (await request("gallery.reorder", "PUT", f"/api/v1/catalog/admin/skus/{sku_id}/gallery", json={
            "idempotency_key": "order_" + suffix, "expected_version": version, "ordered_image_ids": [image_id], "default_image_id": image_id})).json()
        version = reordered["catalog_version"]
        deleted = (await request("image.delete", "DELETE", f"/api/v1/catalog/admin/skus/{sku_id}/images/{image_id}", json={
            "idempotency_key": "delete_" + suffix, "expected_version": version})).json()
        check("image.deleted", deleted["images"] == [])
        await request("image.missing", "GET", f"/api/v1/catalog/images/{image_id}", 404)
        status = (await request("mcp.status", "GET", "/api/v1/mcp/status")).json()
        tools = (await request("mcp.tools", "GET", "/api/v1/mcp/tools")).json()
        check("mcp.catalog", status.get("enabled") is True and len(tools.get("items", [])) == 15)
        issued = (await request("mcp.key.issue", "POST", "/api/v1/mcp/keys", 201, json={
            "label": "acceptance-" + suffix, "scopes": ["catalog.read"], "valid_days": 1})).json()
        credential_id = issued.get("credential", {}).get("id") or issued.get("id")
        secret = issued.get("secret") or issued.get("key")
        check("mcp.key.issued", bool(credential_id and secret))
        called = (await request("mcp.call", "POST", "/api/v1/mcp/call", headers={"x-mcp-key": secret}, json={
            "name": "catalog_list_categories", "arguments": {}})).json()
        check("mcp.call.result", bool(called.get("result")))
        await request("mcp.call.denied", "POST", "/api/v1/mcp/call", 403, headers={"x-mcp-key": secret}, json={
            "name": "knowledge_list_documents", "arguments": {}})
        await request("mcp.key.revoke", "POST", f"/api/v1/mcp/keys/{credential_id}/revoke")
        credential_id = None
        await request("mcp.call.revoked", "POST", "/api/v1/mcp/call", 401, headers={"x-mcp-key": secret}, json={
            "name": "catalog_list_categories", "arguments": {}})
        logs = (await request("mcp.audit", "GET", "/api/v1/mcp/audit-logs?limit=20")).json()
        check("mcp.audit.present", any(item.get("tool_name") == "catalog_list_categories" for item in logs.get("items", [])))
        async with engine.connect() as connection:
            confirmed = await connection.scalar(text("SELECT COUNT(*) FROM catalog_document_links WHERE sku_id=:sku AND confirmed=1"), {"sku": sku_id})
        check("demo.unbound", confirmed == 0)
        report["status"] = "passed"
    except Exception as error:
        report["status"] = "failed"
        report["error_type"] = type(error).__name__
    finally:
        if credential_id:
            try:
                await admin.post(f"/api/v1/mcp/keys/{credential_id}/revoke")
                report["mutations"].append({"type": "temporary_mcp_key", "credential_id": credential_id, "revoked": True})
            except Exception:
                report["mutations"].append({"type": "temporary_mcp_key", "credential_id": credential_id, "revoked": False})
        await engine.dispose()
    print("REMAINING_SURFACE_RESULT=" + json.dumps(report, ensure_ascii=False, default=str))


