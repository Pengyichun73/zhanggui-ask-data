from dataclasses import dataclass
from collections.abc import Awaitable, Callable
from datetime import datetime, timedelta
from hashlib import sha256
from typing import Any

from sqlalchemy import and_, exists, func, or_, select, update
from sqlalchemy.dialects.mysql import insert
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from zhanggui.core.errors import PlatformError
from zhanggui.knowledge.ingestion.errors import IngestionError, LeaseLost
from zhanggui.knowledge.ingestion.models import (
    ACTIVE_STATUSES,
    STATUSES,
    KnowledgeDocument,
    KnowledgeRevision,
    KnowledgeScan,
    KnowledgeSource,
)


ERROR_MESSAGES = {
    "PDF_NEEDS_OCR": "文档包含无法可靠提取文本的页面，需要 OCR 后重新入库。",
    "OCR_UNAVAILABLE": "本机 OCR 服务不可用，批次已暂停，请检查服务后恢复。",
    "OCR_TIMEOUT": "本机 OCR 处理超时，批次已暂停。",
    "OCR_RESPONSE_INVALID": "本机 OCR 返回结构无效，未发布文档。",
    "OCR_TEXT_UNRELIABLE": "OCR 文字为空或存在低置信度行，请核对后重新入库。",
    "OCR_PAGE_LIMIT": "文档需要 OCR 的页数超出本批处理上限。",
    "OCR_PAGE_TOO_LARGE": "OCR 页面尺寸或单页文件大小超出处理上限。",
    "PDF_PARSE_FAILED": "PDF 解析失败。",
    "PDF_TOO_LARGE": "PDF 大小超过配置上限。",
    "SOURCE_CHANGED": "来源文件在处理期间发生变化。",
    "SOURCE_UNAVAILABLE": "来源文件暂时不可读取。",
    "SOURCE_SCAN_FAILED": "来源目录扫描未完成，未更新来源缺失标记。",
    "SOURCE_DIRECTORY_UNAVAILABLE": "来源目录不可读取。",
    "CACHE_INVALID": "阶段产物无效，请检查产物卷。",
    "EMBEDDING_FAILED": "向量化失败，批次已暂停，请先排查再恢复。",
    "BATCH_SOURCE_CHANGED": "批准的 PDF 内容已变化，请重新预检。",
    "BATCH_SOURCE_MISSING": "批准的 PDF 已缺失，请检查来源目录。",
    "BATCH_PAUSED": "入库批次已暂停，需先排查失败。",
    "BATCH_MANIFEST_INVALID": "入库预检清单缺失或无效。",
    "INDEXING_FAILED": "索引写入或可见性确认失败。",
    "COLLECTION_INCOMPATIBLE": "知识集合结构与当前流水线不兼容。",
    "ATTEMPTS_EXHAUSTED": "处理次数已达到上限。",
    "INGESTION_FAILED": "文档处理失败。",
    "DEPENDENCY_UNAVAILABLE": "入库所需依赖未安装。",
    "REVISION_SUPERSEDED": "当前版本已被新的流水线版本替代。",
}


@dataclass(frozen=True, slots=True)
class Lease:
    revision_id: str
    document_id: str
    owner: str
    token: int
    attempts: int


@dataclass(frozen=True, slots=True)
class Source:
    id: str
    relative_path: str
    size_bytes: int
    mtime_ns: int
    ready: bool


async def _now(session: AsyncSession) -> datetime:
    return await session.scalar(select(func.utc_timestamp()))


def _error(code: str | None) -> dict[str, str] | None:
    if not code:
        return None
    safe_code = code if code in ERROR_MESSAGES else "INGESTION_FAILED"
    return {"code": safe_code, "message": ERROR_MESSAGES[safe_code]}


def _iso(value: datetime | None) -> str | None:
    return value.isoformat() + "Z" if value is not None else None


