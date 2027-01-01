import hashlib
import logging
import uuid
import re
from decimal import Decimal

from sqlalchemy import exists, or_, select
from zhanggui.knowledge.visibility import readable_ids
from sqlalchemy.exc import IntegrityError

from zhanggui.admin.audit import append_audit
from zhanggui.admin.authorization import require_transaction_permission
from zhanggui.catalog.media import public_image, remove_media, transcode, write_media
from zhanggui.catalog.media_models import CatalogAdminCommand, CatalogGallery, CatalogImage
from zhanggui.catalog.models import Category, DocumentLink, Product, Sku, SpecAttribute, SpecValue
from zhanggui.knowledge.ingestion.models import KnowledgeDocument, KnowledgeRevision, KnowledgeSource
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
                await require_transaction_permission(session, self.settings, self.owner, "catalog.manage")
                prior = await session.get(CatalogAdminCommand, (self.owner, payload.idempotency_key))
                if prior:
                    check_idempotency(prior.request_hash, digest)
                    return prior.result_json
                result = await mutate(session, created, removed)
                session.add(CatalogAdminCommand(owner_id=self.owner, idempotency_key=payload.idempotency_key,
                    operation=operation, request_hash=digest, result_json=result))
                if self.settings.admin_governance_enabled:
                    append_audit(session, actor=self.owner, action=operation, target_type="catalog_sku",
                        target_id=result["sku_id"], command_ref=payload.idempotency_key, request_hash=digest,
                        summary={"catalog_version": result["catalog_version"]})
            committed = True
            for key in removed:
                try:
                    await blocking_io(remove_media, self.settings, key)
                except (OSError, PlatformError):
                    logger.warning("catalog.image.cleanup_pending")
            return result
        except IntegrityError:
            async with self.sessions() as session:
                await require_transaction_permission(session, self.settings, self.owner, "catalog.manage")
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

    async def review_spec(self, identifier, attribute_id, payload):
        async def mutate(session, created, removed):
            sku = await self.locked_sku(session, identifier, payload.expected_version)
            product = await session.get(Product, sku.product_id)
            attribute = await session.get(SpecAttribute, attribute_id)
            if not attribute or attribute.category_id != product.category_id or attribute.canonical_unit != payload.unit:
                raise PlatformError('CATALOG_SPEC_CHANGED', '规格定义或单位已变化，请重新核对。', 409)
            value = payload.value
            valid = (attribute.value_type == 'boolean' and isinstance(value, bool)
                     or attribute.value_type == 'text' and isinstance(value, str) and 0 < len(value.strip()) <= 255
                     or attribute.value_type == 'number' and isinstance(value, str) and re.fullmatch(r'-?[0-9]{1,16}(?:\.[0-9]{1,8})?', value))
            if not valid:
                raise PlatformError('CATALOG_SPEC_INVALID', '规格值与类目定义不符。', 422)
            record = await session.get(SpecValue, (identifier, attribute_id))
            if record is None:
                record = SpecValue(sku_id=identifier, attribute_id=attribute_id)
                session.add(record)
            record.quality = 'known'
            record.numeric_value = Decimal(value) if attribute.value_type == 'number' else None
            record.text_value = value.strip() if attribute.value_type == 'text' else None
            record.boolean_value = value if attribute.value_type == 'boolean' else None
            record.raw_value = str(value)
            record.raw_unit = payload.unit
            record.source_title, record.source_url = payload.source_title.strip(), payload.source_url
            record.source_excerpt, record.source_document_sha256 = payload.excerpt.strip(), None
            record.page_start = record.page_end = payload.page
            sku.catalog_version += 1
            return {'sku_id': sku.id, 'catalog_version': sku.catalog_version}
        return await self.command('catalog.spec.review', payload, mutate, {'sku_id': identifier, 'attribute_id': attribute_id})

    async def review_document(self, identifier, link_id, payload):
        async def mutate(session, created, removed):
            sku = await self.locked_sku(session, identifier, payload.expected_version)
            link = await session.scalar(select(DocumentLink).where(DocumentLink.id == link_id, DocumentLink.sku_id == identifier).with_for_update())
            if not link or not link.document_id:
                raise PlatformError('CATALOG_DOCUMENT_NOT_LINKED', '请先核对该型号与归档文档的对应。', 409)
            revision = await session.scalar(select(KnowledgeRevision.id).join(KnowledgeDocument, KnowledgeDocument.id == KnowledgeRevision.document_id).where(
                KnowledgeDocument.id == link.document_id, KnowledgeDocument.published_revision_id == payload.revision_id,
                KnowledgeDocument.id.in_(readable_ids(self.owner)),
                or_(link.source_document_sha256 is None, KnowledgeDocument.sha256 == link.source_document_sha256),
                KnowledgeRevision.id == payload.revision_id, KnowledgeRevision.status == 'published',
                KnowledgeRevision.collection_name == self.settings.knowledge_ingest_collection,
                KnowledgeRevision.embedding_model == self.settings.knowledge_embedding_model,
                exists().where(KnowledgeSource.published_sha256 == link.document_id)).with_for_update())
            if not revision:
                raise PlatformError('CATALOG_EVIDENCE_CHANGED', '当前发布版本或可用来源已变化，请刷新后核对。', 409)
            link.revision_id, link.confirmed = revision, True
            sku.catalog_version += 1
            return {'sku_id': identifier, 'catalog_version': sku.catalog_version}
        return await self.command('catalog.document.review', payload, mutate, {'sku_id': identifier, 'link_id': link_id})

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
