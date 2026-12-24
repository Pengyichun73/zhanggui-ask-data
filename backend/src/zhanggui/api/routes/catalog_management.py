import base64
import binascii
from typing import Annotated
from urllib.parse import urlsplit

from fastapi import APIRouter, Depends, Header, Path, Query, Request
from fastapi.responses import Response
from pydantic import ValidationError
from sqlalchemy import select
from sqlalchemy.exc import SQLAlchemyError

from zhanggui.admin.authorization import management_allowed
from zhanggui.api.dependencies import get_owner_id
from zhanggui.api.routes.catalog import SkuId
from zhanggui.catalog.admin_schemas import CreateProduct, UpdateGallery, UpdateProduct, UploadImage, VersionCommand
from zhanggui.catalog.management import CatalogManagement, gallery_value
from zhanggui.catalog.media import MAX_IMAGE_BYTES, read_media
from zhanggui.catalog.media_models import CatalogAdminCommand, CatalogImage
from zhanggui.catalog.models import Sku
from zhanggui.catalog.admin_schemas import ReviewDocument, ReviewSpec
from zhanggui.catalog.governance import governance_page
from zhanggui.catalog.service import translate_catalog_error
from zhanggui.core.async_io import blocking_io
from zhanggui.core.errors import PlatformError

router = APIRouter(prefix="/catalog", tags=["catalog-management"])
ImageId = Annotated[str, Path(pattern=r"^[0-9a-f]{32}$")]
CommandKey = Annotated[str, Path(pattern=r"^[A-Za-z0-9_-]{1,128}$")]


def can_manage(settings, owner) -> bool:
    return settings.catalog_management_enabled and owner in {value.strip() for value in settings.catalog_admin_owner_ids.split(",") if value.strip()}


async def administrator(request: Request, owner: str = Depends(get_owner_id)) -> str:
    settings = request.app.state.settings
    if not settings.catalog_management_enabled or not await management_allowed(request, owner, "catalog.manage", can_manage(settings, owner)):
        raise PlatformError("CATALOG_ADMIN_REQUIRED", "当前身份没有商品管理权限，或管理能力尚未开放。", 403)
    check_admin_origin(request, "x-catalog-intent", "catalog-admin.v1")
    return owner


def check_admin_origin(request: Request, header: str, intent: str) -> None:
    settings = request.app.state.settings
    if request.method not in {"GET", "HEAD"}:
        origins = {value.strip() for value in settings.catalog_admin_origins.split(",") if value.strip()}
        for origin in origins:
            try:
                parsed = urlsplit(origin)
                valid = (bool(parsed.hostname) and not parsed.username and not parsed.password
                    and not parsed.path and not parsed.query and not parsed.fragment
                    and (parsed.scheme == "https" or parsed.scheme == "http" and parsed.hostname in {"localhost", "127.0.0.1", "::1"}))
                parsed.port
            except ValueError:
                valid = False
            if not valid:
                raise PlatformError("CATALOG_ADMIN_CONFIG_INVALID", "商品管理来源白名单配置无效，请维护者核对。", 503)
        if request.headers.get("origin") not in origins or request.headers.get(header) != intent:
            raise PlatformError("CATALOG_ORIGIN_FORBIDDEN", "管理请求来源未通过校验。", 403)


def manager(request, owner):
    if request.app.state.session_factory is None:
        raise PlatformError("DEPENDENCY_UNAVAILABLE", "管理能力需要平台数据库。", 503)
    return CatalogManagement(request.app.state.session_factory, request.app.state.settings, owner)


async def write_operation(operation, *, invalidate_cache=None):
    try:
        result = await operation
        if invalidate_cache is not None:
            await invalidate_cache.delete_prefix("catalog:")
        return result
    except SQLAlchemyError as error:
        raise translate_catalog_error(error) from None
    except OSError:
        raise PlatformError("CATALOG_MEDIA_UNAVAILABLE", "本机图片存储不可写，目录变更未完成，请重新读取状态。", 503) from None


@router.get("/access")
async def access(request: Request, owner: str = Depends(get_owner_id)):
    settings = request.app.state.settings
    cache = getattr(request.app.state, "cache", None)
    async def load():
        permitted = settings.catalog_management_enabled and await management_allowed(request, owner, "catalog.manage", can_manage(settings, owner))
        return {"can_manage": bool(permitted), "media_enabled": settings.catalog_media_enabled}
    if cache is not None:
        return await cache.get_or_set(f"access:{owner}:catalog", 45, load)
    return await load()


