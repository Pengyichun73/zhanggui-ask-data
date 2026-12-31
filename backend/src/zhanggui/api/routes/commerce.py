from fastapi import APIRouter, Depends, Header, Path, Query, Request, Response

from zhanggui.admin.authorization import request_access
from zhanggui.api.dependencies import get_owner_id, require_commerce_scope
from zhanggui.commerce import schemas
from zhanggui.commerce.postsales import execute
from zhanggui.commerce.checkout import cancel_order as cancel_sandbox_order
from zhanggui.commerce.checkout import create_order as create_sandbox_order
from zhanggui.commerce.checkout import pay_order as pay_sandbox_order
from zhanggui.commerce.operations import OperationRef, OperationService
from zhanggui.commerce.schemas import CreateSandboxOrderRequest, OrderCommandRequest, QuoteRequest, QuoteResponse
from zhanggui.commerce.service import CommerceSandboxService

router = APIRouter(prefix="/commerce", tags=["commerce-sandbox"])
OrderIdPath = Path(min_length=1, max_length=50, pattern=r"^[A-Za-z0-9_-]+$")


def _service(request: Request, manager=False) -> CommerceSandboxService:
    return CommerceSandboxService(request.app.state.session_factory, request.app.state.settings, manager)


async def _reader(request, owner, scope):
    if scope != "all":
        return _service(request)
    access = await request_access(request, owner)
    return _service(request, bool({"super_admin", "platform_admin"}.intersection(access["roles"])))


def _operations(request):
    return OperationService(request.app.state.session_factory, request.app.state.settings)


@router.delete("/sandbox-orders")
async def reset_round(request: Request, owner: str = Depends(get_owner_id),
                      previous: str = Header(alias="X-Sandbox-Round", pattern=r"^[A-Za-z0-9_-]{1,36}$"),
                      key: str = Header(alias="Idempotency-Key", pattern=r"^[A-Za-z0-9_-]{8,128}$")):
    return await _operations(request).reset(owner, previous, key)


@router.get("/regions")
async def regions(request: Request, response: Response, owner: str = Depends(get_owner_id)):
    response.headers["Cache-Control"] = "private, no-store"
    return await _service(request).get_regions_and_defaults()


@router.post("/quote", response_model=QuoteResponse)
async def quote(payload: QuoteRequest, request: Request, response: Response, owner: str = Depends(get_owner_id)):
    response.headers["Cache-Control"] = "private, no-store"
    return await _service(request).quote(payload.items)


@router.post("/orders")
async def create_order(payload: CreateSandboxOrderRequest, request: Request, owner: str = Depends(get_owner_id)):
    operations = _operations(request)
    return await create_sandbox_order(operations, owner, payload)


@router.post("/orders/{order_id}/pay")
async def pay_order(request: Request, payload: OrderCommandRequest, order_id: str = OrderIdPath,
                    owner: str = Depends(get_owner_id)):
    operations = _operations(request)
    return await pay_sandbox_order(operations, owner, order_id, payload)


@router.post("/orders/{order_id}/cancel")
async def cancel_order(request: Request, payload: OrderCommandRequest, order_id: str = OrderIdPath,
                       owner: str = Depends(get_owner_id)):
    operations = _operations(request)
    return await cancel_sandbox_order(operations, owner, order_id, payload)


@router.get("/orders")
async def list_orders(
    request: Request,
    scope: str = Query("mine", pattern=r"^(mine|all)$"),
    source: str | None = Query(None, pattern=r"^(sandbox|archive)$"),
    exact: str | None = Query(None, min_length=1, max_length=50, pattern=r"^[A-Za-z0-9_-]+$"),
    cursor: str | None = Query(None),
    status: str | None = Query(None, max_length=32),
    limit: int = Query(30, ge=1, le=100),
    owner: str = Depends(get_owner_id),
):
    service = await _reader(request, owner, scope)
    result = await service.list_orders(
        owner, await require_commerce_scope(request, owner, scope), status, limit, source, exact, cursor)
    await require_commerce_scope(request, owner, scope)
    return result


@router.get("/orders/{order_id}")
async def get_order(
    request: Request,
    order_id: str = OrderIdPath,
    source: str | None = Query(None, pattern=r"^(sandbox|archive)$"),
    round_id: str | None = Query(None, min_length=1, max_length=36),
    scope: str = Query("mine", pattern=r"^(mine|all)$"),
    owner: str = Depends(get_owner_id),
):
    service = await _reader(request, owner, scope)
    result = await service.get_order_detail(
        order_id, owner, await require_commerce_scope(request, owner, scope), source, round_id)
    await require_commerce_scope(request, owner, scope)
    return result

OperationKey = Path(min_length=8, max_length=128)


@router.get("/operations/{idempotency_key}")
async def read_operation(request: Request, idempotency_key: str = OperationKey,
                         round_id: str = Query(min_length=1, max_length=36), owner: str = Depends(get_owner_id)):
    service = _operations(request)
    return await service.read(owner, round_id, idempotency_key)


