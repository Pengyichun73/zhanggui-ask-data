import asyncio
import hashlib
import io
import json
import logging
import uuid
from datetime import timedelta
from pathlib import Path

from sqlalchemy import func, select, text
from sqlalchemy.dialects.mysql import insert

from zhanggui.catalog.media import transcode
from zhanggui.core.errors import PlatformError
from zhanggui.knowledge.figures import figure_client, read_asset
from zhanggui.catalog.models import DocumentLink, Sku
from zhanggui.core.async_io import blocking_io
from zhanggui.core.config import load_settings
from zhanggui.core.database import create_database_engine, create_session_factory
from zhanggui.knowledge.ingestion.artifacts import file_hash, read_source, source_path
from zhanggui.knowledge.ingestion.errors import IngestionError, LeaseLost
from zhanggui.knowledge.ingestion.models import (
    ACTIVE_STATUSES, KnowledgeDocument, KnowledgeFigureAsset, KnowledgeRevision, KnowledgeSource, KnowledgeUploadJob, KnowledgeVisibility,
)
from zhanggui.knowledge.ingestion.pipeline import MARKDOWN_VERSION, Pipeline
from zhanggui.knowledge.ingestion.repository import Lease, Repository, Source


def markdown(path):
    try:
        content = path.read_text(encoding='utf-8-sig').strip()
    except UnicodeError:
        raise IngestionError('MARKDOWN_INVALID') from None
    if not content or '\x00' in content:
        raise IngestionError('MARKDOWN_INVALID')
    return {'parser': MARKDOWN_VERSION, 'pages': [{'page_number': 1, 'text': content}], 'page_count': 1}


def figure_inputs(folder, records, original):
    with original.open('rb') as stream:
        reader = None
        for index, record in enumerate(records):
            if 'pdf_image' in record:
                from pypdf import PdfReader
                if reader is None:
                    reader = PdfReader(stream)
                try:
                    image = reader.pages[record['page'] - 1].images[record['pdf_image'] - 1]
                except (IndexError, KeyError):
                    raise IngestionError('PDF_FIGURE_NOT_FOUND') from None
                media_type = {'.jpg': 'image/jpeg', '.jpeg': 'image/jpeg', '.png': 'image/png', '.webp': 'image/webp'}.get(Path(image.name).suffix.lower())
                if not media_type:
                    raise IngestionError('PDF_FIGURE_FORMAT_UNSUPPORTED')
                yield record, image.data, media_type
            else:
                data = (folder / f'figure-{index}').read_bytes()
                if hashlib.sha256(data).hexdigest() != record['sha256']:
                    raise IngestionError('SOURCE_CHANGED')
                yield record, data, record['mime']


def prepare_figures(settings, folder, original, doc_id, revision_id, page_count):
    records = json.loads((folder / 'figures.json').read_text(encoding='utf8'))
    if not records:
        return []
    if any(not 1 <= record['page'] <= page_count for record in records):
        raise IngestionError('FIGURE_PAGE_INVALID')
    client = figure_client(settings)
    figures, seen, page_indices = [], set(), {}
    for record, data, media_type in figure_inputs(folder, records, original):
        image, width, height = transcode(data, media_type)
        digest = hashlib.sha256(image).hexdigest()
        figure_id = hashlib.sha256(f"{revision_id}:{record['page']}:{digest}".encode()).hexdigest()
        if figure_id in seen:
            continue
        seen.add(figure_id)
        page_indices[record['page']] = page_indices.get(record['page'], 0) + 1
        key = f"{doc_id}/{revision_id}/p{record['page']}/{figure_id}.webp"
        from minio.error import MinioException
        from urllib3.exceptions import HTTPError
        try:
            client.put_object(settings.knowledge_figures_bucket, key, io.BytesIO(image), len(image), content_type='image/webp')
        except (MinioException, HTTPError, OSError):
            raise IngestionError('FIGURE_STORAGE_WRITE_FAILED') from None
        asset = KnowledgeFigureAsset(id=figure_id, document_id=doc_id, revision_id=revision_id,
            page_number=record['page'], figure_index=page_indices[record['page']], sha256=digest, caption=record['caption'], width=width, height=height,
            minio_bucket=settings.knowledge_figures_bucket, minio_object_key=key, mime_type='image/webp')
        read_asset(settings, asset)
        figures.append(asset)
    return figures


