import asyncio
import hmac
import re
import time
from pathlib import Path
from typing import Literal

from fastapi import APIRouter, Depends, Query, Request
from fastapi.responses import FileResponse, JSONResponse, Response
from sqlalchemy import select
from starlette.concurrency import run_in_threadpool

from zhanggui.api.dependencies import get_owner_id
from zhanggui.admin.authorization import require_transaction_permission
from zhanggui.api.routes.knowledge_uploads import can_manage_knowledge
from zhanggui.core.errors import PlatformError
from zhanggui.core.cache_invalidation import invalidate_catalog_knowledge_cache
from zhanggui.knowledge.ingestion.artifacts import Artifacts, file_hash, source_path
from zhanggui.knowledge.ingestion.models import KnowledgeSource
from zhanggui.knowledge.visual_evidence import (
    CitationPreviewRequest,
    build_citation_preview,
    read_knowledge_page_content,
)
from zhanggui.knowledge.originals import ORIGINAL_HEADERS, OriginalResponse, authorize_original, byte_range, open_original
from zhanggui.knowledge.originals import authorize_evidence, check_original_permission
from zhanggui.knowledge.figures import read_asset, signature as figure_signature, ticket, unavailable
from zhanggui.knowledge.ingestion.models import KnowledgeFigureAsset
from zhanggui.core.async_io import blocking_io


router = APIRouter(prefix="/knowledge", tags=["knowledge"])


async def allowed_figure(request, owner, run_id, figure_id, *, live=False):
    state = request.app.state
    if state.settings.environment == 'local' and any(request.headers.get(name) for name in ('x-zhanggui-subject', 'x-zhanggui-gateway-key')):
        raise PlatformError('ORIGINAL_FORBIDDEN', '公网图示读取需要独立认证身份。', 403)
    if not state.settings.knowledge_governance_read_enabled or not state.settings.knowledge_figures_enabled or not state.session_factory:
        raise unavailable()
    async with state.session_factory() as session:
        asset = await session.get(KnowledgeFigureAsset, figure_id)
        if not asset or asset.status != 'active':
            raise unavailable()
    await authorize_evidence(state.settings, state.session_factory, state.customer_session_factory, owner,
                             asset.document_id, asset.revision_id, run_id, figure=asset, live=live)
    return asset


@router.post('/figures/{figure_id}/presign')
async def renew_figure(figure_id: str, request: Request, run_id: str = Query(..., pattern=r'^[A-Za-z0-9_-]{1,128}$'),
                       owner: str = Depends(get_owner_id)):
    await allowed_figure(request, owner, run_id, figure_id)
    return ticket(request.app.state.settings, figure_id, run_id, owner)


@router.get('/figures/{figure_id}/content')
async def figure_content(figure_id: str, request: Request, expires: int, sig: str = Query(..., pattern=r'^[0-9a-f]{64}$'),
                         run_id: str = Query(..., pattern=r'^[A-Za-z0-9_-]{1,128}$'), owner: str = Depends(get_owner_id)):
    state = request.app.state
    if expires <= time.time() or not hmac.compare_digest(sig, figure_signature(state.settings, figure_id, run_id, owner, expires)):
        raise PlatformError('FIGURE_SIGNATURE_EXPIRED', '图示链接已失效，请重新获取。', 403)
    asset = await allowed_figure(request, owner, run_id, figure_id)
    async with state.original_gate:
        data = await blocking_io(read_asset, state.settings, asset)
    await allowed_figure(request, owner, run_id, figure_id)
    return Response(data, media_type=asset.mime_type, headers={'Cache-Control': 'private, no-store', 'X-Content-Type-Options': 'nosniff'})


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
    q: str | None = None,
    view: Literal["user", "admin"] = "user",
):
    managing = view == "admin" and await can_manage_knowledge(request, owner_id)
    if view == "admin" and not managing:
        raise PlatformError("FORBIDDEN", "需要知识管理权限。", 403)
    return await _repository(request).list_documents(limit=limit, offset=offset, status=status, q=q,
        reader=owner_id if view == "user" else None, managing=managing)


