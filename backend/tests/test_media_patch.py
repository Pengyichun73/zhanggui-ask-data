import asyncio
from time import monotonic
from types import SimpleNamespace
from unittest.mock import AsyncMock

import pytest

from zhanggui.knowledge.media_resolver import MediaResolverService, media_patch, stored_event, live_event


@pytest.mark.asyncio
@pytest.mark.parametrize(('delay', 'expected'), [(0.8, 'ready'), (3, 'fallback')])
async def test_text_does_not_wait_for_lookup(monkeypatch, delay, expected):
    emitted = []
    skeleton = {'id': 'gallery', 'order': 1, 'status': 'loading'}
    async def publish(kind, payload, guard):
        emitted.append((payload['version'], payload['block']['status'], monotonic()))
    async def lookup():
        await asyncio.sleep(delay)
        return {**skeleton, 'status': 'ready'}
    monkeypatch.setattr('zhanggui.knowledge.media_resolver.publish', publish)
    started = monotonic()
    async with media_patch(skeleton, lookup, {**skeleton, 'status': 'fallback'}, None, progressive=True) as result:
        await asyncio.sleep(0)
        first_text = monotonic()
        assert not result.done() and emitted[0][:2] == (1, 'loading')
        assert (await result)['status'] == expected
    assert emitted[0][2] <= first_text < emitted[1][2]
    assert emitted[1][:2] == (2, expected)
    assert min(delay, 1.5) - .05 <= emitted[1][2] - started < min(delay, 1.5) + .5


@pytest.mark.asyncio
async def test_cancel_releases_lookup_without_second_patch(monkeypatch):
    started, released = asyncio.Event(), asyncio.Event()
    publish = AsyncMock()
    monkeypatch.setattr('zhanggui.knowledge.media_resolver.publish', publish)
    async def lookup():
        started.set()
        try:
            await asyncio.Event().wait()
        finally:
            released.set()
    async def run():
        async with media_patch({'id':'gallery','order':1}, lookup, {}, None, progressive=True):
            await asyncio.Event().wait()
    task = asyncio.create_task(run())
    await asyncio.wait_for(started.wait(), 1)
    task.cancel()
    with pytest.raises(asyncio.CancelledError):
        await task
    assert released.is_set() and publish.await_count == 1


@pytest.mark.asyncio
async def test_history_keeps_facts_and_refreshes_media_in_one_batch():
    resolver = MediaResolverService(None, None)
    figure = SimpleNamespace(id='figure', sha256='c'*64, document_id='doc', revision_id='rev', page_number=2)
    resolver.resolve_batch = AsyncMock(side_effect=[({'figure':figure}, {'sku':'a'*64}), ({}, {'sku':'b'*64})])
    messages = [{'run_id':'owned', 'blocks':[{'type':'product_cards','items':[{'skuId':'sku','name':'旧商品名'}]},
                {'type':'figure_gallery','figures':[{'figureId':'figure','documentId':'doc','revisionId':'rev','page':2}]}]} for _ in range(2)]
    await resolver.rehydrate(messages)
    first = messages[0]['blocks'][0]
    assert first['items'][0]['coverUrl'].endswith('v=aaaaaaaa')
    event = stored_event({'block':first, 'version':2})
    assert 'coverUrl' not in event['block']['items'][0] and live_event(event, 'owned')['block'] == first
    await resolver.rehydrate(messages)
    for message in messages:
        card, gallery = message['blocks']
        assert card['items'][0]['coverUrl'].endswith('v=bbbbbbbb') and card['items'][0]['name'] == '旧商品名'
        assert gallery['figures'][0]['mediaStatus'] == 'fallback' and gallery['figures'][0]['url'] is None
    assert resolver.resolve_batch.await_count == 2
    resolver.resolve_batch.assert_awaited_with({'figure'}, {'sku'})