async def link_sku(session, job, revision_id, source_id):
    if job.upload_mode == 'supersede':
        other_source = await session.scalar(select(KnowledgeSource.id).where(
            KnowledgeSource.published_sha256 == job.target_doc_id, KnowledgeSource.id != source_id).limit(1).with_for_update())
        links = list(await session.scalars(select(DocumentLink).where(DocumentLink.document_id == job.target_doc_id).with_for_update()))
        if not other_source and any(row.sku_id != job.linked_sku_id for row in links):
            raise IngestionError('OTHER_SKU_STILL_REFERENCES_TARGET')
    if not job.linked_sku_id:
        return
    sku = await session.get(Sku, job.linked_sku_id, with_for_update=True)
    if not sku:
        raise IngestionError('SKU_NOT_FOUND')
    if job.upload_mode == 'supplement':
        linked = set(await session.scalars(select(DocumentLink.sku_id).where(
            DocumentLink.document_id == job.target_doc_id, DocumentLink.confirmed.is_(True)).with_for_update()))
        if sku.id not in linked:
            raise IngestionError('SKU_TARGET_LINK_MISSING')
        if linked != {sku.id}:
            raise IngestionError('SKU_SUPPLEMENT_SCOPE_AMBIGUOUS')
        return
    if job.upload_mode == 'supersede':
        matches = [row for row in links if row.sku_id == sku.id]
        if len(matches) != 1:
            raise IngestionError('SKU_TARGET_LINK_AMBIGUOUS')
        link = matches[0]
    else:
        link = await session.scalar(select(DocumentLink).where(DocumentLink.sku_id == sku.id,
            DocumentLink.document_id == job.content_sha256).with_for_update())
        if link and link.revision_id == revision_id and link.confirmed:
            return
        if not link:
            link = DocumentLink(id=uuid.uuid4().hex, sku_id=sku.id)
            session.add(link)
    link.title = job.filename
    link.document_id = link.source_document_sha256 = job.content_sha256
    link.source_url = None
    link.revision_id = revision_id
    link.basis = job.summary or '管理员显式关联的资料，不构成历史订单型号核验。'
    link.confirmed = True
    sku.catalog_version += 1


