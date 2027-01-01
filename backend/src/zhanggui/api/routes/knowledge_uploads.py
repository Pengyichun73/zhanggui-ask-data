import hashlib
import json
import os
import re
import uuid
from pathlib import Path
from typing import Annotated, Literal

from fastapi import APIRouter, Depends, Request
from fastapi.responses import JSONResponse
from pydantic import BaseModel, ConfigDict, Field, ValidationError, model_validator
from sqlalchemy import select
from starlette.datastructures import UploadFile
from starlette.formparsers import MultiPartException, MultiPartParser

from zhanggui.admin.audit import append_audit
from zhanggui.admin.authorization import management_allowed, require_transaction_permission
from zhanggui.api.dependencies import get_owner_id
from zhanggui.api.routes.catalog_management import check_admin_origin
from zhanggui.catalog.models import Sku
from zhanggui.core.async_io import blocking_io
from zhanggui.core.errors import PlatformError
from zhanggui.core.cache_invalidation import invalidate_catalog_knowledge_cache
from zhanggui.unified.contracts import request_hash
from zhanggui.knowledge.ingestion.artifacts import file_hash
from zhanggui.knowledge.ingestion.ocr import LocalOcrParser
from zhanggui.knowledge.ingestion.parser import PARSER_VERSION
from zhanggui.knowledge.ingestion.pipeline import MARKDOWN_VERSION, pipeline_version
from zhanggui.knowledge.ingestion.models import (
    KnowledgeDocument, KnowledgeDocumentRelation, KnowledgeFigureAsset, KnowledgeRevision, KnowledgeSource, KnowledgeUploadJob,
)

router = APIRouter(tags=["knowledge-governance"])
Digest = Annotated[str, Field(pattern=r"^[a-f0-9]{64}$")]
BODY_LIMIT = 32 * 1024 * 1024


class Intent(BaseModel):
    model_config = ConfigDict(extra="forbid")
    upload_mode: Literal["new", "supplement", "supersede"] = "new"
    target_doc_id: Digest | None = None
    target_source_id: Digest | None = None
    relation_type: Literal["supplements", "errata", "supersedes"] | None = None
    effective_scope: str | None = Field(None, max_length=255)
    summary: str | None = Field(None, max_length=512)
    linked_sku_id: str | None = Field(None, pattern=r"^[A-Za-z0-9][A-Za-z0-9_-]{0,63}$")

    @model_validator(mode="after")
    def consistent(self):
        if self.upload_mode == "supersede" and self.relation_type is None:
            self.relation_type = "supersedes"
        if not ((self.upload_mode == "new" and not self.target_doc_id and not self.relation_type and not self.target_source_id)
                or (self.upload_mode == "supplement" and self.target_doc_id and not self.target_source_id and self.relation_type in {"supplements", "errata"})
                or (self.upload_mode == "supersede" and self.target_doc_id and self.target_source_id and self.relation_type == "supersedes")):
            raise ValueError("上传模式、关系或来源不匹配")
        return self


class Preflight(Intent):
    filename: str = Field(min_length=1, max_length=255)
    sha256: Digest
    size_bytes: int = Field(gt=0)


class Revocation(BaseModel):
    model_config = ConfigDict(extra="forbid")
    status: Literal["revoked"]


def is_admin(settings, owner):
    return settings.knowledge_uploads_enabled and owner in {value.strip() for value in settings.catalog_admin_owner_ids.split(',') if value.strip()}


async def can_manage_knowledge(request, owner):
    settings = request.app.state.settings
    return settings.knowledge_uploads_enabled and await management_allowed(request, owner, "knowledge.manage", is_admin(settings, owner))


async def administrator(request: Request, owner: str = Depends(get_owner_id)) -> str:
    if not await can_manage_knowledge(request, owner):
        raise PlatformError('FORBIDDEN', '未授予知识治理权限。', 403)
    check_admin_origin(request, 'x-knowledge-intent', 'knowledge-admin.v1')
    return owner


def sessions(request):
    settings = request.app.state.settings
    if not (settings.knowledge_uploads_enabled or settings.knowledge_governance_read_enabled):
        raise PlatformError("RESOURCE_NOT_FOUND", "知识治理未开放。", 404)
    if request.app.state.session_factory is None:
        raise PlatformError("DEPENDENCY_UNAVAILABLE", "平台库未连接。", 503)
    return request.app.state.session_factory


def invalid(message):
    return PlatformError("KNOWLEDGE_UPLOAD_INVALID", message, 422)


