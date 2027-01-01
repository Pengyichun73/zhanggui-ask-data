import hashlib
import json
from collections import defaultdict

from pydantic import TypeAdapter, ValidationError
from sqlalchemy.exc import SQLAlchemyError
from sqlalchemy.ext.asyncio import AsyncSession

from zhanggui.catalog.models import SpecAttribute, SpecValue
from zhanggui.catalog.quality import readable_document, readable_sku, readable_specification
from zhanggui.catalog.repository import CatalogRepository
from zhanggui.catalog.schemas import AttributeData, CatalogQuery, SpecFilter, ValueData, vendor_url
from zhanggui.core.errors import PlatformError


class CatalogService:
    def __init__(self, session: AsyncSession, media_enabled: bool = False, *, owner_id: str = ""):
        self.repository = CatalogRepository(session, owner_id)
        self.media_enabled = media_enabled

    async def images(self, identifiers):
        if not self.media_enabled or not identifiers:
            return {}
        from zhanggui.catalog.media import public_image
        from zhanggui.catalog.media_models import CatalogGallery, CatalogImage
        from sqlalchemy import select

        session = self.repository.session
        defaults = {gallery.sku_id: gallery.default_image_id for gallery in (await session.scalars(select(CatalogGallery).where(CatalogGallery.sku_id.in_(identifiers)))).all()}
        rows = (await session.scalars(select(CatalogImage).where(CatalogImage.sku_id.in_(identifiers)).order_by(CatalogImage.sort_order, CatalogImage.id).limit(1201))).all()
        result = defaultdict(list)
        for image in rows:
            result[image.sku_id].append(public_image(image, defaults.get(image.sku_id, "")))
        if len(rows) > 1200 or any(len(values) > 12 or sum(image["isDefault"] for image in values) != 1 for values in result.values()) or set(defaults) != set(result):
            raise ValueError("Stored gallery default or size is invalid")
        return result

    async def semantic_tags(self, identifiers: list[str]) -> dict[str, list[dict]]:
        if not identifiers:
            return {}
        from sqlalchemy import bindparam, text

        try:
            stmt = text("""
                SELECT st.sku_id, st.tag_key, t.tag_group, t.display_label, st.source_excerpt
                FROM catalog_sku_tags st
                JOIN catalog_semantic_tags t ON t.tag_key = st.tag_key
                WHERE st.sku_id IN :sku_ids AND t.status = 'active'
                ORDER BY FIELD(t.tag_group, 'feature', 'scene', 'accessory', 'audience'), st.id
            """).bindparams(bindparam("sku_ids", expanding=True))
            rows = (await self.repository.session.execute(stmt, {"sku_ids": identifiers})).mappings().all()
        except SQLAlchemyError:
            # Graceful fallback when migration 0021 has not yet been applied
            return {}
        grouped: dict[str, list[dict]] = defaultdict(list)
        for r in rows:
            grouped[r["sku_id"]].append({
                "tag_key": r["tag_key"],
                "tag_group": r["tag_group"],
                "display_label": r["display_label"],
                "source_excerpt": r["source_excerpt"],
            })
        return grouped

    @staticmethod
    def with_images(card, images):
        default = next((image for image in images if image["isDefault"]), None)
        if default:
            card = {**card, "image_path": default["url"], "image_source_url": default["sourceUrl"], "image_license": default["license"]}
        return {**card, "images": images}

    @staticmethod
    def attribute(item: SpecAttribute):
        return AttributeData.model_validate({field: getattr(item, field) for field in AttributeData.model_fields}).model_dump()

    @staticmethod
    def specification(attribute: SpecAttribute, value: SpecValue | None, evidence_sources=None, description=""):

        data = CatalogService.attribute(attribute)
        if value is not None:
            raw = {field: getattr(value, field, None) for field in ValueData.model_fields}
            link = (evidence_sources or {}).get(value.attribute_id)
            has_published_evidence = link is not None
            has_source_url = bool(value.source_url and not value.source_document_sha256)
            is_description_excerpt = bool(value.source_excerpt and value.source_excerpt.strip()
                and value.source_excerpt in (description or "") and not value.source_document_sha256 and not value.source_url)
            linked_fingerprints = set()
            linked_urls = set()
            if link is not None:
                linked_fingerprints.update(filter(None, (
                    getattr(link, "source_document_sha256", None),
                    getattr(link, "document_id", None),
                )))
                if getattr(link, "source_url", None):
                    linked_urls.add(link.source_url)
            source_conflict = bool(
                (value.source_document_sha256 and (
                    link is None or value.source_document_sha256 not in linked_fingerprints
                ))
                or (value.source_url and linked_urls and value.source_url not in linked_urls)
            )
            if source_conflict or (value.quality == "known" and not (link or has_source_url or is_description_excerpt)):
                missing = CatalogService.specification(attribute, None)
                if source_conflict:
                    missing.update({
                        "evidence_origin": "blocked",
                        "evidence_status": "blocked",
                        "evidence_conflict": True,
                        "conflict_reason": "规格来源修订与当前商品已发布资料不一致或已失效",
                    })
                return missing
            try:
                if is_description_excerpt and raw.get("quality") == "known":
                    raw_check = {**raw, "source_title": raw.get("source_title") or "商品目录简介",
                                 "evidence_origin": "description_excerpt"}
                    checked = ValueData.model_validate(raw_check)
                else:
                    checked = ValueData.model_validate(readable_specification(raw))
            except ValueError:
                return CatalogService.specification(attribute, None)
            actual = {"number": checked.numeric_value, "text": checked.text_value, "boolean": checked.boolean_value}[attribute.value_type]
            if checked.quality == "known" and actual is None:
                return CatalogService.specification(attribute, None)
            evidence_origin = "unknown"
            conflict_reason = None
            if source_conflict:
                evidence_origin = "blocked"
                conflict_reason = "规格来源修订与当前商品已发布资料不一致或已失效"
            elif checked.quality == "not_applicable":
                evidence_origin = "not_applicable"
            elif checked.quality == "known" and has_published_evidence:
                evidence_origin = "published_document"
            elif checked.quality == "known" and has_source_url:
                evidence_origin = "catalog_source"
            elif checked.quality == "known" and is_description_excerpt:
                evidence_origin = "description_excerpt"
            evidence_status = {
                "published_document": "verified",
                "catalog_source": "contextual",
                "description_excerpt": "contextual",
                "not_applicable": "not_applicable",
                "unknown": "missing",
                "blocked": "blocked",
            }[evidence_origin]
            serialized_value = None
            if evidence_origin != "blocked" and checked.quality == "known" and actual is not None:
                serialized_value = (
                    format(actual, "f")
                    if attribute.value_type == "number" and not isinstance(actual, str)
                    else actual
                )
            data.update({"quality": "unknown" if evidence_origin == "blocked" else checked.quality, "value": serialized_value,
                         "raw_value": checked.raw_value, "raw_unit": checked.raw_unit, "source_title": checked.source_title,
                         "source_url": checked.source_url, "source_excerpt": checked.source_excerpt,
                         "page_start": checked.page_start, "page_end": checked.page_end,
                         "evidence_origin": evidence_origin, "evidence_status": evidence_status,
                         "evidence_conflict": evidence_origin == "blocked",
                         "evidence_preview_available": has_published_evidence, "conflict_reason": conflict_reason})
            if checked.quality == "known" and link:
                data["source_document_sha256"] = link.source_document_sha256 or link.document_id
                data["revision_short"] = link.revision_id[:12]
                data["evidence_link_id"] = link.id
            elif is_description_excerpt:
                data["source_document_sha256"] = None
        else:
            data.update({"quality": "unknown", "value": None, "source_title": None, "source_url": None,
                         "source_excerpt": None, "page_start": None, "page_end": None, "raw_value": None, "raw_unit": None,
                         "evidence_origin": "unknown", "evidence_status": "missing",
                         "evidence_conflict": False, "evidence_preview_available": False})
        return data

    @staticmethod
    def card(row, specifications, document_count):
        sku, product, category = row
        checked = readable_sku(sku)
        return {"sku_id": sku.id, "name": product.name, "brand": product.brand, "model_code": sku.model_code,
                "category_id": category.id, "category_name": category.name, "catalog_version": sku.catalog_version,
                "image_path": checked.image_path, "image_source_url": checked.image_source_url, "image_license": checked.image_license,
                "source_title": checked.source_title, "source_url": checked.source_url, "source_note": checked.source_note,
                "specifications": specifications, "document_count": document_count, "data_kind": "curated_reference"}

    async def categories(self, domain: str | None = None):
        categories, attributes = await self.repository.categories()
        return {"items": [{"id": item.id, "name": item.name, "slug": item.slug, "parent_id": item.parent_id,
                           "attributes": [self.attribute(attribute) for attribute in attributes if attribute.category_id == item.id]}
                          for item in categories], "facets": await self.repository.facets(categories, domain)}

    async def list_skus(self, query: CatalogQuery, summary_attributes=()):
        try:
            filters = TypeAdapter(list[SpecFilter]).validate_python(json.loads(query.filters))
        except (ValueError, ValidationError):
            raise PlatformError("INVALID_CATALOG_FILTER", "规格筛选结构无效。", 422) from None
        if len(filters) > 10 or len({(item.attribute_id, item.operator) for item in filters}) != len(filters):
            raise PlatformError("INVALID_CATALOG_FILTER", "规格筛选最多10项，且不能重复同一属性和操作。", 422)
        rows, total = await self.repository.list_skus(query, filters)
        identifiers = [row[0].id for row in rows]
        evidence_sources = await self.repository.published_evidence_sources(identifiers)
        specifications = defaultdict(list)
        products = {row[0].id: row[1] for row in rows}
        for value, attribute in await self.repository.specifications(identifiers):
            if attribute.category_id != products[value.sku_id].category_id:
                continue
            specifications[value.sku_id].append(self.specification(attribute, value, evidence_sources.get(value.sku_id), products[value.sku_id].description))
        documents = defaultdict(int)
        for document in await self.repository.documents(identifiers):
            documents[document.sku_id] += 1
        images = await self.images(identifiers)
        tags_map = await self.semantic_tags(identifiers)
        if summary_attributes:
            rank = {key: index for index, key in enumerate(summary_attributes)}
            for specs in specifications.values():
                specs.sort(key=lambda spec: rank.get(spec['id'], len(rank)))
        return {"items": [{**self.with_images(self.card(row, specifications[row[0].id][:4], documents[row[0].id]), images.get(row[0].id, [])), "semantic_tags": tags_map.get(row[0].id, [])} for row in rows],
                "total": total, "limit": query.limit, "offset": query.offset}

    async def get_sku(self, identifier: str, governance_enabled: bool = False):
        row = await self.repository.get_sku(identifier)
        if row is None:
            raise PlatformError("CATALOG_SKU_NOT_FOUND", "商品不存在或未登记。", 404)
        attributes, values, legacy = await self.repository.details(identifier)
        evidence_sources = await self.repository.published_evidence_sources([identifier])
        specifications = [self.specification(attribute, values.get(attribute.id), evidence_sources.get(identifier), row[1].description) for attribute in attributes]
        documents = await self.repository.documents([identifier])
        card = self.with_images(self.card(row, specifications, len(documents)), (await self.images([identifier])).get(identifier, []))
        tags = (await self.semantic_tags([identifier])).get(identifier, [])
        evidence = await self.decision_evidence(documents, governance_enabled)
        return {**card,
                "semantic_tags": tags,
                'decision_evidence': evidence,
                "description": row[1].description, "series": row[1].series, "variant_label": row[0].variant_label,
                "legacy_links": [{"source_system": item.source_system, "source_sku_id": item.source_sku_id,
                                  "basis": item.basis, "demo_mapping": item.demo_mapping} for item in legacy]}

    async def decision_evidence(self, links, governance_enabled):
        from sqlalchemy import select
        from zhanggui.knowledge.ingestion.models import KnowledgeDocument, KnowledgeDocumentRelation, KnowledgeSource

        from zhanggui.knowledge.visibility import readable_ids

        targets = {link.document_id for link in links if link.document_id}
        session = self.repository.session
        related = defaultdict(list)
        ids = set(targets)
        if targets and governance_enabled:
            edges = (await session.scalars(select(KnowledgeDocumentRelation).where(
                KnowledgeDocumentRelation.target_doc_id.in_(targets),
                KnowledgeDocumentRelation.source_doc_id.in_(readable_ids(self.repository.owner_id)), KnowledgeDocumentRelation.status == 'active'
            ).order_by(KnowledgeDocumentRelation.id))).all()
            for edge in edges:
                ids.add(edge.source_doc_id)
                related[edge.target_doc_id].append((edge.source_doc_id, edge.relation_type, edge.effective_scope, edge.summary, edge.priority))
        revisions = dict((await session.execute(select(KnowledgeDocument.id, KnowledgeDocument.published_revision_id)
            .where(KnowledgeDocument.id.in_(ids)))).all()) if ids else {}
        available = set(await session.scalars(select(KnowledgeSource.published_sha256).distinct()
            .where(KnowledgeSource.published_sha256.in_(ids)))) if ids else set()
        result = []
        for link in links:
            evidence = [link.title, link.document_id, link.revision_id, link.source_url, link.source_document_sha256,
                        link.basis, link.confirmed, revisions.get(link.document_id), link.document_id in available,
                        [(edge, revisions.get(edge[0]), edge[0] in available) for edge in related[link.document_id]]]
            digest = hashlib.sha256(json.dumps(evidence, ensure_ascii=False).encode()).hexdigest()
            result.append({'id': link.id, 'title': link.title, 'revision': link.revision_id, 'fingerprint': digest})
        return result

    async def documents(self, identifier: str):
        if await self.repository.get_sku(identifier) is None:
            raise PlatformError("CATALOG_SKU_NOT_FOUND", "商品不存在或未登记。", 404)
        return {"items": [{"id": item.id, "title": item.title, "source_url": vendor_url(item.source_url),
                           "basis": item.basis, "archive_state": "linked_unchecked" if item.document_id else "unlinked",
                           "original_available": False, "confirmed": readable_document(item).confirmed} for item in await self.repository.documents([identifier])]}


def translate_catalog_error(error: Exception) -> PlatformError:
    if isinstance(error, SQLAlchemyError):
        code = getattr(getattr(error, "orig", None), "args", (None,))[0]
        if code == 1146:
            return PlatformError("CATALOG_SCHEMA_UNAVAILABLE", "商品目录结构尚未迁移，请由维护者显式准备目录数据。", 503)
        return PlatformError("CATALOG_DEPENDENCY_UNAVAILABLE", "商品目录暂时不可读取，请稍后重试。", 503)
    return PlatformError("CATALOG_DATA_INVALID", "目录事实或来源数据未通过校验，请联系维护者核对。", 503)
