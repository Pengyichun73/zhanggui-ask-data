import hashlib
import logging
import uuid

from sqlalchemy import select
from sqlalchemy.exc import IntegrityError

from zhanggui.catalog.media import public_image, remove_media, transcode, write_media
from zhanggui.catalog.media_models import CatalogAdminCommand, CatalogGallery, CatalogImage
from zhanggui.catalog.models import Category, Product, Sku
from zhanggui.core.async_io import blocking_io
from zhanggui.core.errors import PlatformError
from zhanggui.unified.contracts import check_idempotency, request_hash

logger = logging.getLogger(__name__)


async def gallery_value(session, sku) -> dict:
    images = list((await session.scalars(select(CatalogImage).where(CatalogImage.sku_id == sku.id).order_by(CatalogImage.sort_order, CatalogImage.id))).all())
    gallery = await session.get(CatalogGallery, sku.id)
    if len(images) > 12 or bool(images) != bool(gallery) or gallery and gallery.default_image_id not in {image.id for image in images}:
        raise PlatformError("CATALOG_GALLERY_INVALID", "图库默认图或数量异常，请维护者核对。", 503)
    return {"sku_id": sku.id, "catalog_version": sku.catalog_version,
            "images": [public_image(image, gallery.default_image_id) for image in images]}


