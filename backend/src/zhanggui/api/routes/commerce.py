from fastapi import APIRouter, Depends, Path, Query, Request

from zhanggui.admin.authorization import require_transaction_permission
from zhanggui.api.dependencies import get_owner_id, require_admin_permission
from zhanggui.commerce.schemas import (
    AdvanceLogisticsRequest,
    AnomalyToggleRequest,
    CreatePostsaleRequest,
    CreateSandboxOrderRequest,
    QuoteRequest,
    ReviewPostsaleRequest,
)
from zhanggui.commerce.service import CommerceSandboxService
from zhanggui.core.errors import PlatformError

router = APIRouter(prefix="/commerce", tags=["commerce-sandbox"])
OrderIdPath = Path(min_length=4, max_length=50, pattern=r"^SIM-[A-Za-z0-9-]+$")
PostsaleIdPath = Path(min_length=6, max_length=50, pattern=r"^SIMPS-[A-Za-z0-9-]+$")


def _service(request: Request) -> CommerceSandboxService:
    return CommerceSandboxService(
        request.app.state.session_factory,
        request.app.state.customer_session_factory,
    )


async def _is_express_admin(request: Request, owner: str) -> bool:
    try:
        async with request.app.state.session_factory() as session, session.begin():
            await require_transaction_permission(session, request.app.state.settings, owner, "express.read")
        return True
    except PlatformError:
        return False


@router.get("/regions")
async def regions(request: Request, owner: str = Depends(get_owner_id)):
    return await _service(request).get_regions_and_defaults(owner)


@router.post("/quote")
async def quote(request: Request, payload: QuoteRequest, owner: str = Depends(get_owner_id)):
    _ = owner
    return await _service(request).quote(payload.items)


@router.get("/orders")
async def list_orders(
    request: Request,
    scope: str = Query("mine", pattern=r"^(mine|all)$"),
    status: str | None = Query(None, max_length=32),
    limit: int = Query(30, ge=1, le=100),
    owner: str = Depends(get_owner_id),
):
    is_admin_scope = False
    if scope == "all":
        if not await _is_express_admin(request, owner):
            raise PlatformError("ADMIN_PERMISSION_REQUIRED", "当前账号没有管理员履约控制台权限。", 403)
        is_admin_scope = True
    return await _service(request).list_orders(owner, is_admin_scope, status, limit)


@router.post("/orders")
async def create_order(request: Request, payload: CreateSandboxOrderRequest, owner: str = Depends(get_owner_id)):
    return await _service(request).create_order(owner, payload)


@router.get("/orders/{order_id}")
async def get_order(request: Request, order_id: str = OrderIdPath, owner: str = Depends(get_owner_id)):
    is_admin = await _is_express_admin(request, owner)
    return await _service(request).get_order_detail(order_id, owner, is_admin=is_admin)


@router.post("/orders/{order_id}/pay")
async def pay_order(request: Request, order_id: str = OrderIdPath, owner: str = Depends(get_owner_id)):
    is_admin = await _is_express_admin(request, owner)
    return await _service(request).pay_order(order_id, owner, is_admin=is_admin)


@router.post("/orders/{order_id}/cancel")
async def cancel_order(request: Request, order_id: str = OrderIdPath, owner: str = Depends(get_owner_id)):
    is_admin = await _is_express_admin(request, owner)
    return await _service(request).cancel_order(order_id, owner, is_admin=is_admin)


@router.post("/orders/{order_id}/logistics/advance")
async def advance_logistics(
    request: Request,
    payload: AdvanceLogisticsRequest,
    order_id: str = OrderIdPath,
    owner: str = Depends(get_owner_id),
):
    is_admin = await _is_express_admin(request, owner)
    return await _service(request).advance_logistics(order_id, owner, is_admin=is_admin, carrier_name=payload.carrier_name)


@router.post("/orders/{order_id}/logistics/anomaly")
async def toggle_anomaly(
    request: Request,
    payload: AnomalyToggleRequest,
    order_id: str = OrderIdPath,
    owner: str = Depends(get_owner_id),
):
    is_admin = await _is_express_admin(request, owner)
    return await _service(request).toggle_anomaly(order_id, owner, is_admin=is_admin, enabled=payload.enabled, reason=payload.reason)


@router.post("/orders/{order_id}/confirm-receipt")
async def confirm_receipt(request: Request, order_id: str = OrderIdPath, owner: str = Depends(get_owner_id)):
    is_admin = await _is_express_admin(request, owner)
    return await _service(request).confirm_receipt(order_id, owner, is_admin=is_admin)


@router.post("/orders/{order_id}/postsale")
async def create_postsale(
    request: Request,
    payload: CreatePostsaleRequest,
    order_id: str = OrderIdPath,
    owner: str = Depends(get_owner_id),
):
    is_admin = await _is_express_admin(request, owner)
    return await _service(request).create_postsale(order_id, owner, is_admin=is_admin, payload=payload)


@router.post("/postsales/{postsale_id}/review")
async def review_postsale(
    request: Request,
    payload: ReviewPostsaleRequest,
    postsale_id: str = PostsaleIdPath,
    owner: str = Depends(require_admin_permission("express.read")),
):
    _ = owner
    return await _service(request).review_postsale(postsale_id, payload.action, payload.note)


@router.delete("/sandbox-orders")
async def cleanup_sandbox_orders(
    request: Request,
    owner: str = Depends(require_admin_permission("express.read")),
):
    _ = owner
    return await _service(request).cleanup_sandbox_orders()
