from sqlalchemy import exists, select, tuple_

from zhanggui.core.errors import PlatformError
from zhanggui.knowledge.visibility import readable_ids
from zhanggui.knowledge.ingestion.models import KnowledgeDocument, KnowledgeDocumentRelation, KnowledgeRevision, KnowledgeSource


def relation_fields(chunk):
    if not chunk.relation_type:
        return {}
    return {'relationType': chunk.relation_type, 'targetDocumentId': chunk.target_document_id,
            'targetRevisionId': chunk.target_revision_id, 'effectiveScope': chunk.effective_scope}


def evidence_references(value):
    """仅遍历已知证据容器，避免把表格行或用户输入解释成文档。"""
    if isinstance(value, list):
        for item in value:
            yield from evidence_references(item)
    elif isinstance(value, dict):
        if "documentId" in value:
            yield value
        elif "document_id" in value and "revision_id" in value:
            yield {"documentId": value["document_id"], "revisionId": value["revision_id"]}
        for key in ("block", "blocks", "citation", "citations", "figures", "result", "capability_results",
                    "data", "service_context", "manuals", "knowledge_scope", "evidence", "documents", "options", "pending_action",
                    "retained", "knowledge", "delivery", "_evidence"):
            if key in value:
                yield from evidence_references(value[key])


async def validate_relations(session, citations, *, lock=False, owner_id=None):
    if owner_id is not None and citations:
        required_pairs = {(item.get("documentId"), item.get("revisionId")) for item in citations}
        required_pairs.update((item.get("targetDocumentId"), item.get("targetRevisionId"))
                              for item in citations if item.get("relationType"))
        if any(not doc or not rev for doc, rev in required_pairs):
            raise PlatformError("KNOWLEDGE_SCOPE_CHANGED", "缺少原资料修订，无法核对引用。", 409)
        statement = select(KnowledgeDocument.id, KnowledgeDocument.published_revision_id).where(
            KnowledgeDocument.id.in_(readable_ids(owner_id)),
            tuple_(KnowledgeDocument.id, KnowledgeDocument.published_revision_id).in_(sorted(required_pairs)))
        if lock:
            statement = statement.with_for_update()
        if set((await session.execute(statement)).tuples()) != required_pairs:
            raise PlatformError("KNOWLEDGE_SCOPE_CHANGED", "资料访问范围或发布修订已变化。", 409)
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