@router.get("/documents/{document_id}")
async def document_detail(document_id: str, request: Request, owner_id: str = Depends(get_owner_id),
                          view: Literal["user", "admin"] = "user"):
    managing = view == "admin" and await can_manage_knowledge(request, owner_id)
    if view == "admin" and not managing:
        raise PlatformError("FORBIDDEN", "需要知识管理权限。", 403)
    return await _repository(request).get_document(document_id, reader=owner_id if view == "user" else None,
                                                   managing=managing, include_visibility=view == "admin")


@router.api_route("/documents/{document_id}/original", methods=["GET", "HEAD"])
async def document_original(
    document_id: str, request: Request,
    revision_id: str = Query(..., pattern=r"^[0-9a-f]{64}$"),
    run_id: str = Query(..., pattern=r"^[A-Za-z0-9_-]{1,128}$"),
    owner_id: str = Depends(get_owner_id),
):
    state = request.app.state
    stream = None
    acquired = False
    headers = dict(ORIGINAL_HEADERS)
    try:
        if state.settings.environment == "local" and any(request.headers.get(name) for name in ("x-zhanggui-subject", "x-zhanggui-gateway-key")):
            raise PlatformError("ORIGINAL_FORBIDDEN", "公网原件读取需要独立认证身份，不能沿用本机演示身份。", 403)
        await authorize_original(state.settings, state.session_factory, state.customer_session_factory,
                                 owner_id, document_id, revision_id, run_id)
        if state.original_gate.locked():
            raise PlatformError("ORIGINAL_BUSY", "原件读取繁忙，请稍后再检查。", 429)
        await state.original_gate.acquire()
        acquired = True
        verification = asyncio.create_task(run_in_threadpool(open_original, state.settings.knowledge_original_dir,
                                                            document_id, state.settings.knowledge_original_max_bytes))
        try:
            stream, expected = await asyncio.shield(verification)
        except BaseException:
            acquired = False

            def discard(task):
                try:
                    opened, _ = task.result()
                    opened.close()
                except BaseException:
                    pass
                finally:
                    state.original_gate.release()

            verification.add_done_callback(discard)
            raise
        size = expected[2]
        etag = f'"{document_id}"'
        headers.update({"Accept-Ranges": "bytes", "ETag": etag, "Content-Type": "application/pdf",
                        "Content-Disposition": 'inline; filename="knowledge-original.pdf"'})
        await authorize_original(state.settings, state.session_factory, state.customer_session_factory,
                                 owner_id, document_id, revision_id, run_id)
        if request.method == "HEAD":
            headers["Content-Length"] = str(size)
            return Response(headers=headers)
        requested = request.headers.get("range")
        if request.headers.get("if-range") not in (None, etag):
            requested = None
        try:
            start, end = byte_range(requested, size)
        except PlatformError:
            headers["Content-Range"] = f"bytes */{size}"
            raise
        headers["Content-Length"] = str(end - start + 1)
        if requested is not None:
            headers["Content-Range"] = f"bytes {start}-{end}/{size}"
        response = OriginalResponse(stream, expected, start, end, headers, requested is not None, state.original_gate)
        stream = None
        acquired = False
        return response
    except PlatformError as error:
        headers.pop("Content-Length", None)
        headers.pop("Content-Type", None)
        headers.pop("Content-Disposition", None)
        headers["X-Zhanggui-Error"] = error.code
        if request.method == "HEAD":
            return Response(status_code=error.status_code, headers=headers)
        return JSONResponse({"error": {"code": error.code, "message": error.message}}, status_code=error.status_code, headers=headers)
    finally:
        if stream is not None:
            stream.close()
        if acquired:
            state.original_gate.release()


