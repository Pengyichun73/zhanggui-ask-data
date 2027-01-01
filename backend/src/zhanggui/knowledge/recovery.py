import asyncio
import hashlib
import json
from datetime import UTC, datetime, timedelta
from pathlib import Path

from sqlalchemy import exists, func, select
from sqlalchemy.exc import IntegrityError

from zhanggui.admin.audit import append_audit
from zhanggui.admin.authorization import require_transaction_permission
from zhanggui.catalog.media_models import CatalogAdminCommand
from zhanggui.core.async_io import blocking_io
from zhanggui.core.errors import PlatformError
from zhanggui.knowledge.ingestion.models import (
    ACTIVE_STATUSES, KnowledgeDocument, KnowledgeRevision, KnowledgeScan, KnowledgeSource, KnowledgeUploadJob,
)
from zhanggui.knowledge.ingestion.repository import ERROR_MESSAGES
from zhanggui.knowledge.ingestion.errors import IngestionError
from zhanggui.knowledge.ingestion.vector_writer import valid_vectors
from zhanggui.knowledge.recovery_writer import IndexMismatch, RecoveryVectorWriter
from zhanggui.unified.contracts import check_idempotency, request_hash


OPERATION = 'knowledge.recovery.index.v1'
MAX_CACHE_BYTES = 64 * 1024**2


def conflict(message='文档、来源或缓存已变化，请重新预览。'):
    return PlatformError('KNOWLEDGE_RECOVERY_CONFLICT', message, 409)


def cache_payload(root, document_id, revision_id, name, budget):
    base = root.resolve(strict=True)
    path = base / document_id / revision_id / name
    for component in (path, *path.parents):
        if component == base:
            break
        if component.is_symlink() or component.is_junction():
            raise ValueError('cache link')
    resolved = path.resolve(strict=True)
    if not resolved.is_relative_to(base) or path.is_symlink() or not resolved.is_file():
        raise ValueError('cache path')
    length = resolved.stat().st_size
    if length <= 0 or length > min(budget[0], 16 * 1024**2):
        raise ValueError('cache size')
    with resolved.open('rb') as stream:
        raw = stream.read(length + 1)
    if len(raw) != length:
        raise ValueError('cache changed')
    budget[0] -= length
    envelope = json.loads(raw)
    data = envelope['data']
    digest = hashlib.sha256(json.dumps(data, ensure_ascii=False, sort_keys=True,
        separators=(',', ':'), allow_nan=False).encode('utf8')).hexdigest()
    if digest != envelope['sha256']:
        raise ValueError('cache digest')
    return data, hashlib.sha256(raw).hexdigest()


