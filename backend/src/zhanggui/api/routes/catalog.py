from typing import Annotated

from fastapi import APIRouter, Depends, Path, Query, Request
from pydantic import ValidationError
from sqlalchemy.exc import SQLAlchemyError
from sqlalchemy.ext.asyncio import AsyncSession

from zhanggui.api.dependencies import get_database_session, get_owner_id
from zhanggui.catalog.schemas import CatalogQuery, Identifier
from zhanggui.catalog.service import CatalogService, translate_catalog_error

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


@router.get("/skus")
async def skus(query: Annotated[CatalogQuery, Query()], request: Request, session: AsyncSession = Depends(get_database_session)):
    return await read_catalog(session, "list_skus", query, media_enabled=request.app.state.settings.catalog_media_enabled)


@router.get("/skus/{sku_id}")
async def sku(sku_id: SkuId, request: Request, session: AsyncSession = Depends(get_database_session)):
    return await read_catalog(session, "get_sku", sku_id, media_enabled=request.app.state.settings.catalog_media_enabled)


@router.get("/skus/{sku_id}/documents")
async def documents(sku_id: SkuId, session: AsyncSession = Depends(get_database_session)):
    return await read_catalog(session, "documents", sku_id)
