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