def inspect_cache(settings, document_id, revision_id, chunk_count, page_count, pipeline_version, collection_name, embedding_model):
    budget = [MAX_CACHE_BYTES]
    root = Path(settings.knowledge_artifacts_dir)
    try:
        if (revision_id != hashlib.sha256(f'{document_id}:{pipeline_version}'.encode()).hexdigest()
                or type(page_count) is not int or page_count <= 0):
            raise ValueError('revision contract')
        chunks, digest = cache_payload(root, document_id, revision_id, 'chunks.json', budget)
        if not isinstance(chunks, list) or len(chunks) != chunk_count or not 0 < chunk_count <= 10000:
            raise ValueError('chunks')
        fingerprints = {'chunks.json': digest}
        for index, chunk in enumerate(chunks):
            if (not isinstance(chunk, dict) or set(chunk) - {'bboxes'} != {'chunk_id', 'revision_id', 'document_id', 'content',
                    'title', 'parent_title', 'item_name', 'page_start', 'page_end'}
                    or ('bboxes' in chunk and not isinstance(chunk['bboxes'], list))
                    or chunk['document_id'] != document_id or chunk['revision_id'] != revision_id
                    or not isinstance(chunk['content'], str) or not 0 < len(chunk['content']) <= min(settings.knowledge_chunk_chars, 1400)
                    or type(chunk['page_start']) is not int or type(chunk['page_end']) is not int
                    or not 1 <= chunk['page_start'] <= chunk['page_end'] <= page_count
                    or not all(isinstance(chunk[field], str) and len(chunk[field]) <= 512 for field in ('title', 'parent_title', 'item_name'))
                    or chunk['chunk_id'] != hashlib.sha256(f"{revision_id}:{index}:{chunk['content']}".encode()).hexdigest()):
                raise ValueError('chunk contract')
        try:
            manifest, digest = cache_payload(root, document_id, revision_id, 'manifest.json', budget)
        except FileNotFoundError:
            parsed, digest = cache_payload(root, document_id, revision_id, 'parsed.json', budget)
            if (not isinstance(parsed, dict) or parsed.get('document_id') != document_id
                    or parsed.get('revision_id') != revision_id or parsed.get('page_count') != page_count):
                raise ValueError('parsed contract')
            fingerprints['parsed.json'] = digest
        else:
            if (not isinstance(manifest, dict) or manifest.get('document_id') != document_id
                    or manifest.get('revision_id') != revision_id or manifest.get('sha256') != document_id
                    or manifest.get('pipeline_version') != pipeline_version or manifest.get('collection_name') != collection_name
                    or manifest.get('embedding_model') != embedding_model or manifest.get('page_count') != page_count
                    or manifest.get('chunk_count') != chunk_count or manifest.get('vector_mode') != 'dense-only'
                    or manifest.get('chunk_ids') != [chunk['chunk_id'] for chunk in chunks]):
                raise ValueError('manifest contract')
            fingerprints['manifest.json'] = digest
        for start in range(0, len(chunks), settings.embedding_batch_size):
            batch = chunks[start:start + settings.embedding_batch_size]
            name = f'vectors/{start // settings.embedding_batch_size:08d}.json'
            value, digest = cache_payload(root, document_id, revision_id, name, budget)
            if (not isinstance(value, dict) or value.get('chunk_ids') != [chunk['chunk_id'] for chunk in batch]
                    or value.get('vector_mode') != 'dense-only' or not valid_vectors(value.get('dense_vectors'), len(batch))):
                raise ValueError('vector contract')
            fingerprints[name] = digest
        return {'status': 'ready', 'fingerprints': fingerprints}
    except (OSError, ValueError, TypeError, KeyError, RecursionError, OverflowError):
        return {'status': 'unavailable', 'fingerprints': {}}


def iso(value):
    return value.isoformat() + 'Z' if value else None


async def replay_cache(settings, revision, fingerprints, writer, guard, *, verify_only=False):
    async def checked_cache():
        await guard()
        current = await blocking_io(inspect_cache, settings, revision.document_id, revision.id,
            revision.chunk_count, revision.page_count, revision.pipeline_version,
            revision.collection_name, revision.embedding_model)
        if current['status'] != 'ready' or current['fingerprints'] != fingerprints:
            raise conflict('恢复缓存已变化或不可用，停止重放；旧发布版本保持不变。')
        await guard()

    if not fingerprints:
        raise conflict('没有已审批的缓存指纹，不能执行恢复。')
    await checked_cache()
    root = Path(settings.knowledge_artifacts_dir)
    chunks, digest = await blocking_io(cache_payload, root, revision.document_id,
        revision.id, 'chunks.json', [MAX_CACHE_BYTES])
    if digest != fingerprints.get('chunks.json'):
        raise conflict()
    await blocking_io(writer.prepare)
    await checked_cache()
    process = writer.expect if verify_only else writer.upsert
    indexed = 0
    for start in range(0, len(chunks), settings.embedding_batch_size):
        if not verify_only:
            await checked_cache()
        name = f'vectors/{start // settings.embedding_batch_size:08d}.json'
        vectors, digest = await blocking_io(cache_payload, root, revision.document_id,
            revision.id, name, [MAX_CACHE_BYTES])
        if digest != fingerprints.get(name):
            raise conflict()
        batch = chunks[start:start + settings.embedding_batch_size]
        if vectors.get('chunk_ids') != [chunk['chunk_id'] for chunk in batch]:
            raise conflict()
        await guard()
        await blocking_io(process, batch, vectors['dense_vectors'])
        indexed += len(batch)
    await checked_cache()
    await blocking_io(writer.finish, revision.id, [chunk['chunk_id'] for chunk in chunks])
    await checked_cache()
    return {'revision_id': revision.id, 'indexed_chunks': indexed, 'publication_changed': False}