@router.get("/admin/commands/{key}")
async def command_receipt(key: CommandKey, request: Request, owner: str = Depends(administrator)):
    async def read():
        async with manager(request, owner).sessions() as session:
            record = await session.get(CatalogAdminCommand, (owner, key))
            return {"found": False} if record is None else {"found": True, "operation": record.operation, "result": record.result_json}
    return await write_operation(read())


@router.post("/admin/products")
async def create_product(payload: CreateProduct, request: Request, owner: str = Depends(administrator)):
    return await write_operation(manager(request, owner).create(payload), invalidate_cache=getattr(request.app.state, "cache", None))


@router.get('/admin/governance')
async def governance(request: Request, offset: int = Query(0, ge=0, le=1000000), owner: str = Depends(administrator)):
    async def read():
        async with manager(request, owner).sessions() as session, session.begin():
            return await governance_page(session, request.app.state.settings, offset)
    return await write_operation(read())


@router.put('/admin/skus/{sku_id}/specifications/{attribute_id}')
async def review_specification(sku_id: SkuId, attribute_id: SkuId, payload: ReviewSpec, request: Request, owner: str = Depends(administrator)):
    return await write_operation(manager(request, owner).review_spec(sku_id, attribute_id, payload), invalidate_cache=getattr(request.app.state, "cache", None))


@router.put('/admin/skus/{sku_id}/documents/{link_id}')
async def review_document(sku_id: SkuId, link_id: SkuId, payload: ReviewDocument, request: Request, owner: str = Depends(administrator)):
    return await write_operation(manager(request, owner).review_document(sku_id, link_id, payload), invalidate_cache=getattr(request.app.state, "cache", None))


@router.put("/admin/skus/{sku_id}")
async def update_product(sku_id: SkuId, payload: UpdateProduct, request: Request, owner: str = Depends(administrator)):
    return await write_operation(manager(request, owner).update(sku_id, payload), invalidate_cache=getattr(request.app.state, "cache", None))


@router.get("/admin/skus/{sku_id}/gallery")
async def gallery(sku_id: SkuId, request: Request, owner: str = Depends(administrator)):
    if not request.app.state.settings.catalog_media_enabled:
        raise PlatformError("CATALOG_MEDIA_DISABLED", "图库尚未开放。", 503)
    async def read():
        async with manager(request, owner).sessions() as session, session.begin():
            sku = await session.get(Sku, sku_id)
            if sku is None:
                raise PlatformError("CATALOG_SKU_NOT_FOUND", "商品不存在。", 404)
            return await gallery_value(session, sku)
    return await write_operation(read())


@router.post("/admin/skus/{sku_id}/images")
async def upload_image(sku_id: SkuId, request: Request, metadata: str = Header(..., alias="X-Catalog-Image-Metadata", max_length=8192), owner: str = Depends(administrator)):
    if not request.app.state.settings.catalog_media_enabled:
        raise PlatformError("CATALOG_MEDIA_DISABLED", "图库尚未开放。", 503)
    try:
        payload = UploadImage.model_validate_json(base64.b64decode(metadata, altchars=b"-_", validate=True).decode("utf-8"))
    except (ValueError, UnicodeError, binascii.Error, ValidationError):
        raise PlatformError("CATALOG_IMAGE_METADATA_INVALID", "图片来源、许可或版本元信息无效。", 422) from None
    gate = request.app.state.catalog_media_gate
    if gate.locked():
        raise PlatformError("CATALOG_MEDIA_BUSY", "图片处理繁忙，请稍后使用原请求重试。", 429)
    async with gate:
        data = bytearray()
        async for chunk in request.stream():
            if len(data) + len(chunk) > MAX_IMAGE_BYTES:
                raise PlatformError("CATALOG_IMAGE_TOO_LARGE", "每张图片不得超过2MiB。", 413)
            data.extend(chunk)
        return await write_operation(manager(request, owner).upload(sku_id, payload, bytes(data), request.headers.get("content-type", "").split(";")[0]), invalidate_cache=getattr(request.app.state, "cache", None))


