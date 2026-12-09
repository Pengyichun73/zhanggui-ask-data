from fastapi import APIRouter, Depends, Query, Request, Response
from fastapi.responses import StreamingResponse
from sqlalchemy import select

from zhanggui.api.dependencies import get_owner_id
from zhanggui.api.routes.knowledge import allowed_figure
from zhanggui.catalog.media import read_media
from zhanggui.catalog.media_models import CatalogGallery, CatalogImage
from zhanggui.core.async_io import blocking_io
from zhanggui.core.errors import PlatformError
from zhanggui.knowledge.figures import read_asset

router = APIRouter(prefix='/media', tags=['media'])


async def proxy(request, version, lookup, reader, gate, content_type, cache):
    async def current():
        asset = await lookup()
        if asset is None or asset.sha256[:8] != version:
            raise PlatformError('RESOURCE_NOT_FOUND', '图片版本不可用，请刷新会话。', 404)
        return asset

    asset = await current()
    headers = {'ETag': f'"{asset.sha256}"', 'Cache-Control': cache, 'X-Content-Type-Options': 'nosniff'}
    if request.headers.get('if-none-match') == headers['ETag']:
        return Response(status_code=304, headers=headers)
    async with gate:
        data = await blocking_io(reader, request.app.state.settings, asset)
    if (await current()).sha256 != asset.sha256:
        raise PlatformError('RESOURCE_NOT_FOUND', '图片已变化，请刷新会话。', 404)
    async def chunks():
        for offset in range(0, len(data), 65536):
            yield data[offset:offset + 65536]
    return StreamingResponse(chunks(), media_type=content_type or asset.mime_type, headers=headers)


@router.get('/kb/figures/{figure_id}')
async def figure(figure_id: str, request: Request, v: str = Query(pattern=r'^[a-f0-9]{8}$'),
                 run_id: str = Query(pattern=r'^[A-Za-z0-9_-]{1,128}$'), owner: str = Depends(get_owner_id)):
    return await proxy(request, v, lambda: allowed_figure(request, owner, run_id, figure_id, live=True), read_asset,
                       request.app.state.original_gate, None, 'private, no-cache, must-revalidate')


@router.get('/catalog/skus/{sku_id}/cover')
async def cover(sku_id: str, request: Request, v: str = Query(pattern=r'^[a-f0-9]{8}$'), owner: str = Depends(get_owner_id)):
    state = request.app.state
    async def lookup():
        if not state.settings.catalog_media_enabled:
            return None
        async with state.session_factory() as session:
            return await session.scalar(select(CatalogImage).join(CatalogGallery,
                (CatalogGallery.default_image_id == CatalogImage.id) & (CatalogGallery.sku_id == CatalogImage.sku_id))
                .where(CatalogGallery.sku_id == sku_id))
    return await proxy(request, v, lookup, read_media, state.catalog_image_read_gate, 'image/webp', 'private, max-age=300')
