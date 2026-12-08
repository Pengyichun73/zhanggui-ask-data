import asyncio
import hashlib
import os
import re
import stat
from pathlib import Path
from typing import Any, BinaryIO

from sqlalchemy import exists, select
from starlette.responses import StreamingResponse

from zhanggui.core.errors import PlatformError
from zhanggui.knowledge.ingestion.artifacts import source_path
from zhanggui.knowledge.ingestion.errors import IngestionError
from zhanggui.knowledge.ingestion.models import KnowledgeDocument, KnowledgeRevision, KnowledgeSource
from zhanggui.service.repository import CustomerRepository
from zhanggui.storage.models import PlatformRun
from zhanggui.unified.repository import ScopeRepository


ORIGINAL_HEADERS = {
    "Cache-Control": "private, no-store, no-transform",
    "Pragma": "no-cache",
    "X-Content-Type-Options": "nosniff",
    "Content-Security-Policy": "sandbox; default-src 'none'; frame-ancestors 'none'",
    "Referrer-Policy": "no-referrer",
    "X-Frame-Options": "DENY",
}


async def authorize_original(settings: Any, sessions: Any, customer_sessions: Any, owner_id: str,
                             document_id: str, revision_id: str, run_id: str) -> None:
    if not settings.knowledge_original_enabled:
        raise PlatformError("ORIGINAL_DISABLED", "原件预览未开放，请联系维护者。", 503)
    owners = {value.strip() for value in settings.knowledge_original_allowed_owners.split(",") if value.strip()}
    if not settings.knowledge_original_allow_authenticated and owner_id not in owners:
        raise PlatformError("ORIGINAL_FORBIDDEN", "当前身份没有原件读取权限。", 403)
    if sessions is None:
        raise PlatformError("DEPENDENCY_UNAVAILABLE", "原件访问需要平台数据服务。", 503)
    async with sessions() as session:
        run = await session.scalar(select(PlatformRun).where(
            PlatformRun.id == run_id, PlatformRun.owner_id == owner_id, PlatformRun.status == "completed",
            PlatformRun.capability_id.in_(("knowledge.query", "orchestration.auto")),
        ))
        value = run.result_json if run else None
        blocks = value.get("blocks", []) if isinstance(value, dict) else []
        referenced = any(isinstance(block, dict) and block.get("type") == "citation"
                         and isinstance(citation := block.get("citation"), dict)
                         and citation.get("documentId") == document_id and citation.get("revisionId") == revision_id
                         and citation.get("id") for block in blocks)
        if not referenced:
            raise PlatformError("RESOURCE_NOT_FOUND", "当前任务没有可读取的原件引用。", 404)
        published = await session.scalar(select(KnowledgeRevision.id).select_from(KnowledgeRevision).join(
            KnowledgeDocument, KnowledgeDocument.id == KnowledgeRevision.document_id,
        ).where(KnowledgeDocument.id == document_id, KnowledgeRevision.id == revision_id,
                KnowledgeDocument.published_revision_id == revision_id, KnowledgeRevision.status == "published",
                KnowledgeRevision.collection_name == settings.knowledge_ingest_collection,
                KnowledgeRevision.embedding_model == settings.knowledge_embedding_model,
                exists().where(KnowledgeSource.published_sha256 == document_id)))
        if not published:
            raise PlatformError("ORIGINAL_REVISION_CHANGED", "资料发布状态已变化，请重新查询。", 409)
    if run.capability_id != "orchestration.auto":
        return
    if isinstance(run.input_json, dict) and "catalog_snapshot" in run.input_json:
        from zhanggui.catalog.validation import validate_result

        async with sessions() as session, session.begin():
            await validate_result(session, run.input_json["catalog_snapshot"], value)
        return
    case = value.get("service_case") or {}
    customer_id = (case.get("customer_ref") or {}).get("source_id")
    order_id = (case.get("order_ref") or {}).get("source_id")
    line_id = (case.get("order_line_ref") or {}).get("source_id")
    scopes = ScopeRepository(sessions)
    if customer_sessions is None or not any(grant["customer_id"] == customer_id for grant in await scopes.grants(owner_id)):
        raise PlatformError("ORIGINAL_FORBIDDEN", "业务数据访问权限已变化，原件未开放。", 403)
    async with customer_sessions() as session:
        order = await CustomerRepository(session).get_order(customer_id, order_id)
    line = next((item for item in order.items if item["order_detail_id"] == line_id), None) if order else None
    if line is None:
        raise PlatformError("ORIGINAL_FORBIDDEN", "订单商品访问范围已变化。", 403)
    expected = next((result.get("data", {}).get("knowledge_scope") for result in value.get("capability_results", [])
                     if result.get("capability_id") == "knowledge.retrieve" and result.get("status") == "succeeded"
                     and result.get("data")), None)
    current = await scopes.knowledge_scope(line["sku_id"], settings.knowledge_ingest_collection, settings.knowledge_embedding_model)
    if expected is None or current != expected or not any(document["document_id"] == document_id
            and document["revision_id"] == revision_id for document in current["documents"]):
        raise PlatformError("ORIGINAL_REVISION_CHANGED", "商品与资料适用关系已变化，请重新查询。", 409)


