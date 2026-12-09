from sqlalchemy import exists, select, tuple_

from zhanggui.core.errors import PlatformError
from zhanggui.knowledge.ingestion.models import KnowledgeDocument, KnowledgeDocumentRelation, KnowledgeRevision, KnowledgeSource


def relation_fields(chunk):
    if not chunk.relation_type:
        return {}
    return {'relationType': chunk.relation_type, 'targetDocumentId': chunk.target_document_id,
            'targetRevisionId': chunk.target_revision_id, 'effectiveScope': chunk.effective_scope}


async def validate_relations(session, citations, *, lock=False):
    governed = [item for item in citations if item.get('relationType')]
    if not governed:
        return
    pairs = {(item['documentId'], item['revisionId']) for item in governed}
    pairs.update((item['targetDocumentId'], item['targetRevisionId']) for item in governed)
    published = select(KnowledgeDocument.id, KnowledgeRevision.id).join(
        KnowledgeRevision, KnowledgeDocument.published_revision_id == KnowledgeRevision.id).where(
        tuple_(KnowledgeDocument.id, KnowledgeRevision.id).in_(sorted(pairs)), KnowledgeRevision.status == 'published',
        KnowledgeRevision.document_id == KnowledgeDocument.id, exists().where(KnowledgeSource.published_sha256 == KnowledgeDocument.id))
    required = {(item['documentId'], item['targetDocumentId'], item['relationType'], item.get('effectiveScope')) for item in governed}
    rel = KnowledgeDocumentRelation
    edges = select(rel.source_doc_id, rel.target_doc_id, rel.relation_type, rel.effective_scope).where(
        tuple_(rel.source_doc_id, rel.target_doc_id).in_({(source, target) for source, target, _, _ in required}),
        rel.status == 'active', rel.relation_type.in_(('errata', 'supplements')))
    if lock:
        published, edges = published.with_for_update(), edges.with_for_update()
    if set((await session.execute(published)).tuples()) != pairs or not required.issubset(set((await session.execute(edges)).tuples())):
        raise PlatformError('KNOWLEDGE_SCOPE_CHANGED', '补充资料的发布版本、适用条件或挂载关系已变化，请重新查询。', 409)