@router.get('/knowledge/access')
async def access(request: Request, owner: str = Depends(get_owner_id)):
    settings = request.app.state.settings
    managing = await can_manage_knowledge(request, owner)
    from zhanggui.admin.authorization import management_allowed

    recovery = settings.knowledge_recovery_enabled and await management_allowed(
        request, owner, 'knowledge.manage',
        owner in {value.strip() for value in settings.catalog_admin_owner_ids.split(',') if value.strip()},
    )
    return {'can_manage': bool(managing), 'can_recover': bool(recovery),
            'can_read_governance': bool(settings.knowledge_governance_read_enabled or managing)}


@router.get('/admin/knowledge/uploads')
async def recent_receipts(request: Request, owner: str = Depends(administrator)):
    async with sessions(request)() as session:
        jobs = await session.scalars(select(KnowledgeUploadJob).where(KnowledgeUploadJob.created_by == owner)
            .order_by(KnowledgeUploadJob.created_at.desc(), KnowledgeUploadJob.id.desc()).limit(20))
        return {'items': [{'job_id': job.id, 'filename': job.filename, 'status': job.status,
                           'created_at': job.created_at, 'error_code': job.error_code, 'result_doc_id': job.result_doc_id} for job in jobs]}


async def existing_revision(session, settings, filename, digest, size, *, lock=False):
    suffix = Path(filename).suffix.lower()
    if suffix not in {'.pdf', '.md'}:
        raise invalid('只支持 PDF 或 UTF-8 Markdown。')
    doc = await session.get(KnowledgeDocument, digest, with_for_update=lock)
    if not doc or not doc.published_revision_id or doc.size_bytes != size:
        return doc, None
    parser = MARKDOWN_VERSION if suffix == '.md' else (
        LocalOcrParser(settings).version if settings.knowledge_ocr_enabled else PARSER_VERSION)
    rev = await session.get(KnowledgeRevision, doc.published_revision_id, with_for_update=lock)
    if not rev or rev.document_id != digest or rev.status != 'published' or rev.pipeline_version != pipeline_version(settings, parser):
        return doc, None
    sources = select(KnowledgeSource.id).where(KnowledgeSource.published_sha256 == digest).limit(1)
    return doc, rev if await session.scalar(sources.with_for_update() if lock else sources) else None


@router.post('/admin/knowledge/uploads/preflight')
async def preflight(payload: Preflight, request: Request, owner: str = Depends(administrator)):
    if payload.size_bytes > min(BODY_LIMIT, request.app.state.settings.knowledge_max_pdf_mb * 1024**2):
        raise PlatformError("KNOWLEDGE_UPLOAD_TOO_LARGE", "文件超过上传上限。", 413)
    async with sessions(request)() as session:
        doc, rev = await existing_revision(session, request.app.state.settings, payload.filename, payload.sha256, payload.size_bytes)
        return {"content_exists": doc is not None, "deduplicated": rev is not None,
                "existing_document": {"id": doc.id, "title": doc.title, "published_revision_id": doc.published_revision_id,
                                      "status": "published" if rev else "requires_processing",
                                      "chunk_count": rev.chunk_count if rev else None} if doc else None,
                "recommended_action": "reuse_existing_or_switch_to_supplement" if rev else "upload"}


def store(folder, file, text, filename, figures, pages, pdf_images, byte_limit):
    folder.mkdir(parents=True, exist_ok=False)
    suffix = Path(filename).suffix.lower()
    if suffix not in {".pdf", ".md"}:
        raise invalid("只支持 PDF 或 UTF-8 Markdown。")
    digest = hashlib.sha256()
    size = 0
    destination = folder / ("source" + suffix)
    with destination.open('xb') as stream:
        blocks = iter(lambda: file.file.read(1024**2), b'') if file else [text.encode('utf-8')]
        for block in blocks:
            if size == 0 and suffix == '.pdf' and not block.startswith(b'%PDF-'):
                raise invalid("文件不是 PDF。")
            size += len(block)
            if size > byte_limit:
                raise PlatformError("KNOWLEDGE_UPLOAD_TOO_LARGE", "文件超过配置上限。", 413)
            stream.write(block)
            digest.update(block)
        stream.flush()
        os.fsync(stream.fileno())
    if not size:
        raise invalid("文件为空。")
    metadata = []
    for index, figure in enumerate(figures):
        if figure.content_type not in {"image/jpeg", "image/png", "image/webp"}:
            raise invalid("补充图仅支持 JPEG、PNG、WebP。")
        value = figure.file.read(2 * 1024**2 + 1)
        if not 0 < len(value) <= 2 * 1024**2:
            raise invalid("每张补充图不得超过 2 MiB。")
        (folder / f"figure-{index}").write_bytes(value)
        metadata.append({"page": pages[index], "mime": figure.content_type, "sha256": hashlib.sha256(value).hexdigest(),
                         "caption": Path(figure.filename or '管理员补充图').stem[:512] or '管理员补充图'})
    for page, index in pdf_images:
        metadata.append({'page': page, 'pdf_image': index, 'caption': f'第 {page} 页图 {index}'})
    (folder / 'figures.json').write_text(json.dumps(metadata, ensure_ascii=False), encoding='utf8')
    return destination, digest.hexdigest(), size