class Repository:
    def __init__(self, sessions: async_sessionmaker[AsyncSession]) -> None:
        self._sessions = sessions

    async def record_worker_heartbeat(self, enabled: bool) -> None:
        async with self._sessions() as session, session.begin():
            now = await _now(session)
            statement = insert(KnowledgeScan).values(id=1, worker_heartbeat_at=now, actual_enabled=enabled)
            await session.execute(statement.on_duplicate_key_update(worker_heartbeat_at=now, actual_enabled=enabled))

    async def begin_scan(self, owner: str, lease_seconds: int) -> int | None:
        async with self._sessions() as session, session.begin():
            await session.execute(insert(KnowledgeScan).values(id=1).on_duplicate_key_update(id=1))
            scan = await session.get(KnowledgeScan, 1, with_for_update=True)
            now = await _now(session)
            if scan.lease_expires_at and scan.lease_expires_at > now:
                return None
            scan.generation += 1
            scan.lease_owner = owner
            scan.lease_expires_at = now + timedelta(seconds=lease_seconds)
            scan.started_at = now
            scan.scanned_files = 0
            scan.failed_files = 0
            scan.error_code = None
            return scan.generation

    async def _scan(self, session: AsyncSession, owner: str, generation: int) -> KnowledgeScan:
        scan = await session.get(KnowledgeScan, 1, with_for_update=True)
        now = await _now(session)
        if (scan is None or scan.lease_owner != owner or scan.generation != generation
                or scan.lease_expires_at is None or scan.lease_expires_at <= now):
            raise LeaseLost()
        return scan

    async def renew_scan(self, owner: str, generation: int, lease_seconds: int) -> None:
        async with self._sessions() as session, session.begin():
            scan = await self._scan(session, owner, generation)
            scan.lease_expires_at = await _now(session) + timedelta(seconds=lease_seconds)

    async def observe_source(
        self, owner: str, generation: int, relative_path: str, size_bytes: int, mtime_ns: int,
        stable_seconds: float,
    ) -> Source:
        source_id = sha256(relative_path.encode("utf-8")).hexdigest()
        async with self._sessions() as session, session.begin():
            scan = await self._scan(session, owner, generation)
            now = await _now(session)
            source = await session.get(KnowledgeSource, source_id, with_for_update=True)
            if source is None:
                source = KnowledgeSource(
                    id=source_id, relative_path=relative_path, size_bytes=size_bytes, mtime_ns=mtime_ns,
                    seen=generation, stable_since=now, first_seen_at=now, last_seen_at=now, ready=False,
                )
                session.add(source)
            elif source.size_bytes != size_bytes or source.mtime_ns != mtime_ns or source.missing_since:
                source.size_bytes = size_bytes
                source.mtime_ns = mtime_ns
                source.stable_since = now
                source.ready = False
                source.error_code = None
            source.seen = generation
            source.last_seen_at = now
            source.missing_since = None
            scan.scanned_files += 1
            stable = (now - source.stable_since).total_seconds() >= stable_seconds
            return Source(source.id, relative_path, size_bytes, mtime_ns, stable)

    async def source_error(self, owner: str, generation: int, source_id: str, code: str) -> None:
        async with self._sessions() as session, session.begin():
            scan = await self._scan(session, owner, generation)
            source = await session.get(KnowledgeSource, source_id, with_for_update=True)
            if source is not None:
                source.error_code = _error(code)["code"]
                source.ready = False
            scan.failed_files += 1

    async def bind_source(
        self, owner: str, generation: int, source: Source, content_hash: str, *, title: str,
        revision_id: str, pipeline_version: str, collection_name: str, embedding_model: str,
    ) -> None:
        async with self._sessions() as session, session.begin():
            await self._scan(session, owner, generation)
            now = await _now(session)
            statement = insert(KnowledgeDocument).values(
                id=content_hash, sha256=content_hash, title=title[:512], size_bytes=source.size_bytes,
                created_at=now, updated_at=now,
            )
            await session.execute(statement.on_duplicate_key_update(id=KnowledgeDocument.id))
            document = await session.get(KnowledgeDocument, content_hash, with_for_update=True)
            revision = insert(KnowledgeRevision).values(
                id=revision_id, document_id=content_hash, pipeline_version=pipeline_version,
                collection_name=collection_name, embedding_model=embedding_model,
                created_at=now, updated_at=now,
            )
            await session.execute(revision.on_duplicate_key_update(id=KnowledgeRevision.id))
            if document.latest_revision_id != revision_id:
                document.latest_revision_id = revision_id
                document.updated_at = now
            record = await session.get(KnowledgeSource, source.id, with_for_update=True)
            if record is None or (record.size_bytes, record.mtime_ns, record.seen) != (
                source.size_bytes, source.mtime_ns, generation,
            ):
                raise IngestionError("SOURCE_CHANGED")
            record.sha256 = content_hash
            record.ready = True
            record.error_code = None

    async def finish_scan(self, owner: str, generation: int, error_code: str | None = None, *, partial: bool = False) -> None:
        async with self._sessions() as session, session.begin():
            scan = await self._scan(session, owner, generation)
            now = await _now(session)
            if error_code is None and not partial:
                await session.execute(update(KnowledgeSource).where(
                    KnowledgeSource.seen != generation, KnowledgeSource.missing_since.is_(None),
                ).values(missing_since=now, ready=False))
            scan.error_code = _error(error_code)["code"] if error_code else None
            scan.completed_at = now
            scan.lease_owner = None
            scan.lease_expires_at = None

    async def adopt_published_source(
        self, owner: str, generation: int, source: Source, content_hash: str,
        confirm_content: Callable[[], Awaitable[str]], *, revision_id: str,
    ) -> None:
        async with self._sessions() as session, session.begin():
            await self._scan(session, owner, generation)
            document = await session.get(KnowledgeDocument, content_hash, with_for_update=True)
            if document is None or document.published_revision_id != revision_id:
                return
            revision = await session.get(KnowledgeRevision, revision_id, with_for_update=True)
            if revision is None or revision.document_id != content_hash or revision.status != "published":
                return
            record = await session.get(KnowledgeSource, source.id, with_for_update=True)
            if record is None or record.published_sha256 == content_hash:
                return
            if (record.sha256 != content_hash or not record.ready or record.missing_since is not None
                    or (record.size_bytes, record.mtime_ns) != (source.size_bytes, source.mtime_ns)):
                raise IngestionError("SOURCE_CHANGED")
            if await confirm_content() != content_hash:
                raise IngestionError("SOURCE_CHANGED")
            await self._scan(session, owner, generation)
            record.published_sha256 = content_hash

    async def sources(self, document_id: str) -> list[Source]:
        async with self._sessions() as session:
            rows = await session.scalars(select(KnowledgeSource).where(
                KnowledgeSource.sha256 == document_id, KnowledgeSource.ready.is_(True),
                KnowledgeSource.missing_since.is_(None),
            ).order_by(KnowledgeSource.relative_path))
            return [Source(row.id, row.relative_path, row.size_bytes, row.mtime_ns, True) for row in rows]

    async def claim(self, owner: str, pipeline_version: str, lease_seconds: int, max_attempts: int, *, document_ids: list[str] | None = None) -> Lease | None:
        async with self._sessions() as session, session.begin():
            now = await _now(session)
            await session.execute(update(KnowledgeRevision).where(
                KnowledgeRevision.document_id.in_(document_ids) if document_ids is not None else True,
                KnowledgeRevision.pipeline_version == pipeline_version,
                KnowledgeRevision.status.in_(ACTIVE_STATUSES),
                KnowledgeRevision.lease_expires_at <= now, KnowledgeRevision.attempts >= max_attempts,
            ).values(status="failed", error_code="ATTEMPTS_EXHAUSTED", lease_owner=None, lease_expires_at=None))
            available_source = exists().where(
                KnowledgeSource.sha256 == KnowledgeRevision.document_id,
                KnowledgeSource.ready.is_(True), KnowledgeSource.missing_since.is_(None),
            )
            latest = exists().where(KnowledgeDocument.latest_revision_id == KnowledgeRevision.id)
            revision = await session.scalar(select(KnowledgeRevision).where(
                KnowledgeRevision.document_id.in_(document_ids) if document_ids is not None else True,
                KnowledgeRevision.pipeline_version == pipeline_version,
                KnowledgeRevision.attempts < max_attempts, available_source, latest,
                or_(
                    KnowledgeRevision.status == "queued",
                    and_(KnowledgeRevision.status == "failed", KnowledgeRevision.next_attempt_at <= now),
                    and_(KnowledgeRevision.status.in_(ACTIVE_STATUSES), KnowledgeRevision.lease_expires_at <= now),
                ),
            ).order_by(KnowledgeRevision.created_at, KnowledgeRevision.id).limit(1).with_for_update(skip_locked=True))
            if revision is None:
                return None
            revision.attempts += 1
            revision.lease_token += 1
            revision.lease_owner = owner
            revision.lease_expires_at = now + timedelta(seconds=lease_seconds)
            revision.next_attempt_at = None
            revision.error_code = None
            revision.status = "parsing"
            return Lease(revision.id, revision.document_id, owner, revision.lease_token, revision.attempts)

    async def _leased(self, session: AsyncSession, lease: Lease) -> KnowledgeRevision:
        revision = await session.get(KnowledgeRevision, lease.revision_id, with_for_update=True)
        now = await _now(session)
        if (revision is None or revision.status not in ACTIVE_STATUSES
                or revision.lease_owner != lease.owner or revision.lease_token != lease.token
                or revision.lease_expires_at is None or revision.lease_expires_at <= now):
            raise LeaseLost()
        return revision

    async def renew(self, lease: Lease, lease_seconds: int) -> None:
        async with self._sessions() as session, session.begin():
            revision = await self._leased(session, lease)
            revision.lease_expires_at = await _now(session) + timedelta(seconds=lease_seconds)

    async def advance(
        self, lease: Lease, status: str, *, page_count: int | None = None, chunk_count: int | None = None,
        embedded_chunks: int | None = None, indexed_chunks: int | None = None,
    ) -> None:
        if status not in ACTIVE_STATUSES:
            raise ValueError("无效的入库阶段")
        async with self._sessions() as session, session.begin():
            revision = await self._leased(session, lease)
            revision.status = status
            for key, value in {
                "page_count": page_count, "chunk_count": chunk_count,
                "embedded_chunks": embedded_chunks, "indexed_chunks": indexed_chunks,
            }.items():
                if value is not None:
                    setattr(revision, key, value)

    async def fail(self, lease: Lease, code: str, max_attempts: int, retry_seconds: float) -> None:
        async with self._sessions() as session, session.begin():
            revision = await self._leased(session, lease)
            now = await _now(session)
            revision.status = "needs_ocr" if code == "PDF_NEEDS_OCR" else "failed"
            revision.error_code = _error(code)["code"]
            delay = min(retry_seconds * (2 ** min(lease.attempts - 1, 16)), 86400)
            revision.next_attempt_at = (
                now + timedelta(seconds=delay)
                if revision.status == "failed" and lease.attempts < max_attempts else None
            )
            revision.lease_owner = None
            revision.lease_expires_at = None

    async def publish(
        self, lease: Lease, source: Source, chunk_count: int,
        confirm_content: Callable[[], Awaitable[str]],
    ) -> None:
        async with self._sessions() as session, session.begin():
            document = await session.get(KnowledgeDocument, lease.document_id, with_for_update=True)
            revision = await self._leased(session, lease)
            record = await session.get(KnowledgeSource, source.id, with_for_update=True)
            if document.latest_revision_id != revision.id:
                raise IngestionError("REVISION_SUPERSEDED")
            if (record is None or not record.ready or record.missing_since is not None
                    or record.sha256 != document.id or record.size_bytes != source.size_bytes
                    or record.mtime_ns != source.mtime_ns):
                raise IngestionError("SOURCE_CHANGED")
            if (not chunk_count or revision.chunk_count != chunk_count or revision.indexed_chunks != chunk_count
                    or revision.embedded_chunks != chunk_count):
                raise IngestionError("INDEXING_FAILED")
            if await confirm_content() != document.id:
                raise IngestionError("SOURCE_CHANGED")
            await self._leased(session, lease)
            revision.status = "published"
            revision.published_at = await _now(session)
            revision.error_code = None
            revision.lease_owner = None
            revision.lease_expires_at = None
            document.published_revision_id = revision.id
            document.updated_at = revision.published_at
            record.published_sha256 = document.id

    async def published_catalog(self, *, collection_name: str, embedding_model: str) -> list[dict[str, str]]:
        statement = select(
            KnowledgeDocument.id.label("document_id"), KnowledgeDocument.title,
            KnowledgeRevision.id.label("revision_id"),
        ).join(KnowledgeRevision, KnowledgeDocument.published_revision_id == KnowledgeRevision.id).where(
            KnowledgeRevision.status == "published", KnowledgeRevision.document_id == KnowledgeDocument.id,
            KnowledgeRevision.collection_name == collection_name, KnowledgeRevision.embedding_model == embedding_model,
            exists().where(KnowledgeSource.published_sha256 == KnowledgeDocument.id),
        ).order_by(KnowledgeDocument.id)
        async with self._sessions() as session:
            return [dict(row) for row in (await session.execute(statement)).mappings()]

    async def published_revision_ids(
        self, *, collection_name: str | None = None, embedding_model: str | None = None,
    ) -> list[str]:
        statement = select(KnowledgeRevision.id).join(
            KnowledgeDocument, KnowledgeDocument.published_revision_id == KnowledgeRevision.id,
        ).where(
            KnowledgeRevision.status == "published",
            exists().where(KnowledgeSource.published_sha256 == KnowledgeDocument.id),
        )
        if collection_name is not None:
            statement = statement.where(KnowledgeRevision.collection_name == collection_name)
        if embedding_model is not None:
            statement = statement.where(KnowledgeRevision.embedding_model == embedding_model)
        async with self._sessions() as session:
            return list(await session.scalars(statement.order_by(KnowledgeRevision.id)))

    async def list_documents(self, limit: int = 20, offset: int = 0, status: str | None = None) -> dict[str, Any]:
        if not 1 <= limit <= 200 or offset < 0 or (status is not None and status not in STATUSES):
            raise ValueError("文档分页或状态参数无效")
        statement = select(KnowledgeDocument, KnowledgeRevision).join(
            KnowledgeRevision, KnowledgeDocument.latest_revision_id == KnowledgeRevision.id,
        )
        if status is not None:
            statement = statement.where(KnowledgeRevision.status == status)
        async with self._sessions() as session:
            total = await session.scalar(select(func.count()).select_from(statement.subquery()))
            rows = (await session.execute(statement.order_by(
                KnowledgeDocument.updated_at.desc(), KnowledgeDocument.id,
            ).limit(limit).offset(offset))).all()
            source_counts = await self._source_counts(session, [document.id for document, _ in rows])
            items = [self._document(document, revision, source_counts.get(document.id, (0, 0))) for document, revision in rows]
        return {"items": items, "total": total, "limit": limit, "offset": offset}

    async def get_document(self, document_id: str) -> dict[str, Any]:
        async with self._sessions() as session:
            document = await session.get(KnowledgeDocument, document_id)
            if document is None:
                raise PlatformError("RESOURCE_NOT_FOUND", "未找到该文档。", 404)
            revision = await session.get(KnowledgeRevision, document.latest_revision_id)
            sources = list(await session.scalars(select(KnowledgeSource).where(
                or_(KnowledgeSource.sha256 == document_id, KnowledgeSource.published_sha256 == document_id),
            ).order_by(KnowledgeSource.relative_path)))
            revisions = list(await session.scalars(select(KnowledgeRevision).where(
                KnowledgeRevision.document_id == document_id,
            ).order_by(KnowledgeRevision.created_at.desc(), KnowledgeRevision.id)))
            item = self._document(document, revision, (len(sources), sum(source.missing_since is None for source in sources)))
            item["sources"] = [{
                "relative_path": source.relative_path, "sha256": source.sha256, "seen": source.seen,
                "published_sha256": source.published_sha256,
                "last_seen_at": _iso(source.last_seen_at), "missing_since": _iso(source.missing_since),
                "ready": source.ready, "error": _error(source.error_code),
            } for source in sources]
            item["revisions"] = [self._revision(record) for record in revisions]
            return item

    async def summary(self) -> dict[str, Any]:
        async with self._sessions() as session:
            counts = dict((await session.execute(select(KnowledgeRevision.status, func.count()).join(
                KnowledgeDocument, KnowledgeDocument.latest_revision_id == KnowledgeRevision.id,
            ).group_by(KnowledgeRevision.status))).all())
            total_sources = await session.scalar(select(func.count()).select_from(KnowledgeSource))
            bound_sources = await session.scalar(select(func.count()).select_from(KnowledgeSource).where(KnowledgeSource.sha256.is_not(None)))
            distinct_contents = await session.scalar(select(func.count(func.distinct(KnowledgeSource.sha256))))
            missing_sources = await session.scalar(select(func.count()).select_from(KnowledgeSource).where(KnowledgeSource.missing_since.is_not(None)))
            scan = await session.get(KnowledgeScan, 1)
            now = await _now(session)
        return {
            "counts": {status: counts.get(status, 0) for status in STATUSES},
            "total_documents": sum(counts.values()), "total_sources": total_sources,
            "duplicates": max(0, bound_sources - distinct_contents), "missing_sources": missing_sources,
            "last_scan_at": _iso(scan.completed_at) if scan else None,
            "scan_started_at": _iso(scan.started_at) if scan else None,
            "scan_running": bool(scan and scan.lease_expires_at and scan.lease_expires_at > now),
            "scan_error": _error(scan.error_code) if scan else None,
            "scanned_files": scan.scanned_files if scan else 0,
            "failed_files": scan.failed_files if scan else 0,
            "worker_last_heartbeat_at": _iso(scan.worker_heartbeat_at) if scan else None,
            "worker_heartbeat_age_seconds": (
                max(0, (now - scan.worker_heartbeat_at).total_seconds())
                if scan and scan.worker_heartbeat_at else None
            ),
            "actual_enabled": scan.actual_enabled if scan and scan.worker_heartbeat_at else None,
            "vector_mode": "dense-only",
        }

    @staticmethod
    async def _source_counts(session: AsyncSession, ids: list[str]) -> dict[str, tuple[int, int]]:
        if not ids:
            return {}
        rows = await session.execute(select(
            KnowledgeDocument.id, func.count(), func.sum(KnowledgeSource.missing_since.is_(None)),
        ).join(KnowledgeSource, or_(
            KnowledgeSource.sha256 == KnowledgeDocument.id,
            KnowledgeSource.published_sha256 == KnowledgeDocument.id,
        )).where(KnowledgeDocument.id.in_(ids)).group_by(KnowledgeDocument.id))
        return {content_hash: (int(total), int(present)) for content_hash, total, present in rows}

    @staticmethod
    def _revision(revision: KnowledgeRevision) -> dict[str, Any]:
        return {
            "revision_id": revision.id, "status": revision.status, "attempts": revision.attempts,
            "pipeline_version": revision.pipeline_version, "collection_name": revision.collection_name,
            "embedding_model": revision.embedding_model, "vector_mode": revision.vector_mode,
            "page_count": revision.page_count, "chunk_count": revision.chunk_count,
            "embedded_chunks": revision.embedded_chunks, "indexed_chunks": revision.indexed_chunks,
            "published_at": _iso(revision.published_at), "updated_at": _iso(revision.updated_at),
            "next_attempt_at": _iso(revision.next_attempt_at), "error": _error(revision.error_code),
        }

    @classmethod
    def _document(cls, document: KnowledgeDocument, revision: KnowledgeRevision, counts: tuple[int, int]) -> dict[str, Any]:
        return {
            **cls._revision(revision), "id": document.id, "name": document.title, "title": document.title,
            "sha256": document.sha256, "size_bytes": document.size_bytes,
            "published_revision_id": document.published_revision_id,
            "sources_count": counts[0], "source_missing": counts[1] == 0,
        }


IngestionRepository = Repository
