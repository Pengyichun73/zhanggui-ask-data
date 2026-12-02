from typing import Literal

from fastapi import APIRouter, Depends, Query, Request

from zhanggui.api.dependencies import get_owner_id
from zhanggui.core.errors import PlatformError


router = APIRouter(prefix="/knowledge", tags=["knowledge"])


def _repository(request: Request):
    from zhanggui.knowledge.ingestion.repository import IngestionRepository

    factory = request.app.state.session_factory
    if factory is None:
        raise PlatformError("DEPENDENCY_UNAVAILABLE", "文档状态需要平台数据库连接。", 503)
    return IngestionRepository(factory)


@router.get("/documents")
async def documents(
    request: Request,
    limit: int = Query(20, ge=1, le=100),
    offset: int = Query(0, ge=0),
    status: Literal["queued", "parsing", "chunking", "embedding", "indexing", "published", "failed", "needs_ocr"] | None = None,
    owner_id: str = Depends(get_owner_id),
):
    return await _repository(request).list_documents(limit=limit, offset=offset, status=status)


@router.get("/documents/{document_id}")
async def document_detail(document_id: str, request: Request, owner_id: str = Depends(get_owner_id)):
    document = await _repository(request).get_document(document_id)
    if document is None:
        raise PlatformError("RESOURCE_NOT_FOUND", "未找到这份知识文档。", 404)
    return document


@router.get("/ingestion")
async def ingestion_summary(request: Request, owner_id: str = Depends(get_owner_id)):
    summary = await _repository(request).summary()
    return {
        **summary,
        "enabled": request.app.state.settings.knowledge_ingest_enabled,
        "scan_interval_seconds": request.app.state.settings.knowledge_scan_interval_seconds,
        "parser": "pypdf_text",
        "embedding_model": request.app.state.settings.knowledge_embedding_model,
        "retrieval_mode": "dense",
        "source_mode": "read_only_directory",
    }
