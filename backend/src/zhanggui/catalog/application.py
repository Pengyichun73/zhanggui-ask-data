from pydantic import ValidationError
from sqlalchemy.exc import SQLAlchemyError

from zhanggui.catalog.service import CatalogService, translate_catalog_error


async def read_catalog(session, method, *args, media_enabled=False, owner_id=""):
    try:
        async with session.begin():
            if session.get_bind().dialect.name == "mysql":
                await session.connection(execution_options={"isolation_level": "REPEATABLE READ"})
            return await getattr(CatalogService(session, media_enabled, owner_id=owner_id), method)(*args)
    except (SQLAlchemyError, ValueError, ValidationError) as error:
        raise translate_catalog_error(error) from None
