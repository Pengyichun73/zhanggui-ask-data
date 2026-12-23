import asyncio
import hmac
import time
from typing import Literal

from fastapi import APIRouter, Depends, Query, Request
from fastapi.responses import JSONResponse, Response
from starlette.concurrency import run_in_threadpool

from zhanggui.api.dependencies import get_owner_id
from zhanggui.core.errors import PlatformError
from zhanggui.knowledge.originals import ORIGINAL_HEADERS, OriginalResponse, authorize_original, byte_range, open_original
from zhanggui.knowledge.originals import authorize_evidence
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
):
    cache = getattr(request.app.state, "cache", None)
    if cache is not None:
        return await cache.get_or_set(
            f"kb:docs:{status or 'all'}:{limit}:{offset}", 120,
            lambda: _repository(request).list_documents(limit=limit, offset=offset, status=status),
        )
    return await _repository(request).list_documents(limit=limit, offset=offset, status=status)


@router.get("/documents/{document_id}")
async def document_detail(document_id: str, request: Request, owner_id: str = Depends(get_owner_id)):
    async def load():
        document = await _repository(request).get_document(document_id)
        if document is None:
            raise PlatformError("RESOURCE_NOT_FOUND", "未找到这份知识文档。", 404)
        return document
    cache = getattr(request.app.state, "cache", None)
    if cache is not None:
        return await cache.get_or_set(f"kb:doc:{document_id}", 120, load)
    return await load()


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
