from collections import defaultdict

from sqlalchemy import exists, select

from zhanggui.catalog.models import DocumentLink, Product, Sku, SpecAttribute, SpecValue
from zhanggui.catalog.quality import readable_specification
from zhanggui.knowledge.ingestion.models import KnowledgeDocument, KnowledgeRevision, KnowledgeSource
from zhanggui.storage.models import PlatformRun


async def governance_page(session, settings, offset):
    rows = (await session.execute(select(Sku, Product.category_id).join(Product, Sku.product_id == Product.id)
        .order_by(Sku.id).offset(offset).limit(16))).all()
    page = rows[:15]
    ids = [sku.id for sku, _ in page]
    attributes = defaultdict(list)
    for attr in await session.scalars(select(SpecAttribute).where(SpecAttribute.category_id.in_({category for _, category in page})).order_by(SpecAttribute.display_order, SpecAttribute.id)):
        attributes[attr.category_id].append(attr)
    values = {}
    sku_spec_rows = defaultdict(list)
    for row in await session.scalars(select(SpecValue).where(SpecValue.sku_id.in_(ids))):
        q = readable_specification({
            "quality": row.quality,
            "source_title": row.source_title,
            "source_excerpt": row.source_excerpt,
            "source_url": row.source_url,
            "source_document_sha256": row.source_document_sha256,
        })["quality"]
        if q != "known" and row.quality == "known" and row.source_title and row.source_excerpt:
            q = "known"
        values[(row.sku_id, row.attribute_id)] = q
        sku_spec_rows[row.sku_id].append((row.attribute_id, q))
    documents = defaultdict(list)
    source_available = exists().where(KnowledgeSource.published_sha256 == KnowledgeDocument.id)
    statement = select(DocumentLink, KnowledgeDocument.published_revision_id, KnowledgeRevision.status,
        KnowledgeRevision.collection_name, KnowledgeRevision.embedding_model, source_available).outerjoin(
        KnowledgeDocument, KnowledgeDocument.id == DocumentLink.document_id).outerjoin(KnowledgeRevision,
        (KnowledgeRevision.id == DocumentLink.revision_id) & (KnowledgeRevision.document_id == DocumentLink.document_id)
    ).where(DocumentLink.sku_id.in_(ids)).order_by(DocumentLink.id)
    for link, current, status, collection, model, available in (await session.execute(statement)).all():
        if link.document_id is None:
            usable = bool(link.confirmed)
        else:
            usable = bool(link.confirmed and current and current == link.revision_id and available and status == 'published'
                          and collection == settings.knowledge_ingest_collection and model == settings.knowledge_embedding_model)
        documents[link.sku_id].append({'id': link.id, 'title': link.title, 'document_id': link.document_id, 'usable': usable,
                                       'revision_id': link.revision_id, 'current': current if available else None, 'basis': link.basis})

    observation = PlatformRun.result_json['selection_observation']
    events = (await session.scalars(select(observation).where(PlatformRun.status == 'completed',
        observation['sku_id'].as_string().in_(ids)).order_by(PlatformRun.created_at.desc(), PlatformRun.id.desc()).limit(100))).all()
    reported = defaultdict(list)
    for event in events:
        reported[event['sku_id']].append(event)
    attr_labels = {attr.id: attr.label for cat_attrs in attributes.values() for attr in cat_attrs}
    result = []
    for sku, category in page:
        counts = reported[sku.id]
        own_specs = sku_spec_rows[sku.id]
        if own_specs:
            known_count = sum(q == 'known' for _, q in own_specs)
            applicable_count = sum(q != 'not_applicable' for _, q in own_specs)
            missing = [{'id': attr_id, 'label': attr_labels.get(attr_id, attr_id),
                        'reports': sum(attr_id in event['missing_attributes'] for event in counts)}
                       for attr_id, q in own_specs if q == 'unknown']
        else:
            specs = attributes[category]
            known_count = sum(values.get((sku.id, attr.id)) == 'known' for attr in specs)
            applicable_count = sum(values.get((sku.id, attr.id)) != 'not_applicable' for attr in specs)
            missing = [{'id': attr.id, 'label': attr.label, 'reports': sum(attr.id in event['missing_attributes'] for event in counts)}
                       for attr in specs if values.get((sku.id, attr.id), 'unknown') == 'unknown']
        result.append({'sku_id': sku.id, 'model': sku.model_code, 'version': sku.catalog_version, 'missing': missing, 'documents': documents[sku.id],
                       'known': known_count,
                       'applicable': applicable_count,
                       'observations': len(counts), 'manual_misses': sum(event['manual_evidence_missing'] for event in counts),
                       'unresolved': sum(bool(event['manual_evidence_missing'] or event['missing_attributes']) for event in counts)})
    return {'items': result, 'more': len(rows) > len(page)}