def signature(stream: BinaryIO) -> tuple[int, ...]:
    value = os.fstat(stream.fileno())
    return value.st_dev, value.st_ino, value.st_size, value.st_mtime_ns, value.st_ctime_ns


def open_original(root: str, document_id: str, max_bytes: int) -> tuple[BinaryIO, tuple[int, ...]]:
    if not re.fullmatch(r"[0-9a-f]{64}", document_id):
        raise PlatformError("RESOURCE_NOT_FOUND", "原件标识无效。", 404)
    stream = None
    try:
        path = source_path(Path(root), f"{document_id}/original.pdf")
        descriptor = os.open(path, os.O_RDONLY | getattr(os, "O_NOFOLLOW", 0) | getattr(os, "O_BINARY", 0) | getattr(os, "O_NONBLOCK", 0))
        stream = os.fdopen(descriptor, "rb")
        before = signature(stream)
        if not stat.S_ISREG(os.fstat(stream.fileno()).st_mode) or before[2] < 5:
            raise PlatformError("ORIGINAL_UNAVAILABLE", "本机原件不可用，引用摘录仍可查看。", 404)
        if before[2] > max_bytes:
            raise PlatformError("ORIGINAL_TOO_LARGE", "原件超过当前预览大小上限。", 413)
        digest = hashlib.sha256()
        length = 0
        if stream.read(5) != b"%PDF-":
            raise PlatformError("ORIGINAL_INVALID", "本机文件不是可读取的 PDF 原件。", 409)
        stream.seek(0)
        while data := stream.read(64 * 1024):
            length += len(data)
            if length > max_bytes:
                raise PlatformError("ORIGINAL_TOO_LARGE", "原件超过当前预览大小上限。", 413)
            digest.update(data)
        if length != before[2] or signature(stream) != before or digest.hexdigest() != document_id:
            raise PlatformError("ORIGINAL_CHANGED", "本机原件与已发布文档不一致，未开放读取。", 409)
        stream.seek(0)
        return stream, before
    except (OSError, IngestionError):
        if stream is not None:
            stream.close()
        raise PlatformError("ORIGINAL_UNAVAILABLE", "本机原件不可用，引用摘录仍可查看。", 404) from None
    except BaseException:
        if stream is not None:
            stream.close()
        raise


def byte_range(value: str | None, size: int) -> tuple[int, int]:
    if value is None:
        return 0, size - 1
    matched = re.fullmatch(r"bytes=(\d*)-(\d*)", value) if len(value) <= 100 else None
    if not matched or not any(matched.groups()):
        raise PlatformError("ORIGINAL_RANGE_INVALID", "只支持单个有效的字节范围。", 416)
    first, last = matched.groups()
    if not first:
        suffix = int(last)
        if suffix <= 0:
            raise PlatformError("ORIGINAL_RANGE_INVALID", "字节范围无效。", 416)
        return max(0, size - suffix), size - 1
    start, end = int(first), min(int(last), size - 1) if last else size - 1
    if start >= size or start > end:
        raise PlatformError("ORIGINAL_RANGE_INVALID", "字节范围超出原件。", 416)
    return start, end


class OriginalResponse(StreamingResponse):
    def __init__(self, stream: BinaryIO, expected: tuple[int, ...], start: int, end: int,
                 headers: dict[str, str], partial: bool, gate: asyncio.Semaphore) -> None:
        self.stream = stream
        self.gate = gate
        stream.seek(start)

        def chunks():
            remaining = end - start + 1
            while remaining:
                if signature(stream) != expected:
                    raise OSError("Original changed during streaming")
                data = stream.read(min(64 * 1024, remaining))
                if not data:
                    raise OSError("Original stream ended early")
                remaining -= len(data)
                yield data

        super().__init__(chunks(), status_code=206 if partial else 200, headers=headers, media_type="application/pdf")

    async def __call__(self, scope, receive, send):
        try:
            async with asyncio.timeout(120):
                await super().__call__(scope, receive, send)
        finally:
            self.stream.close()
            self.gate.release()