@router.put("/admin/skus/{sku_id}/gallery")
async def update_gallery(sku_id: SkuId, payload: UpdateGallery, request: Request, owner: str = Depends(administrator)):
    if not request.app.state.settings.catalog_media_enabled:
        raise PlatformError("CATALOG_MEDIA_DISABLED", "图库尚未开放。", 503)
    return await write_operation(manager(request, owner).reorder(sku_id, payload), invalidate_cache=getattr(request.app.state, "cache", None))


@router.delete("/admin/skus/{sku_id}/images/{image_id}")
async def delete_image(sku_id: SkuId, image_id: ImageId, payload: VersionCommand, request: Request, owner: str = Depends(administrator)):
    if not request.app.state.settings.catalog_media_enabled:
        raise PlatformError("CATALOG_MEDIA_DISABLED", "图库尚未开放。", 503)
    return await write_operation(manager(request, owner).delete(sku_id, image_id, payload), invalidate_cache=getattr(request.app.state, "cache", None))


@router.get("/images/{image_id}")
async def image(image_id: ImageId, request: Request, owner: str = Depends(get_owner_id)):
    if not request.app.state.settings.catalog_media_enabled:
        raise PlatformError("RESOURCE_NOT_FOUND", "图片读取未开放。", 404)
    async def read():
        async with manager(request, owner).sessions() as session:
            record = await session.scalar(select(CatalogImage).where(CatalogImage.id == image_id))
        if record is None:
            raise PlatformError("RESOURCE_NOT_FOUND", "图片不存在或已移除。", 404)
        return await blocking_io(read_media, request.app.state.settings, record)
    gate = request.app.state.catalog_image_read_gate
    if gate.locked():
        raise PlatformError("CATALOG_MEDIA_BUSY", "图片读取繁忙，请稍后重试。", 429)
    async with gate:
        data = await write_operation(read())
    return Response(data, media_type="image/webp", headers={"Cache-Control": "private, no-store", "X-Content-Type-Options": "nosniff", "Content-Security-Policy": "default-src 'none'"})


@router.get("/admin/canonical-dictionary")
async def get_canonical_dictionary(request: Request, owner: str = Depends(administrator)):
    from zhanggui.catalog.canonical_dictionary import dictionary_summary
    return dictionary_summary()


@router.post("/admin/skus/{sku_id}/extract-specs")
async def extract_sku_specs(sku_id: SkuId, request: Request, owner: str = Depends(administrator)):
    from zhanggui.catalog.spec_extractor import extract_and_normalize_sku_specs
    body = {}
    try:
        raw = await request.body()
        if raw:
            body = await request.json()
    except Exception:
        body = {}
    extra_text = str(body.get("extra_text") or "")[:8000] if isinstance(body, dict) else ""

    async def run():
        async with manager(request, owner).sessions() as session:
            result = await extract_and_normalize_sku_specs(session, sku_id, extra_text=extra_text)
        if not result.get("found"):
            raise PlatformError("CATALOG_SKU_NOT_FOUND", "商品不存在。", 404)
        return result

    return await write_operation(run())