class UploadWorker:
    def __init__(self, sessions, settings):
        self.sessions = sessions
        self.settings = settings.model_copy(update={'knowledge_source_dir': settings.knowledge_upload_dir})
        self.root = Path(settings.knowledge_upload_dir)
        self.repo = Repository(sessions)
        self.owner = uuid.uuid4().hex
        self.pdf = Pipeline(self.repo, self.settings)
        self.md = Pipeline(self.repo, self.settings, parser=markdown, parser_version=MARKDOWN_VERSION)

    async def process(self, job_id):
        lease = None
        try:
            async with self.sessions() as session, session.begin():
                job = await session.get(KnowledgeUploadJob, job_id, with_for_update=True)
                if job.status not in ('accepted', 'queued'):
                    return False
                path = source_path(self.root, job.local_raw_key)
                pipeline = self.md if path.suffix == '.md' else self.pdf
                digest = job.content_sha256
                previous_document = job.target_doc_id if job.upload_mode == 'supersede' else None
                revision_id = pipeline.revision_id(digest)
                stat = path.stat()
                source_id = job.target_source_id or hashlib.sha256(job.local_raw_key.encode()).hexdigest()
                source = Source(source_id, job.local_raw_key, job.size_bytes, stat.st_mtime_ns, True)
                now = await session.scalar(select(func.utc_timestamp()))
                doc_stmt = insert(KnowledgeDocument).values(id=digest, sha256=digest, title=Path(job.filename).stem,
                    size_bytes=job.size_bytes, created_at=now, updated_at=now)
                await session.execute(doc_stmt.on_duplicate_key_update(id=KnowledgeDocument.id))
                doc = await session.get(KnowledgeDocument, digest, with_for_update=True)
                if await session.get(KnowledgeVisibility, digest, with_for_update=True) is None:
                    session.add(KnowledgeVisibility(document_id=digest, visibility="private", version=1))
                rev = await session.get(KnowledgeRevision, revision_id, with_for_update=True)
                if rev and rev.document_id != digest:
                    raise IngestionError('REVISION_SUPERSEDED')
                published = bool(rev and rev.status == 'published' and doc.published_revision_id == revision_id and
                    await session.scalar(select(KnowledgeSource.id).where(KnowledgeSource.published_sha256 == digest).limit(1)))
                if not published:
                    if rev and rev.status in ACTIVE_STATUSES and rev.lease_expires_at and rev.lease_expires_at > now:
                        return False
                    if not rev:
                        rev = KnowledgeRevision(id=revision_id, document_id=digest, pipeline_version=pipeline.version,
                            collection_name=pipeline.writer.collection, embedding_model=self.settings.knowledge_embedding_model,
                            attempts=0, lease_token=0)
                        session.add(rev)
                    if rev.attempts >= self.settings.knowledge_ingest_max_attempts:
                        raise IngestionError('ATTEMPTS_EXHAUSTED')
                    doc.latest_revision_id = revision_id
                    rev.status = 'parsing'
                    rev.next_attempt_at = rev.error_code = None
                    rev.attempts += 1
                    rev.lease_token += 1
                    rev.lease_owner = self.owner
                    rev.lease_expires_at = now + timedelta(seconds=self.settings.knowledge_ingest_lease_seconds)
                    lease = Lease(revision_id, digest, self.owner, rev.lease_token, rev.attempts)
                job.status = 'queued'

            original = pipeline.artifacts.original(digest) if pipeline is self.pdf else pipeline.artifacts.root / digest / 'original.md'
            async def finish(current_lease, selected, count, confirm, figures):
                async with self.sessions() as session, session.begin():
                    record = await session.get(KnowledgeUploadJob, job_id, with_for_update=True)
                    if record.status != 'queued' or record.content_sha256 != digest:
                        raise LeaseLost()
                    doc = await session.get(KnowledgeDocument, digest, with_for_update=True)
                    revision = await session.get(KnowledgeRevision, revision_id, with_for_update=True)
                    if current_lease:
                        await self.repo._leased(session, current_lease)
                    elif (not revision or revision.document_id != digest or revision.status != 'published' or doc.published_revision_id != revision_id
                            or not await session.scalar(select(KnowledgeSource.id).where(KnowledgeSource.published_sha256 == digest).limit(1).with_for_update())):
                        raise IngestionError('REVISION_SUPERSEDED')
                    if record.target_doc_id:
                        await self.repo.activate_relation(session, digest, record.target_doc_id, record.relation_type,
                            record.created_by, record.effective_scope, record.summary)
                    await link_sku(session, record, revision_id, selected.id)
                    existing = await session.get(KnowledgeSource, selected.id, with_for_update=True)
                    if record.upload_mode == 'supersede' and (not existing or existing.published_sha256 != record.target_doc_id):
                        raise IngestionError('SOURCE_CHANGED')
                    if record.upload_mode != 'supersede' and existing and existing.published_sha256 not in (None, digest):
                        raise IngestionError('SOURCE_CHANGED')
                    if current_lease or record.upload_mode == 'supersede':
                        now = await session.scalar(select(func.utc_timestamp()))
                        if existing is None:
                            existing = KnowledgeSource(id=selected.id, stable_since=now)
                            session.add(existing)
                        existing.relative_path, existing.sha256 = selected.relative_path, digest
                        existing.size_bytes, existing.mtime_ns = selected.size_bytes, selected.mtime_ns
                        existing.ready, existing.missing_since, existing.seen = True, None, 0
                        existing.error_code, existing.last_seen_at = None, now
                        await session.flush()
                    if current_lease:
                        await self.repo._publish(session, current_lease, selected, count, confirm)
                    elif await confirm() != digest:
                        raise IngestionError('SOURCE_CHANGED')
                    elif record.upload_mode == 'supersede':
                        existing.published_sha256 = digest
                    for asset in figures:
                        if await session.get(KnowledgeFigureAsset, asset.id):
                            continue
                        last = await session.scalar(select(func.max(KnowledgeFigureAsset.figure_index)).where(
                            KnowledgeFigureAsset.revision_id == revision_id, KnowledgeFigureAsset.page_number == asset.page_number))
                        asset.figure_index = (last or 0) + 1
                        await self.repo.register_figure(session, asset)
                    record.status = 'published' if current_lease else 'deduplicated'
                    record.result_doc_id, record.deduplicated = digest, not bool(current_lease)

            async def process_content():
                if await blocking_io(read_source, self.root, source, pipeline.max_pdf_bytes, original) != digest:
                    raise IngestionError('SOURCE_CHANGED')
                async def publish(current_lease, selected, count, confirm):
                    async with self.sessions() as session:
                        page_count = await session.scalar(select(KnowledgeRevision.page_count).where(KnowledgeRevision.id == revision_id))
                    figures = await blocking_io(prepare_figures, self.settings, self.root / job_id, original, digest, revision_id, page_count)
                    await finish(current_lease, selected, count, confirm, figures)

                if lease is None:
                    await publish(None, source, 0, lambda: blocking_io(file_hash, path))
                else:
                    await pipeline.process(lease, source=source, original=original, publish=publish,
                                           previous_document=previous_document)

            if lease is None:
                await process_content()
            else:
                async def renew():
                    while True:
                        await asyncio.sleep(self.settings.knowledge_ingest_lease_seconds / 3)
                        await self.repo.renew(lease, self.settings.knowledge_ingest_lease_seconds)
                work = asyncio.create_task(process_content())
                heartbeat = asyncio.create_task(renew())
                try:
                    done, _ = await asyncio.wait((work, heartbeat), return_when=asyncio.FIRST_COMPLETED)
                    await (work if work in done else heartbeat)
                finally:
                    work.cancel()
                    heartbeat.cancel()
                    await asyncio.gather(work, heartbeat, return_exceptions=True)
            return True
        except LeaseLost:
            return False
        except Exception as exc:
            code = exc.code if isinstance(exc, (IngestionError, PlatformError)) else 'UPLOAD_GOVERNANCE_CONFLICT' if isinstance(exc, ValueError) else 'UPLOAD_PROCESSING_FAILED'
            if lease:
                try:
                    await self.repo.fail(lease, code, self.settings.knowledge_ingest_max_attempts, self.settings.knowledge_ingest_retry_seconds)
                except LeaseLost:
                    return False
            async with self.sessions() as session, session.begin():
                record = await session.get(KnowledgeUploadJob, job_id, with_for_update=True)
                if record.status in ('accepted','queued'):
                    record.status, record.error_code = 'failed', code
            logging.getLogger(__name__).warning('knowledge.upload.failed', extra={'job_id': job_id, 'error_code': code})
            return True


