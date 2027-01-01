from sqlalchemy import and_, exists, func, or_, select

from zhanggui.catalog.models import DocumentLink, SpecValue, SpecAttribute, Product, Sku
from zhanggui.knowledge.ingestion.models import KnowledgeDocument, KnowledgeRevision, KnowledgeSource
from zhanggui.knowledge.visibility import readable_ids
from zhanggui.catalog.schemas import DocumentData, SkuData


def readable_document(link):
    data = {field: getattr(link, field) for field in DocumentData.model_fields}
    if data['document_id'] is None and data['revision_id'] is None:
        data['confirmed'] = False
    return DocumentData.model_validate(data)


def readable_sku(sku):
    data = {field: getattr(sku, field) for field in SkuData.model_fields}
    try:
        return SkuData.model_validate(data)
    except ValueError:
        if data['image_path'] is None:
            raise
        return SkuData.model_validate({**data, 'image_path': None, 'image_source_url': None, 'image_license': None})


def readable_specification(value):
    if value["quality"] == "known" and not (
        value.get("source_title") and value.get("source_excerpt")
        and (value.get("source_url") or value.get("source_document_sha256"))
    ):
        return {**value, "quality": "unknown", "numeric_value": None, "text_value": None,
                "boolean_value": None, "raw_value": None, "raw_unit": None}
    return value


def readable_links(owner_id: str):
    return select(DocumentLink).join(KnowledgeDocument, KnowledgeDocument.id == DocumentLink.document_id).where(
        DocumentLink.confirmed.is_(True), DocumentLink.access_scope.in_(("public_catalog", "owner_scoped")),
        DocumentLink.revision_id == KnowledgeDocument.published_revision_id,
        KnowledgeDocument.id.in_(readable_ids(owner_id)),
        or_(DocumentLink.source_document_sha256.is_(None), DocumentLink.source_document_sha256 == KnowledgeDocument.sha256),
        exists().where(KnowledgeSource.published_sha256 == KnowledgeDocument.id))


def published_spec_links(owner_id: str | None = None):
    statement = (select(DocumentLink.id).select_from(DocumentLink)
            .join(KnowledgeDocument, KnowledgeDocument.id == DocumentLink.document_id)
            .join(KnowledgeRevision, KnowledgeRevision.id == DocumentLink.revision_id)
            .join(KnowledgeSource, KnowledgeSource.published_sha256 == KnowledgeDocument.id)
            .where(DocumentLink.sku_id == SpecValue.sku_id, DocumentLink.confirmed.is_(True),
                   KnowledgeRevision.document_id == KnowledgeDocument.id,
                   KnowledgeDocument.published_revision_id == KnowledgeRevision.id,
                   KnowledgeRevision.status == "published",
                   or_(DocumentLink.source_document_sha256.is_(None),
                       DocumentLink.source_document_sha256 == KnowledgeDocument.sha256),
                   or_(SpecValue.source_document_sha256 == KnowledgeDocument.sha256,
                       and_(SpecValue.source_document_sha256.is_(None),
                            func.length(func.trim(SpecValue.source_url)) > 0,
                            SpecValue.source_url == DocumentLink.source_url)))
            .correlate(SpecValue))
    if owner_id is not None:
        statement = statement.where(DocumentLink.access_scope.in_(("public_catalog", "owner_scoped")),
                                    KnowledgeDocument.id.in_(readable_ids(owner_id)))
    return statement


def located_specification(owner_id: str | None = None):
    return (
        SpecValue.quality == "known",
        func.length(func.trim(SpecValue.source_title)) > 0,
        func.length(func.trim(SpecValue.source_excerpt)) > 0,
        exists(select(SpecAttribute.id).select_from(SpecAttribute).join(Product, Product.category_id == SpecAttribute.category_id)
               .join(Sku, Sku.product_id == Product.id).where(Sku.id == SpecValue.sku_id, SpecAttribute.id == SpecValue.attribute_id,
               or_(and_(SpecAttribute.value_type == "number", SpecValue.numeric_value.is_not(None)),
                   and_(SpecAttribute.value_type == "boolean", SpecValue.boolean_value.is_not(None)),
                   and_(SpecAttribute.value_type == "text", func.length(func.trim(SpecValue.text_value)) > 0))).correlate(SpecValue)),
        published_spec_links(owner_id).with_only_columns(func.count(func.distinct(DocumentLink.revision_id))).scalar_subquery() == 1,
    )
