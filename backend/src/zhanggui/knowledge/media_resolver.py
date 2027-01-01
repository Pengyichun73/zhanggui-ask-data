import asyncio
import logging
from contextlib import asynccontextmanager
from urllib.parse import urlencode
import re

from sqlalchemy import exists, select

from zhanggui.catalog.media_models import CatalogGallery, CatalogImage
from zhanggui.knowledge.ingestion.models import KnowledgeDocument, KnowledgeRevision, KnowledgeSource, KnowledgeFigureAsset
from zhanggui.orchestration.delivery import publish
from zhanggui.knowledge.visibility import readable_ids


def figure_url(identifier, digest, run_id):
    return f'/media/kb/figures/{identifier}?' + urlencode({'v': digest[:8], 'run_id': run_id})


def strip_transient_media(blocks):
    cleaned = []
    for block in blocks:
        if block.get('type') == 'figure_gallery':
            block = {**block, 'figures': [{key: value for key, value in item.items() if key not in ('url', 'expiresAt', 'mediaStatus', 'mediaVersion')}
                                          for item in block.get('figures', [])]}
        elif block.get('type') == 'product_cards':
            block = {**block, 'items': [{key: value for key, value in item.items() if key not in ('coverUrl', 'coverStatus', 'mediaVersion')}
                                       for item in block['items']]}
        cleaned.append(block)
    return cleaned


def stored_event(payload):
    block = payload.get('block', {})
    if block.get('type') not in ('figure_gallery', 'product_cards'):
        return payload
    cleaned, = strip_transient_media([block])
    items, url = ('figures', 'url') if block['type'] == 'figure_gallery' else ('items', 'coverUrl')
    for original, item in zip(block[items], cleaned[items]):
        match = re.search(r'\?v=([a-f0-9]{8})(?:&|$)', original.get(url) or '')
        if match:
            item['mediaVersion'] = match[1]
    return {**payload, 'block': cleaned}


def live_event(payload, run_id):
    block = payload.get('block', {})
    kind = block.get('type')
    if kind not in ('figure_gallery', 'product_cards'):
        return payload
    items = 'figures' if kind == 'figure_gallery' else 'items'
    updated = []
    for original in block[items]:
        item = dict(original)
        digest = item.pop('mediaVersion', None)
        if kind == 'figure_gallery':
            item.update(url=figure_url(item['figureId'], digest, run_id) if digest else None, mediaStatus='ready' if digest else 'fallback')
        else:
            loading = payload.get('version') == 1
            item.update(coverUrl=f"/media/catalog/skus/{item['skuId']}/cover?v={digest}" if digest else None,
                        coverStatus='ready' if digest else 'loading' if loading else 'fallback')
        updated.append(item)
    return {**payload, 'block': {**block, items: updated}}


class MediaResolverService:
    def __init__(self, sessions, settings):
        self.sessions, self.settings = sessions, settings

    async def resolve_batch(self, figure_ids, sku_ids, owner_id):
        figures, covers = {}, {}
        async with self.sessions() as session:
            if owner_id and figure_ids and self.settings.knowledge_governance_read_enabled and self.settings.knowledge_figures_enabled:
                asset = KnowledgeFigureAsset
                rows = await session.scalars(select(asset).join(KnowledgeDocument, KnowledgeDocument.id == asset.document_id)
                    .join(KnowledgeRevision, KnowledgeRevision.id == asset.revision_id).where(asset.id.in_(figure_ids), asset.status == 'active',
                    KnowledgeDocument.id.in_(readable_ids(owner_id)),
                    KnowledgeDocument.published_revision_id == asset.revision_id, KnowledgeRevision.document_id == asset.document_id,
                    KnowledgeRevision.status == 'published', asset.page_number <= KnowledgeRevision.page_count,
                    exists().where(KnowledgeSource.published_sha256 == asset.document_id)))
                figures = {row.id: row for row in rows}
            if sku_ids and self.settings.catalog_media_enabled:
                rows = await session.execute(select(CatalogGallery.sku_id, CatalogImage.sha256).join(CatalogImage,
                    (CatalogImage.id == CatalogGallery.default_image_id) & (CatalogImage.sku_id == CatalogGallery.sku_id)).where(CatalogGallery.sku_id.in_(sku_ids)))
                covers = dict(rows.all())
        return figures, covers

    async def rehydrate(self, messages, owner_id=None):
        figure_ids, skus = set(), set()
        for message in messages:
            for block in message.get('blocks', []):
                if block.get('type') == 'figure_gallery':
                    figure_ids.update(item['figureId'] for item in block.get('figures', []) if item.get('figureId'))
                elif block.get('type') == 'product_cards':
                    skus.update(item['skuId'] for item in block['items'])
        if not figure_ids and not skus:
            return
        figures, covers = await self.resolve_with_timeout(figure_ids, skus, owner_id)
        for message in messages:
            blocks = strip_transient_media(message.get('blocks', []))
            message['blocks'] = blocks
            for block in blocks:
                if block.get('type') == 'product_cards':
                    for item in block['items']:
                        digest = covers.get(item['skuId'])
                        item.update(coverStatus='ready' if digest else 'fallback', coverUrl=(f"/media/catalog/skus/{item['skuId']}/cover?v={digest[:8]}" if digest else None))
                elif block.get('type') == 'figure_gallery' and block.get('figures'):
                    for item in block['figures']:
                        asset = figures.get(item.get('figureId'))
                        matches = asset and (asset.document_id, asset.revision_id, asset.page_number) == (item.get('documentId'), item.get('revisionId'), item.get('page'))
                        url = figure_url(asset.id, asset.sha256, message['run_id']) if matches and message.get('run_id') else None
                        item.update(url=url, mediaStatus='ready' if url else 'fallback')
                    block['status'] = 'ready' if any(item['url'] for item in block['figures']) else 'fallback'

    async def resolve_with_timeout(self, figure_ids, sku_ids, owner_id, timeout_s=1.5):
        try:
            return await asyncio.wait_for(self.resolve_batch(figure_ids, sku_ids, owner_id), timeout_s)
        except Exception:
            logging.getLogger(__name__).warning('media.metadata.unavailable')
            return {}, {}


@asynccontextmanager
async def media_patch(loading, resolve, fallback, guard, *, progressive):
    async def deliver(version, block):
        if progressive:
            await publish('block.upsert', {'block_id': loading['id'], 'order': loading['order'], 'version': version, 'block': block}, guard)

    async def work():
        lookup = asyncio.create_task(asyncio.wait_for(resolve(), 1.5))
        try:
            await deliver(1, loading)
            try:
                result = await lookup
            except Exception:
                logging.getLogger(__name__).warning('media.patch.unavailable')
                result = fallback
        finally:
            lookup.cancel()
            await asyncio.gather(lookup, return_exceptions=True)
        await deliver(2, result)
        return result

    task = asyncio.create_task(work())
    try:
        yield task
    finally:
        task.cancel()
        await asyncio.gather(task, return_exceptions=True)