def retain_original(folder, destination, digest, size):
    key = Path('objects') / digest / destination.name
    canonical = folder.parent / key
    canonical.parent.mkdir(parents=True, exist_ok=True)
    try:
        os.link(destination, canonical)
    except FileExistsError:
        if canonical.stat().st_size != size or file_hash(canonical) != digest:
            raise PlatformError('KNOWLEDGE_SOURCE_CHANGED', '本机缓存与上传内容不一致。', 409) from None
    destination.unlink()
    return key.as_posix()


@router.post('/admin/knowledge/uploads', status_code=202, responses={200: {'description': '已复用当前发布修订'}},
             openapi_extra={'requestBody': {'required': True, 'content': {'multipart/form-data': {'schema': {
                 'type': 'object', 'properties': {**Intent.model_json_schema()['properties'],
                     'file': {'type': 'string', 'format': 'binary'}, 'supplement_text': {'type': 'string'},
                     'figure_files[]': {'type': 'array', 'items': {'type': 'string', 'format': 'binary'}},
                     'figure_pages': {'type': 'array', 'items': {'type': 'integer', 'minimum': 1}},
                     'pdf_figures': {'type': 'array', 'items': {'type': 'string', 'description': '物理页号:页内图号，从 1 起'}}}}}}}})
async def upload(request: Request, owner: str = Depends(administrator)):
    factory = sessions(request)
    settings = request.app.state.settings
    if not request.headers.get('content-type', '').lower().startswith('multipart/form-data;'):
        raise invalid("需要 multipart/form-data。")
    async def limited():
        count = 0
        async for chunk in request.stream():
            count += len(chunk)
            if count > BODY_LIMIT:
                raise MultiPartException('upload too large')
            yield chunk
    gate = request.app.state.knowledge_upload_gate
    if gate.locked():
        raise PlatformError("KNOWLEDGE_UPLOAD_BUSY", "上传繁忙，请稍后重试。", 429)
    async with gate:
        try:
            form = await MultiPartParser(request.headers, limited(), max_files=5, max_fields=14, max_part_size=BODY_LIMIT).parse()
        except MultiPartException as exc:
            if exc.message == 'upload too large':
                raise PlatformError("KNOWLEDGE_UPLOAD_TOO_LARGE", "单次请求最多 32 MiB。", 413) from None
            raise invalid("表单不完整或超出限制。") from None
        job_id = uuid.uuid4().hex
        folder = Path(settings.knowledge_upload_dir) / job_id
        commit_started = False
        try:
            repeated = {'figure_files[]', 'figure_pages', 'pdf_figures'}
            fields = {key: value for key, value in form.items() if key not in repeated | {'file', 'supplement_text'}}
            try:
                intent = Intent.model_validate(fields)
                pages = [int(value) for value in form.getlist('figure_pages')]
            except (ValidationError, TypeError, ValueError):
                raise invalid("治理字段或图示页码无效。") from None
            if any(len(form.getlist(key)) != 1 for key in form if key not in repeated):
                raise invalid("表单字段重复。")
            file, text = form.get('file'), form.get('supplement_text')
            if (file is None) == (text is None) or file is not None and not isinstance(file, UploadFile):
                raise invalid("必须且只能提交一份文件或补充文字。")
            if text is not None:
                if not isinstance(text, str) or intent.upload_mode != 'supplement' or not text.strip():
                    raise invalid("纯文字仅用于非空补充说明或勘误。")
                text = text.replace('\r\n', '\n').replace('\r','\n').strip() + '\n'
            filename = Path((file.filename or '').replace('\\','/')).name if file else '补充说明.md'
            figures = form.getlist('figure_files[]')
            selections = form.getlist('pdf_figures')
            if any(not isinstance(item, str) or not re.fullmatch(r'[1-9][0-9]{0,5}:[1-9][0-9]{0,5}', item) for item in selections):
                raise invalid('PDF 图示需指定物理页号和页内图号。')
            pdf_images = [tuple(map(int, item.split(':'))) for item in selections]
            if pdf_images and (Path(filename).suffix.lower() != '.pdf' or len(set(pdf_images)) != len(pdf_images)):
                raise invalid('PDF 内嵌图必须来自本次 PDF，且不能重复选择。')
            if not filename.isprintable() or len(filename) > 255 or len(figures) + len(pdf_images) > 4 or len(pages) != len(figures) or any(page < 1 for page in pages) or not all(isinstance(item, UploadFile) for item in figures):
                raise invalid("文件名无效或补充图与物理页码未一一对应。")
            if (figures or pdf_images) and not (settings.knowledge_figures_access_key and settings.knowledge_figures_secret_key):
                raise PlatformError("DEPENDENCY_UNAVAILABLE", "知识图示专用存储尚未配置。", 503)
            destination, digest, size = await blocking_io(store, folder, file, text, filename, figures, pages, pdf_images, settings.knowledge_max_pdf_mb * 1024**2)
            duplicate = False
            async with factory() as session, session.begin():
                await require_transaction_permission(session, settings, owner, "knowledge.manage")
                if intent.target_doc_id:
                    if intent.target_doc_id == digest:
                        raise invalid("不能以相同内容补充或替代自身。")
                    if not await session.scalar(select(KnowledgeSource.id).where(KnowledgeSource.published_sha256 == intent.target_doc_id).limit(1)):
                        raise invalid("治理目标不是当前发布资料。")
                if intent.target_source_id:
                    target = await session.get(KnowledgeSource, intent.target_source_id)
                    if not target or target.published_sha256 != intent.target_doc_id:
                        raise invalid("指定来源不再提供目标文档。")
                if intent.linked_sku_id and not await session.get(Sku, intent.linked_sku_id):
                    raise invalid("商品不存在。")
                if intent.upload_mode == 'new' and not intent.linked_sku_id and not figures and not pdf_images:
                    _, revision = await existing_revision(session, settings, filename, digest, size, lock=True)
                    duplicate = revision is not None
                name = None if duplicate else await blocking_io(retain_original, folder, destination, digest, size)
                status = 'deduplicated' if duplicate else 'accepted'
                session.add(KnowledgeUploadJob(id=job_id, filename=filename, local_raw_key=name,
                    content_sha256=digest, size_bytes=size, created_by=owner, status=status, deduplicated=duplicate,
                    result_doc_id=digest if duplicate else None, **intent.model_dump()))
                await session.flush()
                if settings.admin_governance_enabled:
                    append_audit(session, actor=owner, action="knowledge.upload.accept", target_type="knowledge_upload",
                        target_id=job_id, command_ref=job_id,
                        request_hash=request_hash("knowledge.upload.accept", {"sha256": digest, **intent.model_dump()}),
                        summary={"status": status, "sha256": digest})
                commit_started = not duplicate
            return JSONResponse({"job_id": job_id, "status": status, "sha256": digest,
                                 "deduplicated": duplicate}, status_code=200 if duplicate else 202)
        finally:
            await form.close()
            if not commit_started and folder.is_dir():
                for child in folder.iterdir():
                    child.unlink()
                folder.rmdir()