async def run():
    settings = load_settings()
    if not settings.knowledge_uploads_enabled:
        raise RuntimeError('知识上传治理未启用')
    if settings.database_pool_size + settings.database_max_overflow < 3:
        raise RuntimeError('知识上传 Worker 需要三个数据库连接，用于进程锁、任务及续租')
    engine = create_database_engine(settings)
    sessions = create_session_factory(engine)
    if not engine or not sessions:
        raise RuntimeError('知识上传需要平台数据库')
    worker = UploadWorker(sessions, settings)
    try:
        async with engine.connect() as lock:
            if await lock.scalar(text("SELECT GET_LOCK('zg_knowledge_upload_worker',0)")) != 1:
                raise RuntimeError('已有知识上传 Worker')
            try:
                while await lock.scalar(text("SELECT IS_USED_LOCK('zg_knowledge_upload_worker') = CONNECTION_ID()")):
                    async with sessions() as session:
                        ids = list(await session.scalars(select(KnowledgeUploadJob.id).where(
                            KnowledgeUploadJob.status.in_(('accepted','queued'))).order_by(KnowledgeUploadJob.created_at, KnowledgeUploadJob.id).limit(16)))
                    worked = False
                    for job_id in ids:
                        if await worker.process(job_id):
                            worked = True
                            break
                    if not worked:
                        await asyncio.sleep(2)
            finally:
                await lock.execute(text("SELECT RELEASE_LOCK('zg_knowledge_upload_worker')"))
    finally:
        worker.pdf.writer.close()
        worker.md.writer.close()
        await engine.dispose()


if __name__ == '__main__':
    asyncio.run(run())
