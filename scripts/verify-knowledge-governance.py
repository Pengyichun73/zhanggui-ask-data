"""本地 S4 浏览器联调。使用临时数据库和图像，不读取运行环境凭据。"""

import argparse
import asyncio
import base64
import hashlib
import io
import secrets
import socket
import tempfile
from pathlib import Path
from unittest.mock import AsyncMock, patch

import uvicorn
from fastapi import FastAPI
from fastapi.responses import JSONResponse
from fastapi.staticfiles import StaticFiles
from playwright.async_api import async_playwright, expect
from sqlalchemy import event, select
from sqlalchemy.ext.asyncio import async_sessionmaker, create_async_engine

from zhanggui.api.routes import knowledge, knowledge_uploads, platform
from zhanggui.catalog.media_models import CatalogGallery, CatalogImage
from zhanggui.core.config import Settings
from zhanggui.core.errors import PlatformError
from zhanggui.knowledge.capability import KnowledgeExecutor, to_blocks
from zhanggui.knowledge.figures import ticket
from zhanggui.knowledge.ingestion.models import (KnowledgeDocument, KnowledgeDocumentRelation, KnowledgeFigureAsset,
    KnowledgeRevision, KnowledgeScan, KnowledgeSource, KnowledgeUploadJob)
from zhanggui.knowledge.ingestion.pipeline import MARKDOWN_VERSION, pipeline_version
from zhanggui.knowledge.repository import KnowledgeChunk
from zhanggui.storage.models import Base, PlatformMessage, PlatformRun, PlatformSession, utc_now_naive
from zhanggui.storage.repository import PlatformRepository


ROOT = Path(__file__).resolve().parents[1]
CONTENT = b'Isolated knowledge acceptance manual.'
DOC = hashlib.sha256(CONTENT).hexdigest()
REV, FIGURE = 'a' * 64, 'b' * 64
NOTE, NOTE_REV, EDGE = 'd' * 64, 'e' * 64, 'f' * 64
IMAGE = base64.b64decode('iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAQAAAC1HAwCAAAAC0lEQVR42mP8/x8AAwMCAO+/ad8AAAAASUVORK5CYII=')


def owner(subject):
    return 'access:' + hashlib.sha256(subject.encode()).hexdigest()[:48]


class ImageBody(io.BytesIO):
    def release_conn(self):
        pass


REPLACEMENT_IMAGE = IMAGE + b'isolated-second-version'