@router.get("/documents/{document_id}/admin-content")
async def document_admin_content(
    document_id: str,
    request: Request,
    page: int = Query(1, ge=1),
    owner_id: str = Depends(get_owner_id),
):
    if not await can_manage_knowledge(request, owner_id):
        raise PlatformError("FORBIDDEN", "仅知识管理员或超级管理员可查看原件内容。", 403)
    settings = request.app.state.settings
    if not re.fullmatch(r"[0-9a-f]{64}", document_id):
        raise PlatformError("RESOURCE_NOT_FOUND", "未找到该文档。", 404)
    document = await _repository(request).get_document(document_id)
    if document is None:
        raise PlatformError("RESOURCE_NOT_FOUND", "未找到这份知识文档。", 404)

    async def _resolve_original():
        try:
            check_original_permission(settings, owner_id)
        except PlatformError:
            return None, None
        orig_dir = Path(settings.knowledge_original_dir)
        pdf_candidate = Artifacts(orig_dir).original(document_id)
        if pdf_candidate.is_file() and await blocking_io(file_hash, pdf_candidate) == document_id:
            return pdf_candidate, "application/pdf"
        if request.app.state.session_factory is not None:
            async with request.app.state.session_factory() as session:
                sources = list(
                    await session.scalars(
                        select(KnowledgeSource).where(KnowledgeSource.published_sha256 == document_id)
                    )
                )
            src_root = Path(settings.knowledge_source_dir)
            for src in sources:
                try:
                    resolved = source_path(src_root, src.relative_path)
                    if await blocking_io(file_hash, resolved) != document_id:
                        continue
                    suffix = resolved.suffix.lower()
                    if suffix == ".pdf":
                        return resolved, "application/pdf"
                    if suffix in {".md", ".txt"}:
                        return resolved, "text/markdown; charset=utf-8"
                except Exception:
                    continue
        return None, None

    orig_path, orig_mime = await _resolve_original()
    rev_id = document.get("published_revision_id") or document.get("revision_id")
    parsed_pages: list[dict] = []
    chunks_list: list[dict] = []
    has_parsed = False

    if rev_id and len(rev_id) == 64:
        artifacts = Artifacts(Path(settings.knowledge_artifacts_dir))
        parsed = await blocking_io(artifacts.read, document_id, rev_id, "parsed.json")
        if isinstance(parsed, dict) and isinstance(parsed.get("pages"), list):
            parsed_pages = parsed["pages"]
            has_parsed = True
        chunks = await blocking_io(artifacts.read, document_id, rev_id, "chunks.json")
        if isinstance(chunks, list):
            chunks_list = chunks

    page_count = max(int(document.get("page_count") or 0), len(parsed_pages), 1)
    current_page = min(page, page_count)
    page_text = ""
    for item in parsed_pages:
        if isinstance(item, dict) and int(item.get("page") or item.get("page_number") or 0) == current_page:
            page_text = str(item.get("text") or "")
            break
    if not page_text and orig_path is not None and orig_mime and orig_mime.startswith("text/"):
        raw = await blocking_io(lambda: orig_path.read_text(encoding="utf-8", errors="replace")[:200_000])
        page_text = raw

    page_chunks = []
    for chunk in chunks_list:
        if not isinstance(chunk, dict):
            continue
        p_start = int(chunk.get("page_start") or 1)
        p_end = int(chunk.get("page_end") or p_start)
        if p_start <= current_page <= p_end:
            page_chunks.append({
                "chunk_id": chunk.get("chunk_id"),
                "section": chunk.get("section") or "",
                "page_start": p_start,
                "page_end": p_end,
                "content": str(chunk.get("content") or ""),
            })

    return JSONResponse(
        {
            "document_id": document_id,
            "revision_id": rev_id,
            "title": document.get("title") or document.get("name"),
            "name": document.get("name"),
            "page_count": page_count,
            "current_page": current_page,
            "original_available": orig_path is not None,
            "original_mime": orig_mime,
            "page_text": page_text,
            "total_chunks": len(chunks_list),
            "page_chunks": page_chunks,
            "has_parsed_artifact": has_parsed,
        },
        headers={"Cache-Control": "private, no-store"},
    )