@router.get('/admin/knowledge/uploads/{job_id}')
async def receipt(job_id: str, request: Request, owner: str = Depends(administrator)):
    async with sessions(request)() as session:
        job = await session.get(KnowledgeUploadJob, job_id)
        if not job or job.created_by != owner:
            raise PlatformError("RESOURCE_NOT_FOUND", "未找到该上传回执。", 404)
        return {"job_id": job.id, "status": job.status, "deduplicated": job.deduplicated,
                "result_doc_id": job.result_doc_id, "error_code": job.error_code}


@router.patch('/admin/knowledge/relations/{relation_id}')
async def revoke(relation_id: str, payload: Revocation, request: Request, owner: str = Depends(administrator)):
    async with sessions(request)() as session, session.begin():
        settings = request.app.state.settings
        await require_transaction_permission(session, settings, owner, "knowledge.manage")
        relation = await session.get(KnowledgeDocumentRelation, relation_id, with_for_update=True)
        if not relation:
            raise PlatformError("RESOURCE_NOT_FOUND", "未找到资料关系。", 404)
        for endpoint in (relation.source_doc_id, relation.target_doc_id):
            if not await session.get(KnowledgeDocument, endpoint):
                raise PlatformError("RESOURCE_NOT_FOUND", "未找到资料关系。", 404)
        if relation.relation_type == 'supersedes':
            raise invalid("不能通过撤销补充关系回滚整本换代。")
        if relation.status != payload.status:
            relation.status = payload.status
            if settings.admin_governance_enabled:
                append_audit(session, actor=owner, action="knowledge.relation.revoke", target_type="knowledge_relation",
                    target_id=relation.id, command_ref=uuid.uuid4().hex,
                    request_hash=request_hash("knowledge.relation.revoke", {"id": relation.id, "status": payload.status}),
                    summary={"status": payload.status})
        result = {"id": relation.id, "status": relation.status}
    await invalidate_catalog_knowledge_cache(getattr(request.app.state, "cache", None))
    return result