async def seed(engine, sessions, settings):
    tables = [model.__table__ for model in (PlatformRun, PlatformMessage, PlatformSession, KnowledgeDocument,
        KnowledgeRevision, KnowledgeSource, KnowledgeScan, KnowledgeDocumentRelation, KnowledgeFigureAsset, KnowledgeUploadJob, CatalogGallery, CatalogImage)]
    async with engine.begin() as connection:
        await connection.run_sync(lambda sync: Base.metadata.create_all(sync, tables=tables))
    chunk = KnowledgeChunk('chunk', '隔离验收正文', '验收手册', '', '验收手册', 1, DOC, 1, 1, REV)
    figure = {'figureId': FIGURE, 'documentId': DOC, 'revisionId': REV, 'page': 1, 'caption': '接口位置',
              **ticket(settings, FIGURE, 'illustrated', owner('reader')), 'expiresAt': '2001-01-01T00:00:00Z'}
    async with sessions() as session, session.begin():
        session.add(KnowledgeDocument(id=DOC, sha256=DOC, title='验收手册', size_bytes=len(CONTENT), latest_revision_id=REV, published_revision_id=REV))
        session.add(KnowledgeRevision(id=REV, document_id=DOC, pipeline_version=pipeline_version(settings, MARKDOWN_VERSION),
            collection_name=settings.knowledge_ingest_collection, embedding_model=settings.knowledge_embedding_model, status='published', page_count=1, chunk_count=1))
        session.add(KnowledgeSource(id='c' * 64, sha256=DOC, published_sha256=DOC, relative_path='manual.md', seen=1,
            mtime_ns=1, size_bytes=len(CONTENT), stable_since=utc_now_naive(), ready=True))
        session.add(KnowledgeDocument(id=NOTE, sha256=NOTE, title='验收勘误', size_bytes=8, latest_revision_id=NOTE_REV, published_revision_id=NOTE_REV))
        session.add(KnowledgeRevision(id=NOTE_REV, document_id=NOTE, pipeline_version='fixture', collection_name=settings.knowledge_ingest_collection,
            embedding_model=settings.knowledge_embedding_model, status='published', page_count=1, chunk_count=1))
        session.add(KnowledgeSource(id=NOTE, sha256=NOTE, published_sha256=NOTE, relative_path='errata.md', seen=1,
            mtime_ns=1, size_bytes=8, stable_since=utc_now_naive(), ready=True))
        session.add(KnowledgeDocumentRelation(id=EDGE, source_doc_id=NOTE, target_doc_id=DOC, relation_type='errata',
            priority=200, created_by=owner('admin'), summary='隔离演练关系'))
        session.add(KnowledgeFigureAsset(id=FIGURE, document_id=DOC, revision_id=REV, page_number=1, caption='接口位置',
            minio_bucket=settings.knowledge_figures_bucket, minio_object_key='fixture.png', sha256=hashlib.sha256(IMAGE).hexdigest()))
        for name, figures in [('historical', []), ('illustrated', [figure])]:
            blocks = to_blocks('已保存的手册答复 [1]', [chunk], figures)
            if name == 'historical':
                for marker in ('a','b'):
                    session.add(CatalogImage(id=marker*32, sku_id='fixture', sort_order=0, object_key=marker*64,
                        sha256=marker*64, size_bytes=10, width=1, height=1, alt='验收', source_note='合成', license='合成', created_by='fixture'))
                session.add(CatalogGallery(sku_id='fixture', default_image_id='a'*32))
                blocks.append({'type':'product_cards','schemaVersion':'catalog-blocks.v1','fallbackText':'目录型号',
                    'items':[{'skuId':'fixture','name':'隔离型号','brand':'合成','modelCode':'fixture','catalogVersion':1,'documentCount':0,'specificationSummary':[]}]})
            session.add(PlatformSession(id=name, owner_id=owner('reader'), mode='knowledge', title=name))
            session.add(PlatformRun(id=name, session_id=name, owner_id=owner('reader'), mode='knowledge', capability_id='knowledge.query',
                status='completed', input_json={}, result_json={'blocks': blocks}, idempotency_key=name))
            session.add(PlatformMessage(id=name, session_id=name, run_id=name, role='assistant', blocks_json=blocks))


async def retrieved_documents(settings, sessions):
    executor = KnowledgeExecutor(settings, sessions)
    def candidates(vector, *, revision_ids, limit):
        return [KnowledgeChunk(rev, '仅用于本地回滚演练的资料。' * 12, '验收资料', '', '', .95, doc, 1, 1, rev)
                for doc, rev in ((DOC, REV), (NOTE, NOTE_REV)) if rev in revision_ids]

    with patch('zhanggui.knowledge.capability.KnowledgeVectorStore') as store, patch.object(executor, '_embed', new=AsyncMock(return_value=[0.])), \
            patch('zhanggui.knowledge.capability.SiliconFlowReranker') as reranker:
        store.return_value.has_collection.return_value = True
        store.return_value.search.side_effect = candidates
        reranker.return_value.__aenter__ = AsyncMock()
        reranker.return_value.rerank = AsyncMock(side_effect=lambda query, texts, limit: [(idx, .8) for idx in range(len(texts))])
        return [chunk.document_id for chunk in await executor.retrieve('使用方法', revision_ids=[REV])]