@router.post("/admin/skus/{sku_id}/apply-specs")
async def apply_sku_specs(sku_id: SkuId, request: Request, owner: str = Depends(administrator)):
    from sqlalchemy import text as sa_text
    from zhanggui.catalog.canonical_dictionary import resolve_canonical_key, normalize_spec_value
    import hashlib, json, uuid
    from datetime import datetime, timezone

    body = await request.json()
    if not isinstance(body, dict) or not isinstance(body.get("items"), list):
        raise PlatformError("INVALID_PAYLOAD", "请提供有效的规格提案列表。", 422)
    expected_version = body.get("expected_catalog_version")
    items = body["items"][:50]

    async def run():
        async with manager(request, owner).sessions() as session, session.begin():
            sku_row = (await session.execute(sa_text("""
                SELECT s.id, s.catalog_version, p.category_id
                FROM catalog_skus s
                JOIN catalog_products p ON p.id = s.product_id
                WHERE s.id = :id FOR UPDATE
            """), {"id": sku_id})).mappings().first()
            if not sku_row:
                raise PlatformError("CATALOG_SKU_NOT_FOUND", "商品不存在。", 404)
            if isinstance(expected_version, int) and sku_row["catalog_version"] != expected_version:
                raise PlatformError("CATALOG_VERSION_CONFLICT", "商品目录版本已变化，请重新读取后再提交。", 409)

            cat_id = sku_row["category_id"]
            applied = 0
            for item in items:
                if not isinstance(item, dict):
                    continue
                raw_key = str(item.get("raw_key") or item.get("display_label") or "").strip()[:128]
                raw_val = str(item.get("normalized_value") or item.get("raw_value") or "").strip()[:512]
                if not raw_key or not raw_val:
                    continue
                ckey = str(item.get("canonical_key") or "").strip()[:64]
                label = str(item.get("display_label") or raw_key).strip()[:128]
                if not ckey:
                    defn, _ = resolve_canonical_key(raw_key, cat_id)
                    if defn:
                        ckey = defn.canonical_key
                        label = defn.display_label
                if not ckey:
                    continue
                norm_val, unit = normalize_spec_value(ckey, raw_val)
                attr_id = f"dyn-{cat_id[:20]}-{ckey[:36]}"
                await session.execute(sa_text("""
                    INSERT IGNORE INTO catalog_spec_attributes
                    (id, category_id, `key`, label, value_type, canonical_unit, filterable, comparable, display_order)
                    VALUES (:id, :cat, :key, :label, 'text', :unit, 1, 1, 90)
                """), {"id": attr_id, "cat": cat_id, "key": ckey[:64], "label": label, "unit": unit})
                await session.execute(sa_text("""
                    INSERT INTO catalog_spec_values
                    (sku_id, attribute_id, canonical_key, raw_key, match_method, confidence, quality,
                     numeric_value, text_value, boolean_value, raw_value, raw_unit,
                     source_title, source_url, source_document_sha256, source_excerpt, page_start, page_end)
                    VALUES
                    (:sid, :aid, :ckey, :rkey, :method, :conf, 'known',
                     NULL, :tval, NULL, :rval, :unit,
                     '动态语义归一核验', :surl, NULL, :excerpt, NULL, NULL)
                    ON DUPLICATE KEY UPDATE
                        canonical_key = VALUES(canonical_key),
                        raw_key = VALUES(raw_key),
                        match_method = VALUES(match_method),
                        confidence = VALUES(confidence),
                        quality = 'known',
                        text_value = VALUES(text_value),
                        raw_value = VALUES(raw_value),
                        raw_unit = VALUES(raw_unit),
                        source_excerpt = VALUES(source_excerpt)
                """), {
                    "sid": sku_id,
                    "aid": attr_id,
                    "ckey": ckey,
                    "rkey": raw_key,
                    "method": str(item.get("match_method") or "manual")[:32],
                    "conf": float(item.get("confidence") or 1.0),
                    "tval": norm_val[:255],
                    "rval": raw_val[:512],
                    "unit": unit,
                    "surl": item.get("source_url") or None,
                    "excerpt": str(item.get("source_excerpt") or "")[:2000] or None,
                })
                applied += 1

            new_ver = sku_row["catalog_version"] + 1
            await session.execute(sa_text("UPDATE catalog_skus SET catalog_version = :v WHERE id = :id"), {"v": new_ver, "id": sku_id})
            audit_id = uuid.uuid4().hex
            summary = json.dumps({"sku_id": sku_id, "applied_specs": applied, "catalog_version": new_ver}, ensure_ascii=False)
            await session.execute(sa_text("""
                INSERT INTO admin_audit_logs
                (id, actor_owner_id, action, target_type, target_id, command_ref, request_hash, summary_json, created_at)
                VALUES (:id, :actor, 'catalog.spec.review', 'catalog_sku', :sid, :cmd, :rhash, :summary, :now)
            """), {
                "id": audit_id,
                "actor": owner,
                "sid": sku_id,
                "cmd": f"dyn-spec-{audit_id[:12]}",
                "rhash": hashlib.sha256(summary.encode()).hexdigest(),
                "summary": summary,
                "now": datetime.now(timezone.utc).replace(tzinfo=None),
            })
            return {"sku_id": sku_id, "applied": applied, "catalog_version": new_ver}

    return await write_operation(run(), invalidate_cache=getattr(request.app.state, "cache", None))
