from typing import Annotated

from fastapi import APIRouter, Depends, Path, Query, Request
from pydantic import Field, ValidationError
from sqlalchemy.exc import SQLAlchemyError
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from zhanggui.api.dependencies import get_database_session, get_owner_id
from zhanggui.catalog.schemas import CatalogQuery, Identifier
from zhanggui.catalog.service import CatalogService, translate_catalog_error
from zhanggui.catalog.models import Category, SpecAttribute
from zhanggui.catalog.requirements import RequirementRequest, extract_requirements
from zhanggui.core.errors import PlatformError

router = APIRouter(prefix="/catalog", dependencies=[Depends(get_owner_id)])
SkuId = Annotated[str, Path(pattern=r"^[A-Za-z0-9][A-Za-z0-9_-]{0,63}$")]


async def read_catalog(session, method, *args, media_enabled=False):
    try:
        async with session.begin():
            if session.get_bind().dialect.name == "mysql":
                await session.connection(execution_options={"isolation_level": "REPEATABLE READ"})
            return await getattr(CatalogService(session, media_enabled), method)(*args)
    except (SQLAlchemyError, ValueError, ValidationError) as error:
        raise translate_catalog_error(error) from None


@router.get("/categories")
async def categories(session: AsyncSession = Depends(get_database_session), domain: Identifier | None = Query(None)):
    return await read_catalog(session, "categories", domain)


@router.post('/requirements/draft')
async def requirement_draft(payload: RequirementRequest, request: Request, session: AsyncSession = Depends(get_database_session)):
    settings = request.app.state.settings
    if not settings.catalog_copilot_enabled:
        raise PlatformError('CAPABILITY_UNAVAILABLE', '目录 AI 咨询尚未开启。', 503)
    try:
        async with session.begin():
            if await session.get(Category, payload.category_id) is None:
                raise PlatformError('INVALID_CATALOG_FILTER', '当前类目不存在。', 422)
            rows = await session.scalars(select(SpecAttribute).where(SpecAttribute.category_id == payload.category_id,
                SpecAttribute.filterable.is_(True)).order_by(SpecAttribute.display_order, SpecAttribute.id).limit(51))
            attributes = [{key: getattr(row, key) for key in ('id', 'label', 'value_type', 'canonical_unit')} for row in rows]
    except SQLAlchemyError as error:
        raise translate_catalog_error(error) from None
    if not attributes:
        return {'items': [{'quote': payload.description, 'priority': 'review', 'condition': None}]}
    if len(attributes) > 50:
        raise PlatformError('CATALOG_DATA_LIMIT', '此类目的属性过多，请使用手动筛选。', 422)
    return await extract_requirements(settings, payload.description, attributes)


class ShelfQuery(CatalogQuery):
    summary_attributes: list[Identifier] = Field(default_factory=list, max_length=3)


@router.get("/skus")
async def skus(query: Annotated[ShelfQuery, Query()], request: Request, session: AsyncSession = Depends(get_database_session)):
    return await read_catalog(session, "list_skus", query, query.summary_attributes, media_enabled=request.app.state.settings.catalog_media_enabled)


@router.get("/skus/{sku_id}")
async def sku(sku_id: SkuId, request: Request, session: AsyncSession = Depends(get_database_session)):
    settings = request.app.state.settings
    return await read_catalog(session, "get_sku", sku_id, settings.knowledge_governance_read_enabled, media_enabled=settings.catalog_media_enabled)


@router.get("/skus/{sku_id}/documents")
async def documents(sku_id: SkuId, session: AsyncSession = Depends(get_database_session)):
    return await read_catalog(session, "documents", sku_id)