async def exercise(browser, origin, settings, secret, sessions):
    def headers(subject):
        return {'X-Zhanggui-Gateway-Key': secret, 'X-Zhanggui-Subject': subject}

    admin = await browser.new_context(base_url=origin, extra_http_headers=headers('admin'))
    reader = await browser.new_context(base_url=origin, extra_http_headers=headers('reader'))
    for context in (admin, reader):
        await context.route('**/*', lambda route: route.continue_() if route.request.url.startswith(origin + '/') else route.abort())
    try:
        page = await admin.new_page()
        errors = []
        page.on('pageerror', lambda exc: errors.append(str(exc)))
        await page.goto('/#/knowledge')
        await page.get_by_text('上传新资料', exact=True).click()
        upload = page.get_by_label('资料文件（PDF / Markdown）')
        for content, message in [(CONTENT, '发现可复用'), (b'New isolated document', '此内容需要处理')]:
            await upload.set_input_files({'name': 'acceptance.md', 'mimeType': 'text/markdown', 'buffer': content})
            await page.get_by_role('button', name='检查重复与上传内容').click()
            await expect(page.get_by_text(message, exact=False)).to_be_visible()
            async with page.expect_response(lambda response: response.url.endswith('/admin/knowledge/uploads') and response.request.method == 'POST') as pending:
                await page.get_by_role('button', name='确认提交').click()
            response = await pending.value
            assert response.status == (200 if content == CONTENT else 202), response.status
            job_id = (await response.json())['job_id']
            await expect(page.get_by_role('status').filter(has_text=job_id)).to_be_visible()
        await page.get_by_text('我的最近上传回执', exact=True).click()
        await expect(page.locator('.governance-panel li')).to_have_count(2)
        await page.goto(f'/#/knowledge/documents/{DOC}')
        await page.get_by_text('补充或替换这份资料', exact=True).click()
        await page.get_by_label('补充文字（与文件二选一）').fill('隔离演练补充。')
        await page.get_by_role('button', name='检查重复与上传内容').click()
        await page.get_by_role('button', name='确认提交').click()
        await expect(page.get_by_role('status').filter(has_text='已受理')).to_be_visible()
        await page.get_by_role('combobox', name='资料治理操作', exact=True).select_option('supersede')
        await page.get_by_label('替换的发布来源').select_option('c' * 64)
        await page.get_by_label('资料文件（PDF / Markdown）').set_input_files({'name':'replacement.md','mimeType':'text/markdown','buffer':b'Replacement'})
        await page.get_by_role('button', name='检查重复与上传内容').click()
        await expect(page.get_by_text('发布成功后将切换所选来源。', exact=False)).to_be_visible()
        async with page.expect_response(lambda res: res.url.endswith('/admin/knowledge/uploads') and res.request.method == 'POST') as replacement:
            await page.get_by_role('button', name='确认提交').click()
        assert (await replacement.value).status == 202
        assert (await reader.request.get('/api/v1/admin/knowledge/uploads')).status == 403
        assert (await reader.request.get(f'/api/v1/admin/knowledge/uploads/{job_id}')).status == 403
        assert (await reader.request.post('/api/v1/admin/knowledge/uploads', data=b'ignored')).status == 403
        assert (await admin.request.post('/api/v1/admin/knowledge/uploads', data=b'ignored')).status == 403
        viewer = await reader.new_page()
        viewer.on('pageerror', lambda exc: errors.append(str(exc)))
        await viewer.goto(f'/#/knowledge/documents/{DOC}')
        await expect(viewer.get_by_text('资料关系与图示', exact=True)).to_be_visible()
        await expect(viewer.locator('.governance-panel form')).to_have_count(0)
        refs = [{'localId': name, 'sessionId': name, 'mode': 'knowledge', 'runId': name} for name in ('historical', 'illustrated')]
        await viewer.evaluate('(refs) => localStorage.setItem("zhanggui.session-references.v1", JSON.stringify({version:1,references:refs}))', refs)
        await viewer.reload()
        await viewer.goto('/#/sessions/historical')
        await expect(viewer.get_by_text('已保存的手册答复', exact=False).first).to_be_visible()
        await expect(viewer.locator('.figure-evidence')).to_have_count(0)
        async with viewer.expect_response(lambda res: '/media/kb/figures/' in res.url) as renewal:
            await viewer.goto('/#/sessions/illustrated')
        assert (await renewal.value).status == 200
        media_url = (await renewal.value).url
        etag = (await renewal.value).headers['etag']
        assert (await reader.request.get(media_url, headers={'If-None-Match':etag})).status == 304
        assert (await admin.request.get(media_url, headers={'If-None-Match':etag})).status == 404
        await expect(viewer.locator('.figure-thumbnail img:not(.pending)')).to_be_visible()
        await viewer.get_by_role('button', name='查看原图').click()
        await expect(viewer.get_by_role('dialog')).to_be_visible()
        await viewer.keyboard.press('Escape')
        figure_path = f'/api/v1/knowledge/figures/{FIGURE}/presign?run_id=illustrated'
        assert (await admin.request.post(figure_path)).status == 404
        async def historical_card():
            history = await (await reader.request.get('/api/v1/sessions/historical/messages')).json()
            return next(block['items'][0] for msg in history['items'] for block in msg['blocks'] if block['type'] == 'product_cards')
        settings.catalog_media_enabled = True
        assert (await historical_card())['coverUrl'].endswith('?v=aaaaaaaa')
        async with sessions() as session, session.begin():
            asset = await session.get(KnowledgeFigureAsset, FIGURE)
            asset.sha256 = hashlib.sha256(REPLACEMENT_IMAGE).hexdigest()
            asset.minio_object_key = 'replacement.png'
            gallery = await session.get(CatalogGallery, 'fixture')
            gallery.default_image_id = 'b'*32
        card = await historical_card()
        assert card['coverUrl'].endswith('?v=bbbbbbbb') and card['catalogVersion'] == 1
        history = await (await reader.request.get('/api/v1/sessions/illustrated/messages')).json()
        gallery = next(block for msg in history['items'] for block in msg['blocks'] if block['type'] == 'figure_gallery')
        assert '?v=' + hashlib.sha256(REPLACEMENT_IMAGE).hexdigest()[:8] + '&' in gallery['figures'][0]['url']
        assert await (await reader.request.get(gallery['figures'][0]['url'])).body() == REPLACEMENT_IMAGE
        assert (await reader.request.get(media_url, headers={'If-None-Match':etag})).status == 404
        settings.knowledge_figures_enabled = False
        assert (await reader.request.post(figure_path)).status == 404
        await viewer.reload()
        await expect(viewer.get_by_text('图示暂不可读取', exact=True)).to_be_visible()
        await expect(viewer.get_by_text('已保存的手册答复', exact=False).first).to_be_visible()
        assert await retrieved_documents(settings, sessions) == [NOTE, DOC]
        settings.knowledge_relations_enabled = False
        assert await retrieved_documents(settings, sessions) == [DOC]
        settings.knowledge_relations_enabled = True
        assert await retrieved_documents(settings, sessions) == [NOTE, DOC]
        await page.get_by_role('button', name='撤销关联').click()
        await page.get_by_role('button', name='确认撤销').click()
        await expect(page.get_by_text('暂无已登记的资料关系。')).to_be_visible()
        assert await retrieved_documents(settings, sessions) == [DOC]
        settings.knowledge_uploads_enabled = False
        await page.goto('/#/knowledge')
        await expect(page.get_by_text('知识自动入库', exact=True)).to_be_visible()
        assert (await admin.request.get('/api/v1/knowledge/access')).ok
        assert (await admin.request.get('/api/v1/admin/knowledge/uploads')).status == 403
        settings.knowledge_figures_enabled = settings.knowledge_relations_enabled = settings.knowledge_uploads_enabled = True
        await viewer.reload()
        await expect(viewer.locator('.figure-thumbnail img:not(.pending)')).to_be_visible()
        async with sessions() as session:
            statuses = list(await session.scalars(select(KnowledgeUploadJob.status)))
            assert sorted(statuses) == ['accepted'] * 3 + ['deduplicated']
        assert not errors, errors
    finally:
        await reader.close()
        await admin.close()