def revision_view(revision, now):
    if revision is None:
        return None
    return {'revision_id': revision.id, 'status': revision.status, 'attempts': revision.attempts,
        'page_count': revision.page_count, 'chunk_count': revision.chunk_count,
        'embedded_chunks': revision.embedded_chunks, 'indexed_chunks': revision.indexed_chunks,
        'updated_at': iso(revision.updated_at), 'error_code': revision.error_code,
        'error_message': ERROR_MESSAGES.get(revision.error_code, '未知错误，请维护者结合日志核查。') if revision.error_code else None,
        'lease_expired': revision.status in ACTIVE_STATUSES and (revision.lease_expires_at is None or revision.lease_expires_at <= now)}


class RecoveryService:
    def __init__(self, sessions, settings, owner):
        self.sessions, self.settings, self.owner = sessions, settings, owner

    async def authorize(self, session):
        if not self.settings.knowledge_recovery_enabled:
            raise PlatformError('KNOWLEDGE_RECOVERY_DISABLED', '人工恢复尚未开放。', 404)
        if not self.settings.admin_governance_enabled and self.owner not in {
                value.strip() for value in self.settings.catalog_admin_owner_ids.split(',') if value.strip()}:
            raise PlatformError('ADMIN_PERMISSION_REQUIRED', '当前身份未获知识管理权限。', 403)
        await require_transaction_permission(session, self.settings, self.owner, 'knowledge.manage')

    async def records(self, session, document_id, *, lock=False):
        document = await session.get(KnowledgeDocument, document_id, with_for_update=lock)
        if document is None:
            raise PlatformError('RESOURCE_NOT_FOUND', '文档不存在。', 404)
        revision = await session.get(KnowledgeRevision, document.latest_revision_id, with_for_update=lock) if document.latest_revision_id else None
        published = await session.get(KnowledgeRevision, document.published_revision_id) if document.published_revision_id else None
        statement = select(KnowledgeSource).where(KnowledgeSource.sha256 == document_id).order_by(KnowledgeSource.id)
        sources = list(await session.scalars(statement.with_for_update() if lock else statement))
        return document, revision, published, sources

    async def snapshot(self, session, document_id, *, lock=False, expires_at=None):
        now = await session.scalar(select(func.utc_timestamp()))
        expires_at = expires_at if expires_at is not None else int((now.replace(tzinfo=UTC) + timedelta(minutes=5)).timestamp())
        document, revision, published, sources = await self.records(session, document_id, lock=lock)
        reasons = []
        if revision is None or revision.document_id != document.id:
            reasons.append('最新处理版本不存在或关联异常。')
        elif revision.status == 'needs_ocr':
            reasons.append('需要先核对原生文本与人工审定文字；低分 OCR 不作为必需证据，不自动启动 OCR。')
        elif not (revision.status == 'failed' and revision.error_code == 'INDEXING_FAILED'
                  or revision.status in ACTIVE_STATUSES and (revision.lease_expires_at is None or revision.lease_expires_at <= now)):
            reasons.append('只接受索引失败或租约已失效的未发布版本。')
        if revision and revision.attempts >= self.settings.knowledge_ingest_max_attempts:
            reasons.append('版本已达到自动处理次数上限，需先由维护者复核后再制定处理方案。')
        if document.latest_revision_id == document.published_revision_id:
            reasons.append('当前已发布版本不可原位重写。')
        scan = await session.get(KnowledgeScan, 1)
        if self.settings.knowledge_ingest_enabled or scan and (
                scan.lease_expires_at and scan.lease_expires_at > now
                or scan.actual_enabled and scan.worker_heartbeat_at and
                (now - scan.worker_heartbeat_at).total_seconds() < max(60, self.settings.knowledge_ingest_lease_seconds * 2)):
            reasons.append('扫描或自动入库仍启用，请先由维护者停用，避免与人工恢复竞争。')
        if await session.scalar(select(exists().where(KnowledgeUploadJob.content_sha256 == document_id))):
            reasons.append('此文档属于上传治理链路，需保留原上传任务的关系与图示发布语义，不通过索引恢复替代。')
        available = [source for source in sources if source.ready and source.missing_since is None
                     and source.seen != 0 and source.error_code is None and source.size_bytes == document.size_bytes]
        if not available:
            reasons.append('缺少已登记且可用的扫描来源，请先由维护者核对来源；预览不打开 PDF。')
        if revision and (revision.collection_name != self.settings.knowledge_ingest_collection
                         or revision.embedding_model != self.settings.knowledge_embedding_model
                         or revision.vector_mode != 'dense-only'):
            reasons.append('索引集合或向量模型与当前配置不一致，禁止混用缓存。')
        cache = {'status': 'not_inspected', 'fingerprints': {}}
        if not reasons and revision:
            cache = await blocking_io(inspect_cache, self.settings, document_id, revision.id, revision.chunk_count,
                revision.page_count, revision.pipeline_version, revision.collection_name, revision.embedding_model)
            if cache['status'] != 'ready':
                reasons.append('既有切片或向量缓存缺失、超限或校验失败；不会回退解析 PDF 或重新调用向量模型。')
        state = {'document_id': document.id, 'latest': revision_view(revision, now),
            'published': revision_view(published, now), 'source_states': [
                [source.id, source.sha256, source.published_sha256, source.size_bytes, source.mtime_ns,
                 source.ready, source.seen, iso(source.missing_since), source.error_code] for source in sources],
            'lease_token': revision.lease_token if revision else None,
            'lease_expires_at': iso(revision.lease_expires_at) if revision else None,
            'next_attempt_at': iso(revision.next_attempt_at) if revision else None,
            'cache': cache['fingerprints'], 'batch_size': self.settings.embedding_batch_size,
            'pipeline_version': revision.pipeline_version if revision else None,
            'collection': self.settings.knowledge_ingest_collection, 'model': self.settings.knowledge_embedding_model,
            'bm25_collection': self.settings.knowledge_native_bm25_collection if self.settings.knowledge_native_bm25_enabled else None}
        fingerprint = request_hash(OPERATION, {'state': state, 'expires_at': expires_at})
        return {'document_id': document.id, 'title': document.title, 'latest': state['latest'], 'published': state['published'],
            'eligible': not reasons, 'blockers': reasons, 'cache_status': cache['status'], 'snapshot_hash': fingerprint,
            'expires_at': expires_at, 'source_count': len(available),
            'scope': '仅单份既有向量索引重放；不解析 PDF、不调用 OCR 或向量模型、不撤回旧发布版本。'}, cache, available

    async def preview(self, document_id):
        async with self.sessions() as session, session.begin():
            await self.authorize(session)
            value, _, _ = await self.snapshot(session, document_id)
            return value

    async def inventory(self, offset, limit, status):
        async with self.sessions() as session, session.begin():
            await self.authorize(session)
            now = await session.scalar(select(func.utc_timestamp()))
            statement = select(KnowledgeDocument, KnowledgeRevision).join(KnowledgeRevision,
                KnowledgeDocument.latest_revision_id == KnowledgeRevision.id)
            statement = statement.where(KnowledgeRevision.status == status) if status else statement.where(
                KnowledgeRevision.status.in_(('failed', 'needs_ocr', 'queued', *ACTIVE_STATUSES)))
            total = await session.scalar(select(func.count()).select_from(statement.subquery()))
            rows = (await session.execute(statement.order_by(KnowledgeDocument.updated_at.desc(),
                KnowledgeDocument.id).offset(offset).limit(limit))).all()
            identifiers = [document.published_revision_id for document, _ in rows if document.published_revision_id]
            published = {record.id: record for record in await session.scalars(select(KnowledgeRevision).where(KnowledgeRevision.id.in_(identifiers)))} if identifiers else {}
            return {'items': [{'document_id': document.id, 'title': document.title, 'latest': revision_view(revision, now),
                'published': revision_view(published.get(document.published_revision_id), now)} for document, revision in rows],
                'total': total, 'offset': offset, 'limit': limit}

    async def receipt(self, key):
        async with self.sessions() as session, session.begin():
            await self.authorize(session)
            prior = await session.get(CatalogAdminCommand, (self.owner, key))
            if prior is None or prior.operation != OPERATION:
                raise PlatformError('RESOURCE_NOT_FOUND', '未找到本人的恢复回执。', 404)
            return prior.result_json

    async def confirm(self, payload):
        digest = request_hash(OPERATION, payload.model_dump())
        try:
            async with self.sessions() as session, session.begin():
                await self.authorize(session)
                prior = await session.get(CatalogAdminCommand, (self.owner, payload.idempotency_key))
                if prior:
                    check_idempotency(prior.request_hash, digest)
                    if prior.operation != OPERATION:
                        raise conflict('请求键已被其他操作使用。')
                    return prior.result_json
                now = await session.scalar(select(func.utc_timestamp()))
                current_epoch = now.replace(tzinfo=UTC).timestamp()
                if not current_epoch < payload.expires_at <= current_epoch + 300:
                    raise conflict('预览已过期，请重新核对。')
                preview, _, _ = await self.snapshot(session, payload.document_id, lock=True, expires_at=payload.expires_at)
                if not preview['eligible'] or preview['snapshot_hash'] != payload.snapshot_hash:
                    raise conflict()
                now = await session.scalar(select(func.utc_timestamp()))
                if now.replace(tzinfo=UTC).timestamp() >= payload.expires_at:
                    raise conflict('预览已过期，请重新核对。')
                result = {'idempotency_key': payload.idempotency_key, 'status': 'approved',
                    'document_id': payload.document_id, 'revision_id': preview['latest']['revision_id'],
                    'snapshot_hash': payload.snapshot_hash, 'approved_at': iso(now),
                    'preview_expires_at': payload.expires_at,
                    'execute_before': iso(now + timedelta(minutes=15)),
                    'message': '已登记单份批准，尚未执行。维护者须显式执行恢复命令；不会启动入库服务。'}
                session.add(CatalogAdminCommand(owner_id=self.owner, idempotency_key=payload.idempotency_key,
                    operation=OPERATION, request_hash=digest, result_json=result))
                append_audit(session, actor=self.owner, action=OPERATION + '.approve', target_type='knowledge_revision',
                    target_id=result['revision_id'], command_ref=payload.idempotency_key, request_hash=digest,
                    summary={'document_id': payload.document_id, 'count': 1, 'status': 'approved'})
            return result
        except IntegrityError:
            async with self.sessions() as session, session.begin():
                await self.authorize(session)
                prior = await session.get(CatalogAdminCommand, (self.owner, payload.idempotency_key))
                if prior and prior.operation == OPERATION:
                    check_idempotency(prior.request_hash, digest)
                    return prior.result_json
            raise conflict() from None

    async def _index(self, revision, cache, guard, writer_factory, *, verify_only):
        writer = writer_factory(self.settings)
        try:
            async with asyncio.timeout(180):
                return await replay_cache(self.settings, revision, cache['fingerprints'], writer, guard,
                                          verify_only=verify_only)
        except IndexMismatch:
            raise conflict('索引与批准修订不一致，未切换发布版本。请重新预览。') from None
        except (IngestionError, TimeoutError, OSError):
            raise PlatformError('KNOWLEDGE_RECOVERY_UNAVAILABLE',
                                '暂时无法核对索引，请保留原命令并读取回执。', 503) from None
        finally:
            await blocking_io(writer.close)

    async def execute(self, key, *, writer_factory=RecoveryVectorWriter):
        # 索引回读成功后先提交原命令的检查点。发布事务失败时，重试只再核对和发布。
        async with self.sessions() as session, session.begin():
            command, approved, revision, cache, guard = await self._execution_target(session, key)
            if approved['status'] == 'published':
                return approved
            if approved['status'] == 'approved':
                result = await self._index(revision, cache, guard, writer_factory, verify_only=False)
                now = await session.scalar(select(func.utc_timestamp()))
                command.result_json = {**approved, 'status': 'indexed_pending_publication',
                    'indexed_chunks': result['indexed_chunks'], 'indexed_at': iso(now),
                    'message': '索引已完成回读，发布尚未确认。请按原命令核对发布状态。'}

        async with self.sessions() as session, session.begin():
            command, approved, revision, cache, guard = await self._execution_target(session, key)
            if approved['status'] == 'published':
                return approved
            indexed = approved.get('indexed_chunks')
            if approved['status'] != 'indexed_pending_publication' or indexed != revision.chunk_count:
                raise conflict('索引回执与批准修订不一致，请重新核对。')
            # 跨事务后依据批准缓存重新回读两个集合。即使索引缺失也不在发布阶段补写。
            await self._index(revision, cache, guard, writer_factory, verify_only=True)
            _, _, _, sources = await self.records(session, approved['document_id'], lock=True)
            await guard()
            published_at = await self.publish_recovered(session, revision, sources)
            now = await session.scalar(select(func.utc_timestamp()))
            receipt = {**approved, 'status': 'published',
                'indexed_chunks': indexed, 'indexed_at': approved.get('indexed_at', iso(now)),
                'published_at': iso(published_at),
                'bm25_collection': self.settings.knowledge_native_bm25_collection if self.settings.knowledge_native_bm25_enabled else None,
                'message': '已完成单份索引回读、来源元数据复核和关系库发布。'}
            command.result_json = receipt
            append_audit(session, actor=self.owner, action=OPERATION + '.execute',
                target_type='knowledge_revision', target_id=revision.id, command_ref=key,
                request_hash=command.request_hash,
                summary={'document_id': revision.document_id, 'count': indexed,
                         'status': 'published'})
        return receipt

    async def _execution_target(self, session, key):
        await self.authorize(session)
        command = await session.get(CatalogAdminCommand, (self.owner, key), with_for_update=True)
        if command is None or command.operation != OPERATION:
            raise PlatformError('RESOURCE_NOT_FOUND', '未找到本人的恢复审批。', 404)
        approved = command.result_json
        if approved.get('status') == 'published':
            return command, approved, None, None, None
        if approved.get('status') not in {'approved', 'indexed_pending_publication'} or 'preview_expires_at' not in approved:
            raise conflict('此审批不可执行，请重新预览并审批。')
        deadline = datetime.fromisoformat(approved['execute_before'].replace('Z', '+00:00'))

        async def guard():
            await self.authorize(session)
            now = await session.scalar(select(func.utc_timestamp()))
            if now.replace(tzinfo=UTC) >= deadline:
                raise conflict('恢复执行批准已过期；已发布版本保持不变。')

        await guard()
        await session.get(KnowledgeScan, 1, with_for_update=True)
        preview, cache, sources = await self.snapshot(session, approved['document_id'], lock=True,
            expires_at=approved['preview_expires_at'])
        if not preview['eligible'] or preview['snapshot_hash'] != approved['snapshot_hash']:
            raise conflict()
        revision = await session.get(KnowledgeRevision, approved['revision_id'], with_for_update=True)
        if revision is None or revision.id != preview['latest']['revision_id']:
            raise conflict()
        return command, approved, revision, cache, guard

    async def publish_recovered(self, session, revision, sources):
        document = await session.get(KnowledgeDocument, revision.document_id, with_for_update=True)
        usable = [] if document is None else [source for source in sources if source.ready and source.missing_since is None and source.seen
            and source.error_code is None and source.sha256 == document.id and source.size_bytes == document.size_bytes]
        if document is None or document.latest_revision_id != revision.id or revision.chunk_count <= 0 or not usable:
            raise conflict('来源或文档版本已变化，未切换发布指针。')
        now = await session.scalar(select(func.utc_timestamp()))
        revision.status = 'published'
        revision.published_at = now
        revision.error_code = None
        revision.embedded_chunks = revision.chunk_count
        revision.indexed_chunks = revision.chunk_count
        revision.lease_owner = None
        revision.lease_expires_at = None
        document.published_revision_id = revision.id
        document.updated_at = now
        for source in usable:
            source.published_sha256 = document.id
        return now
