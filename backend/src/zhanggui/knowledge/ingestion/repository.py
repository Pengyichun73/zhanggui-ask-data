from dataclasses import dataclass
from collections.abc import Awaitable, Callable
from datetime import datetime, timedelta
from hashlib import sha256
from typing import Any

from sqlalchemy import and_, case, exists, func, or_, select, update
from sqlalchemy.dialects.mysql import insert
from sqlalchemy.orm import aliased
from zhanggui.knowledge.visibility import readable_ids, resolve_document_visibility
from zhanggui.knowledge.ingestion.models import KnowledgeVisibility
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from zhanggui.core.errors import PlatformError
from zhanggui.knowledge.ingestion.errors import IngestionError, LeaseLost
from zhanggui.knowledge.ingestion.models import (
    ACTIVE_STATUSES,
    STATUSES,
    KnowledgeDocument,
    KnowledgeDocumentRelation,
    KnowledgeFigureAsset,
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


@dataclass(frozen=True, slots=True)
class SupplementLink:
    target_doc_id: str
    source_doc_id: str
    revision_id: str
    relation_type: str
    priority: int
    effective_scope: str | None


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
            if source is not None and source.seen == 0 and source.relative_path.startswith('objects/'):
                return Source(source_id, relative_path, size_bytes, mtime_ns, False)
            if source is not None and source.relative_path != relative_path:
                raise IngestionError("SOURCE_CHANGED")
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
            if source is not None and source.seen == generation:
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
            if await session.get(KnowledgeVisibility, content_hash, with_for_update=True) is None:
                session.add(KnowledgeVisibility(document_id=content_hash, visibility="private", version=1))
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
                    KnowledgeSource.seen != generation, KnowledgeSource.seen != 0, KnowledgeSource.missing_since.is_(None),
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
                KnowledgeSource.sha256 == document_id, KnowledgeSource.seen != 0, KnowledgeSource.ready.is_(True),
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
                KnowledgeSource.seen != 0, KnowledgeSource.ready.is_(True), KnowledgeSource.missing_since.is_(None),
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
            await self._publish(session, lease, source, chunk_count, confirm_content)

    async def _publish(
        self, session: AsyncSession, lease: Lease, source: Source, chunk_count: int,
        confirm_content: Callable[[], Awaitable[str]], *, expected_previous: tuple[str | None, ...] | None = None,
    ) -> None:
        document = await session.get(KnowledgeDocument, lease.document_id, with_for_update=True)
        revision = await self._leased(session, lease)
        record = await session.get(KnowledgeSource, source.id, with_for_update=True)
        if document is None or revision.document_id != document.id or document.latest_revision_id != revision.id:
            raise IngestionError("REVISION_SUPERSEDED")
        if (record is None or not record.ready or record.missing_since is not None
                or record.sha256 != document.id or record.size_bytes != source.size_bytes
                or record.mtime_ns != source.mtime_ns
                or expected_previous is not None and record.published_sha256 not in expected_previous):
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

    async def publish_with_governance(
        self, session: AsyncSession, lease: Lease, source: Source, chunk_count: int,
        confirm_content: Callable[[], Awaitable[str]], *, target_doc_id: str, relation_type: str,
        created_by: str, effective_scope: str | None = None, summary: str | None = None,
    ) -> None:
        await self.activate_relation(session, lease.document_id, target_doc_id, relation_type, created_by, effective_scope, summary)
        await self._publish(session, lease, source, chunk_count, confirm_content,
                            expected_previous=(target_doc_id,) if relation_type == "supersedes" else (None, lease.document_id))

    @staticmethod
    async def activate_relation(session: AsyncSession, document_id: str, target_doc_id: str, relation_type: str,
                                created_by: str, effective_scope: str | None, summary: str | None) -> None:
        if not session.in_transaction():
            raise ValueError("治理发布必须在调用方的事务内执行")
        if relation_type not in ("supplements", "errata", "supersedes") or document_id == target_doc_id:
            raise ValueError("治理关系类型或目标无效")
        frontier = {target_doc_id, document_id}
        visited: set[str] = set()
        while frontier:
            locked = set(await session.scalars(select(KnowledgeDocument.id).where(
                KnowledgeDocument.id.in_(frontier)).order_by(KnowledgeDocument.id).with_for_update()))
            if locked != frontier:
                raise ValueError("治理关系引用的文档不存在")
            if relation_type != "supersedes":
                break
            origins = frontier - {document_id}
            descendants = set(await session.scalars(select(KnowledgeDocumentRelation.target_doc_id).where(
                KnowledgeDocumentRelation.source_doc_id.in_(origins),
                KnowledgeDocumentRelation.relation_type == "supersedes",
                KnowledgeDocumentRelation.status == "active").with_for_update()))
            if document_id in descendants:
                raise ValueError("替代关系不能形成循环")
            visited.update(frontier)
            frontier = descendants - visited

        target_revision = await session.scalar(select(KnowledgeRevision.id).join(
            KnowledgeDocument, KnowledgeDocument.published_revision_id == KnowledgeRevision.id).where(
            KnowledgeDocument.id == target_doc_id, KnowledgeRevision.document_id == target_doc_id,
            KnowledgeRevision.status == "published",
            exists().where(KnowledgeSource.published_sha256 == target_doc_id)).with_for_update())
        if target_revision is None:
            raise ValueError("治理目标不是当前发布文档")
        relation = await session.scalar(select(KnowledgeDocumentRelation).where(
            KnowledgeDocumentRelation.source_doc_id == document_id,
            KnowledgeDocumentRelation.target_doc_id == target_doc_id,
            KnowledgeDocumentRelation.relation_type == relation_type).with_for_update())
        if relation is None:
            relation_id = sha256(f"{document_id}:{target_doc_id}:{relation_type}".encode()).hexdigest()
            session.add(KnowledgeDocumentRelation(id=relation_id, source_doc_id=document_id,
                target_doc_id=target_doc_id, relation_type=relation_type, priority=200 if relation_type == "errata" else 100,
                effective_scope=effective_scope, summary=summary, status="active", created_by=created_by))
        elif relation.status != "active" or relation.effective_scope != effective_scope or relation.summary != summary:
            raise ValueError("已存在的关系已撤销或适用范围不同，不自动覆盖")

    async def find_by_sha256(self, sha256: str) -> KnowledgeDocument | None:
        async with self._sessions() as session:
            return await session.scalar(select(KnowledgeDocument).where(KnowledgeDocument.sha256 == sha256))

    async def list_active_supplements(
        self, target_doc_ids: list[str], *, owner_id: str, collection_name: str, embedding_model: str,
    ) -> list[SupplementLink]:
        if not target_doc_ids:
            return []
        relation = KnowledgeDocumentRelation
        statement = select(relation.target_doc_id, relation.source_doc_id, KnowledgeRevision.id.label("revision_id"),
            relation.relation_type, relation.priority, relation.effective_scope).join_from(
            relation, KnowledgeDocument, relation.source_doc_id == KnowledgeDocument.id).join(
            KnowledgeRevision, KnowledgeDocument.published_revision_id == KnowledgeRevision.id).where(
            relation.target_doc_id.in_(set(target_doc_ids)),
            relation.target_doc_id.in_(readable_ids(owner_id)), relation.source_doc_id.in_(readable_ids(owner_id)), relation.status == "active",
            relation.relation_type.in_(("supplements", "errata")), KnowledgeRevision.document_id == relation.source_doc_id,
            KnowledgeRevision.status == "published", KnowledgeRevision.collection_name == collection_name,
            KnowledgeRevision.embedding_model == embedding_model,
            exists().where(KnowledgeSource.published_sha256 == relation.source_doc_id),
        ).order_by(relation.target_doc_id, relation.priority.desc(), relation.source_doc_id, relation.id)
        async with self._sessions() as session:
            return [SupplementLink(**row) for row in (await session.execute(statement)).mappings()]

    @staticmethod
    async def register_figure(session: AsyncSession, asset: KnowledgeFigureAsset) -> None:
        revision = await session.get(KnowledgeRevision, asset.revision_id, with_for_update=True)
        if (revision is None or revision.document_id != asset.document_id
                or not 1 <= asset.page_number <= revision.page_count):
            raise ValueError("图示与修订文档或物理页码不匹配")
        session.add(asset)
        await session.flush()

    async def list_figures_for_ranges(self, ranges: list[tuple[str, str, int, int]]) -> list[KnowledgeFigureAsset]:
        if not ranges:
            return []
        figure = KnowledgeFigureAsset
        predicates = []
        for document_id, revision_id, start, end in sorted(set(ranges)):
            if start < 1 or end < start:
                raise ValueError("图示范围须为有效的物理页码闭区间")
            predicates.append(and_(figure.document_id == document_id, figure.revision_id == revision_id,
                                   figure.page_number.between(start, end)))
        statement = select(figure).join(KnowledgeRevision, and_(KnowledgeRevision.id == figure.revision_id,
            KnowledgeRevision.document_id == figure.document_id)).join(KnowledgeDocument, and_(
            KnowledgeDocument.id == figure.document_id, KnowledgeDocument.published_revision_id == figure.revision_id
        )).where(figure.status == "active", KnowledgeRevision.status == "published",
                 figure.page_number <= KnowledgeRevision.page_count, or_(*predicates),
                 exists().where(KnowledgeSource.published_sha256 == figure.document_id)
        ).order_by(figure.document_id, figure.revision_id, figure.page_number, figure.figure_index)
        async with self._sessions() as session:
            return list(await session.scalars(statement))

    async def published_catalog(
        self,
        *,
        collection_name: str,
        embedding_model: str,
        owner_id: str,
        primary_only: bool = False,
        exclude_restricted: bool = False,
    ) -> list[dict[str, str]]:
        statement = select(
            KnowledgeDocument.id.label("document_id"), KnowledgeDocument.title,
            func.coalesce(select(KnowledgeVisibility.visibility).where(
                KnowledgeVisibility.document_id == KnowledgeDocument.id).scalar_subquery(), "private").label("visibility"),
            KnowledgeRevision.id.label("revision_id"),
        ).join(KnowledgeRevision, KnowledgeDocument.published_revision_id == KnowledgeRevision.id).where(
            KnowledgeRevision.status == "published", KnowledgeRevision.document_id == KnowledgeDocument.id,
            KnowledgeRevision.collection_name == collection_name, KnowledgeRevision.embedding_model == embedding_model,
            exists().where(KnowledgeSource.published_sha256 == KnowledgeDocument.id),
        ).order_by(KnowledgeDocument.id)
        statement = statement.where(KnowledgeDocument.id.in_(readable_ids(owner_id)))
        if primary_only:
            statement = statement.where(~exists().where(KnowledgeDocumentRelation.source_doc_id == KnowledgeDocument.id,
                KnowledgeDocumentRelation.relation_type.in_(("errata", "supplements"))))
        async with self._sessions() as session:
            docs = [dict(row) for row in (await session.execute(statement)).mappings()]
            if not docs:
                return docs
            from sqlalchemy import text as sa_text

            link_rows = (
                await session.execute(
                    sa_text(
                        """
                        SELECT l.document_id, l.sku_id, l.access_scope, sk.model_code
                        FROM catalog_document_links l
                        JOIN catalog_skus sk ON sk.id = l.sku_id
                        JOIN knowledge_ingest_documents d ON d.id = l.document_id AND d.published_revision_id = l.revision_id
                        WHERE l.confirmed = 1 AND l.access_scope IN ('public_catalog', 'owner_scoped')
                          AND (l.source_document_sha256 IS NULL OR l.source_document_sha256 = d.sha256)
                        """
                    )
                )
            ).fetchall()
            by_doc: dict[str, dict[str, set[str]]] = {}
            for doc_id, sku_id, access_scope, model_code in link_rows:
                bucket = by_doc.setdefault(str(doc_id), {"skus": set(), "models": set(), "scopes": set()})
                if sku_id:
                    bucket["skus"].add(str(sku_id))
                if model_code:
                    bucket["models"].add(str(model_code))
                if access_scope:
                    bucket["scopes"].add(str(access_scope))
            enriched: list[dict[str, str]] = []
            for doc in docs:
                info = by_doc.get(str(doc["document_id"]))
                if info:
                    scopes = info["scopes"]
                    if exclude_restricted and scopes and scopes == {"restricted"}:
                        continue
                    eff_scope = (
                        "public_catalog"
                        if "public_catalog" in scopes
                        else "restricted"
                        if "restricted" in scopes
                        else "owner_scoped"
                        if "owner_scoped" in scopes
                        else "unlinked_private"
                    )
                    doc["model_code"] = " ".join(sorted(info["models"]))
                    doc["sku_ids"] = ",".join(sorted(info["skus"]))
                    doc["access_scope"] = eff_scope
                else:
                    doc["model_code"] = ""
                    doc["sku_ids"] = ""
                    doc["access_scope"] = "unlinked_private"
                enriched.append(doc)
            return enriched

    async def published_revision_ids(
        self, *, collection_name: str | None = None, embedding_model: str | None = None,
    ) -> list[str]:
        statement = select(KnowledgeRevision.id).join(
            KnowledgeDocument, KnowledgeDocument.published_revision_id == KnowledgeRevision.id,
        ).where(
            KnowledgeRevision.status == "published",
            KnowledgeRevision.document_id == KnowledgeDocument.id,
            exists().where(KnowledgeSource.published_sha256 == KnowledgeDocument.id),
        )
        if collection_name is not None:
            statement = statement.where(KnowledgeRevision.collection_name == collection_name)
        if embedding_model is not None:
            statement = statement.where(KnowledgeRevision.embedding_model == embedding_model)
        async with self._sessions() as session:
            return list(await session.scalars(statement.order_by(KnowledgeRevision.id)))

    @staticmethod
    def _published(document: KnowledgeDocument, revision: KnowledgeRevision) -> dict[str, Any]:
        return {"id": document.id, "name": document.title, "title": document.title,
                "revision_id": revision.id, "published_revision_id": revision.id, "status": revision.status,
                "page_count": revision.page_count, "published_at": _iso(revision.published_at)}

    async def list_documents(self, limit: int = 20, offset: int = 0, status: str | None = None,
                             *, q: str | None = None, reader: str | None = None, managing: bool = False) -> dict[str, Any]:
        if not 1 <= limit <= 200 or offset < 0 or (status is not None and status not in STATUSES):
            raise ValueError("文档分页或状态参数无效")
        # 内部入库调用沿用最新修订。普通 HTTP 读取显式传入 reader。
        target = KnowledgeDocument.latest_revision_id if reader is None else KnowledgeDocument.published_revision_id
        published = aliased(KnowledgeRevision)
        statement = select(KnowledgeDocument, KnowledgeRevision, published.status).join(
            KnowledgeRevision, and_(target == KnowledgeRevision.id, KnowledgeRevision.document_id == KnowledgeDocument.id),
        ).outerjoin(published, and_(KnowledgeDocument.published_revision_id == published.id,
                                    published.document_id == KnowledgeDocument.id))
        if reader is not None:
            statement = statement.where(KnowledgeDocument.id.in_(readable_ids(reader, managing=managing)))
        keyword = (q or "").strip()
        order = (KnowledgeDocument.updated_at.desc(), KnowledgeDocument.id)
        if keyword:
            # 先匹配精确编号和标题，再匹配标题前缀，同级按更新时间和编号稳定排序。
            relevance = case(
                (func.lower(KnowledgeDocument.id) == keyword.lower(), 0),
                (func.lower(KnowledgeDocument.title) == keyword.lower(), 1),
                (KnowledgeDocument.title.istartswith(keyword, autoescape=True), 2),
                (KnowledgeDocument.title.icontains(keyword, autoescape=True), 3),
                else_=4,
            )
            order = (relevance, *order)
            statement = statement.where(or_(KnowledgeDocument.title.icontains(keyword, autoescape=True),
                                            KnowledgeDocument.id.icontains(keyword, autoescape=True)))
        if status is not None:
            statement = statement.where(KnowledgeRevision.status == status)
        async with self._sessions() as session:
            total = await session.scalar(select(func.count()).select_from(statement.subquery()))
            if reader is None and managing:
                # 只在管理列表投影独立可见性，缺少记录时与详情一样按私有处理。
                statement = statement.outerjoin(
                    KnowledgeVisibility, KnowledgeVisibility.document_id == KnowledgeDocument.id,
                ).add_columns(func.coalesce(KnowledgeVisibility.visibility, "private").label("visibility"))
            rows = (await session.execute(statement.order_by(*order).limit(limit).offset(offset))).all()
            if reader is None:
                counts = await self._source_counts(session, [row[0].id for row in rows])
                items = []
                for row in rows:
                    doc, rev, pub = row[:3]
                    item = dict(self._document(doc, rev, counts.get(doc.id, (0, 0))), published_status=pub)
                    if managing:
                        item["visibility"] = row.visibility
                    items.append(item)
            else:
                items = [self._published(doc, rev) for doc, rev, _ in rows]
        return {"items": items, "total": total, "limit": limit, "offset": offset}

    async def get_document(self, document_id: str, *, reader: str | None = None, managing: bool = False,
                           include_visibility: bool = False) -> dict[str, Any]:
        async with self._sessions() as session:
            if reader is not None:
                pair = (await session.execute(select(KnowledgeDocument, KnowledgeRevision).join(
                    KnowledgeRevision, KnowledgeDocument.published_revision_id == KnowledgeRevision.id,
                ).where(KnowledgeDocument.id == document_id,
                        KnowledgeDocument.id.in_(readable_ids(reader, managing=managing))))).one_or_none()
                if pair is None:
                    raise PlatformError("RESOURCE_NOT_FOUND", "未找到该文档。", 404)
                return self._published(*pair)
            document = await session.get(KnowledgeDocument, document_id)
            if document is None:
                raise PlatformError("RESOURCE_NOT_FOUND", "未找到该文档。", 404)
            revision = await session.get(KnowledgeRevision, document.latest_revision_id)
            if revision is None or revision.document_id != document.id:
                raise PlatformError("RESOURCE_NOT_FOUND", "无法核实文档的最新修订。", 404)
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
            item["published_status"] = next((r.status for r in revisions if r.id == document.published_revision_id), None)
            if include_visibility:
                item["visibility"], item["version"] = await resolve_document_visibility(session, document_id)
            return item

    async def summary(self) -> dict[str, Any]:
        async with self._sessions() as session:
            counts = dict((await session.execute(select(KnowledgeRevision.status, func.count()).join(
                KnowledgeDocument, KnowledgeDocument.latest_revision_id == KnowledgeRevision.id,
            ).group_by(KnowledgeRevision.status))).all())
            total_sources, bound_sources, distinct_contents, missing_sources, now = (await session.execute(select(
                func.count(),
                func.count(KnowledgeSource.sha256),
                func.count(func.distinct(KnowledgeSource.sha256)),
                func.count(case((KnowledgeSource.missing_since.is_not(None), 1))),
                func.utc_timestamp(),
            ).select_from(KnowledgeSource))).one()
            scan = await session.get(KnowledgeScan, 1)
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
            "published_revision_id": document.published_revision_id, "latest_revision_id": document.latest_revision_id,
            "sources_count": counts[0], "source_missing": counts[1] == 0,
        }


IngestionRepository = Repository