async def run(executable):
    dist = ROOT / 'frontend/dist'
    if not (dist / 'index.html').exists():
        raise RuntimeError('请先构建当前前端。')
    with tempfile.TemporaryDirectory() as folder, socket.socket() as listener:
        listener.bind(('127.0.0.1', 0))
        origin = f'http://127.0.0.1:{listener.getsockname()[1]}'
        secret = secrets.token_hex(32)
        settings = Settings(APP_ENV='production', TRUSTED_GATEWAY_SECRET=secret, KNOWLEDGE_UPLOADS_ENABLED=True,
            KNOWLEDGE_GOVERNANCE_READ_ENABLED=True, KNOWLEDGE_FIGURES_ENABLED=True, KNOWLEDGE_RELATIONS_ENABLED=True,
            CATALOG_ADMIN_OWNER_IDS=owner('admin'), CATALOG_ADMIN_ORIGINS=origin, KNOWLEDGE_UPLOAD_DIR=folder,
            KNOWLEDGE_FIGURES_SECRET_KEY=secrets.token_hex(32), KNOWLEDGE_FIGURES_ACCESS_KEY='isolated', SILICONFLOW_API_KEY='isolated')
        engine = create_async_engine('sqlite+aiosqlite:///:memory:')
        event.listen(engine.sync_engine, 'connect', lambda conn, _: conn.create_function('utc_timestamp', 0, lambda: utc_now_naive().isoformat()))
        sessions = async_sessionmaker(engine, expire_on_commit=False)
        await seed(engine, sessions, settings)
        app = FastAPI()
        from zhanggui.api.media_router import router as media_router
        app.include_router(media_router)
        for router in (knowledge.router, knowledge_uploads.router, platform.router):
            app.include_router(router, prefix='/api/v1')
        app.state.settings, app.state.session_factory, app.state.customer_session_factory = settings, sessions, None
        app.state.repository = PlatformRepository(sessions, 60)
        app.state.knowledge_upload_gate, app.state.original_gate = asyncio.Semaphore(1), asyncio.Semaphore(2)
        from zhanggui.capabilities.registry import CapabilityRegistry
        app.state.capabilities = CapabilityRegistry()

        @app.exception_handler(PlatformError)
        async def error_response(request, exc):
            return JSONResponse({'error': {'code': exc.code, 'message': exc.message}}, status_code=exc.status_code)

        app.mount('/', StaticFiles(directory=dist, html=True))
        server = uvicorn.Server(uvicorn.Config(app, log_level='warning', access_log=False))
        task = asyncio.create_task(server.serve(sockets=[listener]))
        try:
            async with asyncio.timeout(10):
                while not server.started:
                    if task.done(): await task
                    await asyncio.sleep(.05)
            async with async_playwright() as playwright:
                browser = await playwright.chromium.launch(executable_path=executable)
                try:
                    with patch('zhanggui.knowledge.figures.minio_client') as client:
                        client.return_value.get_object.side_effect = lambda bucket, key: ImageBody(REPLACEMENT_IMAGE if key == 'replacement.png' else IMAGE)
                        await exercise(browser, origin, settings, secret, sessions)
                finally:
                    await browser.close()
        finally:
            server.should_exit = True
            await task
            await engine.dispose()
    print('PASS: administrator uploads, duplicate receipt, reader isolation, history replay, versioned media, ETag and rollback')


if __name__ == '__main__':
    parser = argparse.ArgumentParser()
    parser.add_argument('--browser', required=True, help='现有 Chrome 或 Edge 可执行文件')
    asyncio.run(run(parser.parse_args().browser))
