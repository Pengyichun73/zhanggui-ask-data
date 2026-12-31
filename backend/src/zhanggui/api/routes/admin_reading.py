from fastapi import APIRouter, Depends, Path, Query, Request
from sqlalchemy.exc import SQLAlchemyError

from zhanggui.admin.authorization import require_transaction_permission
from zhanggui.admin.reading import (
    CustomerRecord, ExpressRecord, OrderLineRecord, ProductRecord, ReadPage,
    customers_page, express_page, personal_orders_page, products_page, real_orders_page,
)
from zhanggui.api.dependencies import get_owner_id, require_admin_permission
from zhanggui.commerce.provenance import real_order_pairs
from zhanggui.core.errors import PlatformError
from zhanggui.unified.repository import ScopeRepository

router = APIRouter(tags=["workbench-reading"])
Exact = Query(None, min_length=1, max_length=64, pattern=r"^[A-Za-z0-9_-]+$")
Cursor = Query(None)
Limit = Query(15, ge=1, le=100)


async def management_page(request, owner, permission, reader, exact, cursor, limit, *, platform=False):
    factory = request.app.state.session_factory if platform else request.app.state.customer_session_factory
    if factory is None:
        raise PlatformError("ADMIN_READ_UNAVAILABLE", "管理数据连接尚未配置。", 503)
    try:
        sessions = request.app.state.session_factory
        extra = (await real_order_pairs(sessions, None, exact),) if reader is express_page else ()
        async with factory() as session:
            result = await reader(session, owner, exact, cursor, limit, *extra)
        if extra and extra[0] != await real_order_pairs(sessions, None, exact):
            raise PlatformError("CUSTOMER_SCOPE_CHANGED", "台账来源已变化，请重新读取。", 409)
        async with request.app.state.session_factory() as authorization, authorization.begin():
            await require_transaction_permission(authorization, request.app.state.settings, owner, permission)
        return result
    except (SQLAlchemyError, TimeoutError, OSError):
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


OrderId = Path(min_length=1, max_length=50, pattern=r"^[A-Za-z0-9_-]+$")


async def _personal_read(request, owner, exact, cursor, limit, *, kind="orders", keyword=None):
    platform, customer = request.app.state.session_factory, request.app.state.customer_session_factory
    if platform is None or customer is None:
        raise PlatformError("PERSONAL_ORDERS_UNAVAILABLE", "真实订单暂不可用。", 503)
    scope = ScopeRepository(platform)
    try:
        grants = await scope.grants(owner)
        if len(grants) > 100:
            raise PlatformError("CUSTOMER_SCOPE_LIMIT", "客户授权范围过大，请维护者核对。", 503)
        ids = [grant["customer_id"] for grant in grants]
        pairs = await real_order_pairs(platform, ids, exact, keyword=keyword)
        async with customer() as session, session.begin():
            if kind == "lines":
                result = await personal_orders_page(session, owner, ids, exact, cursor, limit, pairs)
            elif kind == "logistics":
                orders = await real_orders_page(session, owner, ids, exact, None, 1, pairs)
                result = await express_page(session, owner, exact, cursor, limit, pairs, ids) if orders["items"] else None
            else:
                result = await real_orders_page(session, owner, ids, exact, cursor, limit, pairs, keyword=keyword)
        if pairs != await real_order_pairs(platform, ids, exact, keyword=keyword) or grants != await scope.grants(owner):
            raise PlatformError("CUSTOMER_SCOPE_CHANGED", "客户授权或订单来源已变化，请重新读取首页。", 409)
        if result is None or (kind == "detail" and not result["items"]):
            raise PlatformError("ORDER_NOT_FOUND", "记录不存在或当前账号不可访问。", 404)
        if kind == "detail":
            return {**result["items"][0], "server_time": result["server_time"]}
        return result
    except (SQLAlchemyError, TimeoutError, OSError):
        raise PlatformError("PERSONAL_ORDERS_UNAVAILABLE", "真实订单暂不可用，请稍后重试。", 503) from None


@router.get("/me/order-lines", response_model=ReadPage[OrderLineRecord])
async def personal_orders(request: Request, exact: str | None = Exact, cursor: str | None = Cursor, limit: int = Limit,
                          owner: str = Depends(get_owner_id)):
    return await _personal_read(request, owner, exact, cursor, limit, kind="lines")


@router.get("/me/orders")
async def list_personal_orders(request: Request, exact: str | None = Query(None, min_length=1, max_length=50, pattern=r"^[A-Za-z0-9_-]+$"),
                               cursor: str | None = Cursor, limit: int = Query(30, ge=1, le=100),
                               owner: str = Depends(get_owner_id)):
    return await _personal_read(request, owner, exact, cursor, limit)


@router.get("/me/orders/{order_id}")
async def personal_order_detail(request: Request, order_id: str = OrderId, owner: str = Depends(get_owner_id)):
    return await _personal_read(request, owner, order_id, None, 1, kind="detail")


@router.get("/me/orders/{order_id}/logistics", response_model=ReadPage[ExpressRecord])
async def personal_logistics(request: Request, order_id: str = OrderId, cursor: str | None = Cursor, limit: int = Limit,
                             owner: str = Depends(get_owner_id)):
    return await _personal_read(request, owner, order_id, cursor, limit, kind="logistics")
