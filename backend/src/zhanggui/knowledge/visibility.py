from __future__ import annotations

from typing import Any, Literal

from sqlalchemy import or_, select

from zhanggui.core.errors import PlatformError
from zhanggui.knowledge.ingestion.models import KnowledgeDocument, KnowledgeRevision, KnowledgeUploadJob, KnowledgeVisibility

DocumentVisibility = Literal["public", "private"]


def uploaded_ids(owner_id: str):
    # 仅原始发布者可据上传记录认领，复用命中不产生新的所有权。
    return select(KnowledgeUploadJob.result_doc_id).where(
        KnowledgeUploadJob.created_by == owner_id, KnowledgeUploadJob.result_doc_id.is_not(None),
        KnowledgeUploadJob.status == "published", KnowledgeUploadJob.deduplicated.is_(False),
    ).correlate(None)


def readable_ids(owner_id: str, *, managing: bool = False):
    statement = select(KnowledgeDocument.id).join(
        KnowledgeRevision, KnowledgeRevision.id == KnowledgeDocument.published_revision_id,
    ).where(KnowledgeRevision.document_id == KnowledgeDocument.id, KnowledgeRevision.status == "published")
    if not managing:
        public = select(KnowledgeVisibility.document_id).where(KnowledgeVisibility.visibility == "public").correlate(None)
        statement = statement.where(or_(KnowledgeDocument.id.in_(public), KnowledgeDocument.id.in_(uploaded_ids(owner_id))))
    return statement.correlate(None)


async def resolve_document_visibility(session: Any, document_id: str) -> tuple[DocumentVisibility, int]:
    row = await session.get(KnowledgeVisibility, document_id)
    return (row.visibility, row.version) if row else ("private", 1)


async def set_document_visibility(session: Any, document_id: str, visibility: DocumentVisibility,
                                  expected_version: int) -> tuple[DocumentVisibility, int]:
    # 锁文档行以串行化尚无权限行时的首次写入。发布指针与权限版本独立。
    if not await session.get(KnowledgeDocument, document_id, with_for_update=True):
        raise PlatformError("RESOURCE_NOT_FOUND", "未找到该文档。", 404)
    row = await session.get(KnowledgeVisibility, document_id, with_for_update=True)
    current, version = (row.visibility, row.version) if row else ("private", 1)
    if version != expected_version:
        raise PlatformError("VERSION_CONFLICT", "文档可见范围已更新，请重新核对。", 409)
    if visibility == current:
        return current, version
    if row:
        row.visibility, row.version = visibility, version + 1
    else:
        session.add(KnowledgeVisibility(document_id=document_id, visibility=visibility, version=version + 1))
    return visibility, version + 1


async def can_access_private_document(request: Any, owner_id: str, document_id: str) -> bool:
    from zhanggui.api.routes.knowledge_uploads import can_manage_knowledge
    if await can_manage_knowledge(request, owner_id):
        return True
    if not owner_id or not request.app.state.session_factory:
        return False
    async with request.app.state.session_factory() as session:
        return bool(await session.scalar(uploaded_ids(owner_id).where(KnowledgeUploadJob.result_doc_id == document_id)))