class CatalogManagement:
    def __init__(self, sessions, settings, owner):
        self.sessions, self.settings, self.owner = sessions, settings, owner

    async def command(self, operation, payload, mutate, extra=None):
        value = payload.model_dump(mode="json")
        digest = request_hash(operation, {**value, **(extra or {})})
        created, removed = [], []
        committed = False
        try:
            async with self.sessions() as session, session.begin():
                prior = await session.get(CatalogAdminCommand, (self.owner, payload.idempotency_key))
                if prior:
                    check_idempotency(prior.request_hash, digest)
                    return prior.result_json
                result = await mutate(session, created, removed)
                session.add(CatalogAdminCommand(owner_id=self.owner, idempotency_key=payload.idempotency_key,
                    operation=operation, request_hash=digest, result_json=result))
            committed = True
            for key in removed:
                try:
                    await blocking_io(remove_media, self.settings, key)
                except (OSError, PlatformError):
                    logger.warning("catalog.image.cleanup_pending")
            return result
        except IntegrityError:
            async with self.sessions() as session:
                prior = await session.get(CatalogAdminCommand, (self.owner, payload.idempotency_key))
                if prior:
                    check_idempotency(prior.request_hash, digest)
                    return prior.result_json
            raise PlatformError("CATALOG_WRITE_CONFLICT", "目录变更冲突，请刷新后核对，不会自动重试。", 409) from None
        finally:
            if not committed:
                if created:
                    logger.warning("catalog.image.commit_uncertain_files_retained")

    async def locked_sku(self, session, identifier, version):
        sku = await session.scalar(select(Sku).where(Sku.id == identifier).with_for_update())
        if sku is None:
            raise PlatformError("CATALOG_SKU_NOT_FOUND", "商品不存在。", 404)
        if sku.catalog_version != version:
            raise PlatformError("CATALOG_VERSION_CONFLICT", "目录已被更新，请刷新后重新核对。", 409)
        return sku

    async def create(self, payload):
        async def mutate(session, created, removed):
            if await session.get(Category, payload.category_id) is None:
                raise PlatformError("INVALID_CATALOG_CATEGORY", "只能使用已登记的真实类目。", 422)
            product = Product(id="product-" + uuid.uuid4().hex, category_id=payload.category_id,
                name=payload.name, brand=payload.brand, series=payload.series, description=payload.description)
            session.add(product)
            await session.flush()
            sku = Sku(id="sku-" + uuid.uuid4().hex, product_id=product.id, model_code=payload.model_code,
                variant_label=payload.variant_label, catalog_version=1, source_title=payload.source_title,
                source_url=payload.source_url, source_note=payload.source_note)
            session.add(sku)
            await session.flush()
            return {"sku_id": sku.id, "catalog_version": 1}
        return await self.command("catalog.create", payload, mutate)

    async def update(self, identifier, payload):
        async def mutate(session, created, removed):
            sku = await self.locked_sku(session, identifier, payload.expected_version)
            siblings = list((await session.scalars(select(Sku.id).where(Sku.product_id == sku.product_id))).all())
            if len(siblings) != 1:
                raise PlatformError("CATALOG_SHARED_PRODUCT", "此产品关联多个型号，当前单型号编辑器不修改共享资料。", 409)
            product = await session.get(Product, sku.product_id)
            for field in ("name", "brand", "series", "description"):
                setattr(product, field, getattr(payload, field))
            for field in ("model_code", "variant_label", "source_title", "source_url", "source_note"):
                setattr(sku, field, getattr(payload, field))
            sku.catalog_version += 1
            return {"sku_id": sku.id, "catalog_version": sku.catalog_version}
        return await self.command("catalog.update", payload, mutate, {"sku_id": identifier})

    async def upload(self, identifier, payload, data, content_type):
        async def mutate(session, created, removed):
            sku = await self.locked_sku(session, identifier, payload.expected_version)
            existing = await gallery_value(session, sku)
            if len(existing["images"]) >= 12:
                raise PlatformError("CATALOG_GALLERY_FULL", "每个型号最多12张图片。", 422)
            image_data, width, height = await blocking_io(transcode, data, content_type)
            image_id = uuid.uuid4().hex
            key = image_id + ".webp"
            created.append(key)
            await blocking_io(write_media, self.settings, key, image_data)
            image = CatalogImage(id=image_id, sku_id=sku.id, sort_order=len(existing["images"]), object_key=key,
                sha256=hashlib.sha256(image_data).hexdigest(), size_bytes=len(image_data), width=width, height=height,
                alt=payload.alt, source_url=payload.source_url, source_note=payload.source_note, license=payload.license, created_by=self.owner)
            session.add(image)
            await session.flush()
            if not existing["images"]:
                session.add(CatalogGallery(sku_id=sku.id, default_image_id=image.id))
                await session.flush()
            sku.catalog_version += 1
            return await gallery_value(session, sku)
        return await self.command("catalog.image.upload", payload, mutate,
            {"sku_id": identifier, "sha256": hashlib.sha256(data).hexdigest(), "content_type": content_type})

    async def reorder(self, identifier, payload):
        async def mutate(session, created, removed):
            sku = await self.locked_sku(session, identifier, payload.expected_version)
            images = list((await session.scalars(select(CatalogImage).where(CatalogImage.sku_id == identifier))).all())
            if {image.id for image in images} != set(payload.ordered_image_ids):
                raise PlatformError("CATALOG_GALLERY_CONFLICT", "图库已变化，排序必须包含当前全部图片。", 409)
            gallery = await session.get(CatalogGallery, identifier)
            if gallery is None:
                raise PlatformError("CATALOG_GALLERY_CONFLICT", "图库尚未建立。", 409)
            gallery.default_image_id = payload.default_image_id
            positions = {value: index for index, value in enumerate(payload.ordered_image_ids)}
            for image in images:
                image.sort_order = positions[image.id]
            sku.catalog_version += 1
            await session.flush()
            return await gallery_value(session, sku)
        return await self.command("catalog.gallery.update", payload, mutate, {"sku_id": identifier})

    async def delete(self, identifier, image_id, payload):
        async def mutate(session, created, removed):
            sku = await self.locked_sku(session, identifier, payload.expected_version)
            image = await session.get(CatalogImage, image_id)
            if image is None or image.sku_id != identifier:
                raise PlatformError("RESOURCE_NOT_FOUND", "未找到当前商品的这张图片。", 404)
            images = list((await session.scalars(select(CatalogImage).where(CatalogImage.sku_id == identifier).order_by(CatalogImage.sort_order, CatalogImage.id))).all())
            remaining = [value for value in images if value.id != image_id]
            gallery = await session.get(CatalogGallery, identifier)
            if gallery is None:
                raise PlatformError("CATALOG_GALLERY_CONFLICT", "图库状态异常，请刷新核对。", 409)
            if not remaining:
                await session.delete(gallery)
            elif gallery.default_image_id == image_id:
                gallery.default_image_id = remaining[0].id
            await session.flush()
            removed.append(image.object_key)
            await session.delete(image)
            for position, value in enumerate(remaining):
                value.sort_order = position
            sku.catalog_version += 1
            await session.flush()
            return await gallery_value(session, sku)
        return await self.command("catalog.image.delete", payload, mutate, {"sku_id": identifier, "image_id": image_id})
