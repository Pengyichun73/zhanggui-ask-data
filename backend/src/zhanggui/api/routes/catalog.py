from typing import Annotated

from fastapi import APIRouter, Depends, Path, Query
from pydantic import ValidationError
from sqlalchemy.exc import SQLAlchemyError
from sqlalchemy.ext.asyncio import AsyncSession

from zhanggui.api.dependencies import get_database_session, get_owner_id
from zhanggui.catalog.schemas import CatalogQuery
from zhanggui.catalog.service import CatalogService, translate_catalog_error

router = APIRouter(prefix="/catalog", dependencies=[Depends(get_owner_id)])
SkuId = Annotated[str, Path(pattern=r"^[A-Za-z0-9][A-Za-z0-9_-]{0,63}$")]


async def read_catalog(session, method, *args):
    try:
        async with session.begin():
            if session.get_bind().dialect.name == "mysql":
                await session.connection(execution_options={"isolation_level": "REPEATABLE READ"})
            return await getattr(CatalogService(session), method)(*args)
    except (SQLAlchemyError, ValueError, ValidationError) as error:
        raise translate_catalog_error(error) from None


@router.get("/categories")
async def categories(session: AsyncSession = Depends(get_database_session)):
    return await read_catalog(session, "categories")


@router.get("/skus")
async def skus(query: Annotated[CatalogQuery, Query()], session: AsyncSession = Depends(get_database_session)):
    return await read_catalog(session, "list_skus", query)


@router.get("/skus/{sku_id}")
async def sku(sku_id: SkuId, session: AsyncSession = Depends(get_database_session)):
    return await read_catalog(session, "get_sku", sku_id)


@router.get("/skus/{sku_id}/documents")
async def documents(sku_id: SkuId, session: AsyncSession = Depends(get_database_session)):
    return await read_catalog(session, "documents", sku_id)