@router.get('/knowledge/documents/{document_id}/governance')
async def governance(document_id: str, request: Request, owner: str = Depends(get_owner_id)):
    managing = await can_manage_knowledge(request, owner)
    if not managing and not request.app.state.settings.knowledge_governance_read_enabled:
        raise PlatformError('RESOURCE_NOT_FOUND', '知识治理未开放。', 404)
    async with sessions(request)() as session:
        from zhanggui.knowledge.visibility import readable_ids
        permitted = select(KnowledgeDocument.id).correlate(None) if managing else readable_ids(owner)
        doc = await session.scalar(select(KnowledgeDocument).where(
            KnowledgeDocument.id == document_id, KnowledgeDocument.id.in_(permitted)))
        sources = list(await session.scalars(select(KnowledgeSource.id).where(KnowledgeSource.published_sha256 == document_id).order_by(KnowledgeSource.id)))
        if not doc:
            raise PlatformError("RESOURCE_NOT_FOUND", "未找到这份知识文档。", 404)
        relation = KnowledgeDocumentRelation
        relations = list(await session.scalars(select(relation).join(KnowledgeDocument, KnowledgeDocument.id == relation.source_doc_id)
            .join(KnowledgeRevision, KnowledgeRevision.id == KnowledgeDocument.published_revision_id).where(
                relation.target_doc_id == document_id, KnowledgeRevision.document_id == relation.source_doc_id,
                relation.source_doc_id.in_(permitted), relation.target_doc_id.in_(permitted),
                KnowledgeRevision.status == 'published', select(KnowledgeSource.id).where(KnowledgeSource.published_sha256 == relation.source_doc_id).exists(),
                relation.relation_type != 'supersedes', relation.status == 'active').order_by(relation.priority.desc(), relation.id)))
        frontier, visited, edges = {document_id}, set(), {}
        while frontier:
            visited.update(frontier)
            chain = await session.scalars(select(relation).where(relation.relation_type == 'supersedes',
                relation.source_doc_id.in_(permitted), relation.target_doc_id.in_(permitted),
                relation.status == 'active', relation.source_doc_id.in_(frontier) | relation.target_doc_id.in_(frontier)).order_by(relation.id).limit(513))
            frontier = set()
            for row in chain:
                edges[row.id] = row
                frontier.update((row.source_doc_id, row.target_doc_id))
            if len(edges) > 512:
                raise PlatformError('GOVERNANCE_HISTORY_LIMIT', '替代链过大，请管理员核对。', 409)
            frontier -= visited
        relations.extend(edges.values())
        figures = await session.scalars(select(KnowledgeFigureAsset).join(KnowledgeRevision, KnowledgeRevision.id == KnowledgeFigureAsset.revision_id).where(KnowledgeFigureAsset.document_id == document_id,
            KnowledgeRevision.document_id == document_id, KnowledgeRevision.status == 'published', KnowledgeFigureAsset.page_number <= KnowledgeRevision.page_count,
            KnowledgeFigureAsset.revision_id == doc.published_revision_id, KnowledgeFigureAsset.status == 'active').order_by(KnowledgeFigureAsset.page_number, KnowledgeFigureAsset.figure_index))
        return {"document_id": doc.id, "sha256": doc.sha256, "published_revision_id": doc.published_revision_id,
                **({"published_source_ids": sources} if managing else {}),
                "relations": [{"id": row.id, "source_doc_id": row.source_doc_id, "target_doc_id": row.target_doc_id,
                               "relation_type": row.relation_type, "status": row.status, "effective_scope": row.effective_scope,
                               **({"summary": row.summary} if managing else {})} for row in relations],
                "figures": [{"id": row.id, "caption": row.caption, "page": row.page_number} for row in figures] if request.app.state.settings.knowledge_figures_enabled else []}