@router.post("/operations/{idempotency_key}/close-if-unprocessed")
async def close_operation(request: Request, payload: OperationRef, idempotency_key: str = OperationKey,
                          owner: str = Depends(get_owner_id)):
    service = _operations(request)
    return await service.close(owner, idempotency_key, payload)


@router.post("/orders/{order_id}/logistics/advance")
async def advance_command(
    request: Request, payload: schemas.AdvanceLogisticsRequest, order_id: str = OrderIdPath,
    scope: str = Query("mine", pattern=r"^(mine|all)$"),
    owner: str = Depends(get_owner_id),
):
    action = "admin_advance" if scope == "all" else "advance"
    return await execute(_operations(request), owner, action, payload, order_id=order_id)


@router.post("/orders/{order_id}/logistics/anomaly")
async def toggle_anomaly_command(
    request: Request, payload: schemas.AnomalyToggleRequest, order_id: str = OrderIdPath,
    scope: str = Query("mine", pattern=r"^(mine|all)$"),
    owner: str = Depends(get_owner_id),
):
    action = "admin_toggle_anomaly" if scope == "all" else "toggle_anomaly"
    return await execute(_operations(request), owner, action, payload, order_id=order_id)


@router.post("/orders/{order_id}/confirm-receipt")
async def confirm_receipt_command(
    request: Request, payload: schemas.OrderCommandRequest, order_id: str = OrderIdPath,
    owner: str = Depends(get_owner_id),
):
    return await execute(_operations(request), owner, "confirm_receipt", payload, order_id=order_id)


@router.post("/orders/{order_id}/complete")
async def complete_command(
    request: Request, payload: schemas.OrderCommandRequest, order_id: str = OrderIdPath,
    owner: str = Depends(get_owner_id),
):
    return await execute(_operations(request), owner, "complete", payload, order_id=order_id)


@router.post("/orders/{order_id}/postsale")
async def apply_postsale_command(
    request: Request, payload: schemas.CreatePostsaleRequest, order_id: str = OrderIdPath,
    owner: str = Depends(get_owner_id),
):
    return await execute(_operations(request), owner, "apply_postsale", payload, order_id=order_id)


@router.post("/postsales/{postsale_id}/review")
async def review_command(
    request: Request, payload: schemas.ReviewPostsaleRequest, postsale_id: str = OrderIdPath,
    owner: str = Depends(get_owner_id),
):
    return await execute(_operations(request), owner, "review", payload, postsale_id=postsale_id)


@router.post("/postsales/{postsale_id}/return")
async def return_command(
    request: Request, payload: schemas.ShipPostsaleRequest, postsale_id: str = OrderIdPath,
    owner: str = Depends(get_owner_id),
):
    return await execute(_operations(request), owner, "return", payload, postsale_id=postsale_id)


@router.post("/postsales/{postsale_id}/inspect")
async def inspect_command(
    request: Request, payload: schemas.InspectPostsaleRequest, postsale_id: str = OrderIdPath,
    owner: str = Depends(get_owner_id),
):
    return await execute(_operations(request), owner, "inspect", payload, postsale_id=postsale_id)


@router.post("/postsales/{postsale_id}/refund")
async def refund_command(
    request: Request, payload: schemas.OrderCommandRequest, postsale_id: str = OrderIdPath,
    owner: str = Depends(get_owner_id),
):
    return await execute(_operations(request), owner, "refund", payload, postsale_id=postsale_id)


@router.post("/postsales/{postsale_id}/reship")
async def reship_command(
    request: Request, payload: schemas.ShipPostsaleRequest, postsale_id: str = OrderIdPath,
    owner: str = Depends(get_owner_id),
):
    return await execute(_operations(request), owner, "reship", payload, postsale_id=postsale_id)


@router.post("/postsales/{postsale_id}/logistics/advance")
async def postsale_advance_command(
    request: Request, payload: schemas.AdvanceParcelRequest, postsale_id: str = OrderIdPath,
    scope: str = Query("mine", pattern=r"^(mine|all)$"),
    owner: str = Depends(get_owner_id),
):
    action = "admin_postsale_advance" if scope == "all" else "postsale_advance"
    return await execute(_operations(request), owner, action, payload, postsale_id=postsale_id)


@router.post("/postsales/{postsale_id}/logistics/anomaly")
async def postsale_anomaly_command(
    request: Request, payload: schemas.ParcelAnomalyRequest, postsale_id: str = OrderIdPath,
    scope: str = Query("mine", pattern=r"^(mine|all)$"),
    owner: str = Depends(get_owner_id),
):
    action = "admin_postsale_anomaly" if scope == "all" else "postsale_anomaly"
    return await execute(_operations(request), owner, action, payload, postsale_id=postsale_id)


@router.post("/postsales/{postsale_id}/confirm-receipt")
async def replacement_receipt_command(
    request: Request, payload: schemas.OrderCommandRequest, postsale_id: str = OrderIdPath,
    owner: str = Depends(get_owner_id),
):
    return await execute(_operations(request), owner, "replacement_receipt", payload, postsale_id=postsale_id)