@router.get("/documents/{document_id}/admin-original")
async def document_admin_original(
    document_id: str,
    request: Request,
    owner_id: str = Depends(get_owner_id),
):
    if not await can_manage_knowledge(request, owner_id):
        raise PlatformError("FORBIDDEN", "仅知识管理员或超级管理员可查看原件。", 403)
    settings = request.app.state.settings
    check_original_permission(settings, owner_id)
    if not re.fullmatch(r"[0-9a-f]{64}", document_id):
        raise PlatformError("RESOURCE_NOT_FOUND", "未找到该文档。", 404)
    await _repository(request).get_document(document_id)
    target_path: Path | None = None
    media_type = "application/pdf"
    pdf_candidate = Artifacts(Path(settings.knowledge_original_dir)).original(document_id)
    if pdf_candidate.is_file():
        target_path = pdf_candidate
    elif request.app.state.session_factory is not None:
        async with request.app.state.session_factory() as session:
            sources = list(
                await session.scalars(
                    select(KnowledgeSource).where(KnowledgeSource.published_sha256 == document_id)
                )
            )
        src_root = Path(settings.knowledge_source_dir)
        for src in sources:
            try:
                resolved = source_path(src_root, src.relative_path)
                suffix = resolved.suffix.lower()
                if suffix == ".pdf":
                    target_path = resolved
                    media_type = "application/pdf"
                    break
                if suffix in {".md", ".txt"}:
                    target_path = resolved
                    media_type = "text/markdown; charset=utf-8"
                    break
            except Exception:
                continue
    if target_path is None or not target_path.is_file() or await blocking_io(file_hash, target_path) != document_id:
        raise PlatformError("ORIGINAL_UNAVAILABLE", "当前文档原件文件未在本机持久化。", 404)
    return FileResponse(
        target_path,
        media_type=media_type,
        headers={
            "Cache-Control": "private, no-store",
            "X-Content-Type-Options": "nosniff",
            "X-Frame-Options": "SAMEORIGIN",
            "Content-Disposition": f'inline; filename="{document_id[:12]}{target_path.suffix}"',
        },
    )


@router.post("/documents/{document_id}/citation-preview")
async def knowledge_citation_preview(
    document_id: str,
    payload: CitationPreviewRequest,
    request: Request,
    owner_id: str = Depends(get_owner_id),
):
    data = await build_citation_preview(request, owner_id, document_id, payload)
    return JSONResponse(data, headers={"Cache-Control": "private, no-store"})


@router.get("/evidence-pages/{document_id}/{page}/content")
async def knowledge_evidence_page_content(
    document_id: str,
    page: int,
    request: Request,
    rev: str = Query(..., pattern=r"^[0-9a-f]{64}$"),
    expires: int = Query(..., ge=1),
    sig: str = Query(..., pattern=r"^[0-9a-f]{64}$"),
    run_id: str = Query("", max_length=128),
    owner_id: str = Depends(get_owner_id),
):
    data, headers = await read_knowledge_page_content(
        request, owner_id, document_id, page, rev, run_id, expires, sig
    )
    return Response(data, media_type="image/webp", headers=headers)


@router.patch("/documents/{document_id}/visibility")
async def update_document_visibility(
    document_id: str,
    payload: dict,
    request: Request,
    owner_id: str = Depends(get_owner_id),
):
    if not await can_manage_knowledge(request, owner_id):
        raise PlatformError("FORBIDDEN", "仅知识管理员或超级管理员可调整文档公开/私有属性。", 403)
    if set(payload) != {"visibility", "expected_version"}:
        raise PlatformError("INVALID_INPUT", "请仅提供可见范围和当前版本。", 422)
    vis, expected = payload.get("visibility"), payload.get("expected_version")
    if vis not in ("public", "private") or type(expected) is not int or expected < 1:
        raise PlatformError("INVALID_INPUT", "请提供目标可见范围和当前版本。", 422)
    factory = request.app.state.session_factory
    if factory is None:
        raise PlatformError("DEPENDENCY_UNAVAILABLE", "需要平台数据库连接。", 503)
    from zhanggui.knowledge.visibility import set_document_visibility

    async with factory() as session, session.begin():
        await require_transaction_permission(session, request.app.state.settings, owner_id, "knowledge.manage")
        effective_vis, version = await set_document_visibility(session, document_id, vis, expected)
    if version != expected:
        await invalidate_catalog_knowledge_cache(getattr(request.app.state, "cache", None))
    return {"document_id": document_id, "visibility": effective_vis, "version": version}


@router.get("/ingestion")
async def ingestion_summary(request: Request, owner_id: str = Depends(get_owner_id)):
    if not await can_manage_knowledge(request, owner_id):
        page = await _repository(request).list_documents(limit=1, reader=owner_id)
        return {"total_documents": page["total"]}
    summary = await _repository(request).summary()
    return {
        **summary,
        "enabled": request.app.state.settings.knowledge_ingest_enabled,
        "scan_interval_seconds": request.app.state.settings.knowledge_scan_interval_seconds,
        "parser": None,
        "embedding_model": request.app.state.settings.knowledge_embedding_model,
        "retrieval_mode": None,
        "source_mode": "read_only_directory",
    }
