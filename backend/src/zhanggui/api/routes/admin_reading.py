from fastapi import APIRouter, Depends, Path, Query, Request
from sqlalchemy import bindparam, text
from sqlalchemy.exc import SQLAlchemyError

from zhanggui.admin.authorization import require_transaction_permission
from zhanggui.admin.reading import (
    CustomerRecord, ExpressRecord, OrderLineRecord, ProductRecord, ReadPage,
    customers_page, express_page, personal_orders_page, products_page,
)
from zhanggui.api.dependencies import get_owner_id, require_admin_permission
from zhanggui.core.errors import PlatformError
from zhanggui.unified.repository import ScopeRepository

router = APIRouter(tags=["workbench-reading"])
Exact = Query(None, min_length=1, max_length=64, pattern=r"^[A-Za-z0-9_-]+$")
Cursor = Query(None, max_length=1024)
Limit = Query(50, ge=1, le=100)


async def management_page(request, owner, permission, reader, exact, cursor, limit, *, platform=False):
    factory = request.app.state.session_factory if platform else request.app.state.customer_session_factory
    if factory is None:
        raise PlatformError("ADMIN_READ_UNAVAILABLE", "管理数据连接尚未配置。", 503)
    try:
        async with factory() as session:
            result = await reader(session, owner, exact, cursor, limit)
        async with request.app.state.session_factory() as authorization, authorization.begin():
            await require_transaction_permission(authorization, request.app.state.settings, owner, permission)
        return result
    except SQLAlchemyError:
        raise PlatformError("ADMIN_READ_UNAVAILABLE", "管理数据暂不可读，请检查连接与表结构。", 503) from None


@router.get("/admin/express", response_model=ReadPage[ExpressRecord])
async def express(request: Request, exact: str | None = Exact, cursor: str | None = Cursor, limit: int = Limit,
                  owner: str = Depends(require_admin_permission("express.read"))):
    return await management_page(request, owner, "express.read", express_page, exact, cursor, limit)


@router.get("/admin/users", response_model=ReadPage[CustomerRecord])
async def customers(request: Request, exact: str | None = Exact, cursor: str | None = Cursor, limit: int = Limit,
                    owner: str = Depends(require_admin_permission("customers.read"))):
    return await management_page(request, owner, "customers.read", customers_page, exact, cursor, limit)


@router.get("/admin/products", response_model=ReadPage[ProductRecord])
async def products(request: Request, exact: str | None = Exact, cursor: str | None = Cursor, limit: int = Limit,
                   owner: str = Depends(require_admin_permission("catalog.read"))):
    return await management_page(request, owner, "catalog.read", products_page, exact, cursor, limit, platform=True)


@router.get("/me/order-lines", response_model=ReadPage[OrderLineRecord])
async def personal_orders(request: Request, exact: str | None = Exact, cursor: str | None = Cursor, limit: int = Limit,
                          owner: str = Depends(get_owner_id)):
    platform = request.app.state.session_factory
    customer = request.app.state.customer_session_factory
    if platform is None or customer is None:
        raise PlatformError("PERSONAL_ORDERS_UNAVAILABLE", "本人订单数据连接尚未配置。", 503)
    scope = ScopeRepository(platform)
    try:
        grants = await scope.grants(owner)
        if len(grants) > 100:
            raise PlatformError("CUSTOMER_SCOPE_LIMIT", "客户授权范围过大，请维护者核对。", 503)
        ids = sorted(grant["customer_id"] for grant in grants)
        async with customer() as session:
            result = await personal_orders_page(session, owner, ids, exact, cursor, limit)
        current = sorted(grant["customer_id"] for grant in await scope.grants(owner))
        if ids != current:
            raise PlatformError("CUSTOMER_SCOPE_CHANGED", "客户授权已变化，请重新读取第一页。", 409)
        return result
    except SQLAlchemyError:
        raise PlatformError("PERSONAL_ORDERS_UNAVAILABLE", "本人订单暂不可读，请稍后重试。", 503) from None


@router.get("/me/orders/{order_id}/logistics", response_model=ReadPage[ExpressRecord])
async def personal_logistics(request: Request, order_id: str = Path(min_length=1, max_length=50, pattern=r"^[A-Za-z0-9_-]+$"), cursor: str | None = Cursor, limit: int = Limit,
                             owner: str = Depends(get_owner_id)):
    platform, customer = request.app.state.session_factory, request.app.state.customer_session_factory
    if platform is None or customer is None:
        raise PlatformError("PERSONAL_ORDERS_UNAVAILABLE", "本人订单数据连接尚未配置。", 503)
    scope = ScopeRepository(platform)
    try:
        grants = await scope.grants(owner)
        if len(grants) > 100:
            raise PlatformError("CUSTOMER_SCOPE_LIMIT", "客户授权范围过大，请维护者核对。", 503)
        ids = sorted(grant["customer_id"] for grant in grants)
        async with customer() as session:
            statement = text("SELECT user_id FROM order_info WHERE order_id = :order_id AND user_id IN :customers").bindparams(bindparam("customers", expanding=True))
            customer_id = await session.scalar(statement, {"order_id": order_id, "customers": ids}) if ids else None
            if customer_id is None:
                raise PlatformError("ORDER_NOT_FOUND", "订单不存在或当前身份不可读取。", 404)
            result = await express_page(session, owner, order_id, cursor, limit)
        current = sorted(grant["customer_id"] for grant in await scope.grants(owner))
        if current != ids:
            raise PlatformError("CUSTOMER_SCOPE_CHANGED", "客户授权已变化，请重新读取。", 409)
        return result
    except SQLAlchemyError:
        raise PlatformError("PERSONAL_ORDERS_UNAVAILABLE", "订单物流暂不可读，请稍后重试。", 503) from None
