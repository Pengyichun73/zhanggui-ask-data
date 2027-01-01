import asyncio
import json
import time
import logging
from collections.abc import AsyncIterator
from typing import Literal

from fastapi import APIRouter, Depends, Header, Query, Request, Response
from fastapi.responses import StreamingResponse
from pydantic import BaseModel, ConfigDict, Field

from zhanggui.api.dependencies import get_owner_id
from zhanggui.api.schemas import (
    CreateRunRequest,
    CreateSessionRequest,
    CreateSessionResponse,
    AbandonInputRequest,
    SubmitActionRequest,
    SubmitInputRequest,
    encode_run,
    CreateCaseRequest,
    ConfirmCaseRequest,
    CloseCaseRequest,
)
from zhanggui.capabilities.registry import RunMode
from zhanggui.core.errors import PlatformError
from zhanggui.storage.repository import PlatformRepository
from zhanggui.unified.repository import CaseRepository
from zhanggui.unified.contracts import check_idempotency, request_hash


router = APIRouter()


def _cases(request: Request) -> CaseRepository:
    _repository(request)
    return CaseRepository(request.app.state.session_factory)


@router.post("/service-cases")
async def create_case(payload: CreateCaseRequest, request: Request, owner_id: str = Depends(get_owner_id)) -> dict:
    return await _cases(request).create(owner_id, payload.session_id, payload.idempotency_key, payload.catalog_sku_hint)


@router.get("/service-cases/{case_id}")
async def get_case(case_id: str, request: Request, owner_id: str = Depends(get_owner_id)) -> dict:
    return await _cases(request).get(owner_id, case_id)


@router.post("/service-cases/{case_id}/confirm-resolution")
async def confirm_case(case_id: str, payload: ConfirmCaseRequest, request: Request, owner_id: str = Depends(get_owner_id)) -> dict:
    return await _cases(request).command(owner_id, case_id, "confirm", payload.model_dump())


@router.post("/service-cases/{case_id}/close")
async def close_case(case_id: str, payload: CloseCaseRequest, request: Request, owner_id: str = Depends(get_owner_id)) -> dict:
    return await _cases(request).command(owner_id, case_id, "close", payload.model_dump())


def _repository(request: Request) -> PlatformRepository:
    repository = request.app.state.repository
    if repository is None:
        raise PlatformError("DEPENDENCY_UNAVAILABLE", "请配置 PLATFORM_DATABASE_URL 并准备平台数据库。", 503)
    return repository


@router.get("/capabilities")
async def list_capabilities(request: Request) -> dict[str, list[dict[str, str | bool]]]:
    return {"items": request.app.state.capabilities.public_status()}


class UpdateSessionRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")
    title: str | None = Field(default=None, min_length=1, max_length=120)
    is_pinned: bool | None = None
    expected_version: int = Field(ge=1)


@router.get("/sessions")
async def list_sessions(
    request: Request,
    limit: int = Query(30, ge=1, le=100),
    offset: int = Query(0, ge=0),
    cursor: str | None = None,
    q: str | None = Query(None, max_length=120),
    pinned: bool | None = None,
    owner_id: str = Depends(get_owner_id),
) -> dict[str, object]:
    return await _repository(request).list_sessions(
        owner_id,
        limit,
        cursor,
        q=q,
        pinned=pinned,
        offset=offset,
    )


@router.patch("/sessions/{session_id}")
async def update_session(
    session_id: str,
    payload: UpdateSessionRequest,
    request: Request,
    owner_id: str = Depends(get_owner_id),
) -> dict[str, object]:
    return await _repository(request).update_session(
        owner_id,
        session_id,
        title=payload.title,
        is_pinned=payload.is_pinned,
        expected_version=payload.expected_version,
    )


@router.delete("/sessions/{session_id}", status_code=204)
async def delete_session(
    session_id: str,
    request: Request,
    expected_version: int = Query(..., ge=1),
    owner_id: str = Depends(get_owner_id),
) -> Response:
    await _repository(request).soft_delete_session(owner_id, session_id, expected_version)
    return Response(status_code=204)


@router.post("/sessions", response_model=CreateSessionResponse)
async def create_session(
    payload: CreateSessionRequest,
    request: Request,
    owner_id: str = Depends(get_owner_id),
) -> dict[str, str | int]:
    record = await _repository(request).create_session(owner_id, payload.mode)
    return {"session_id": record.id, "version": record.version}


@router.get("/sessions/{session_id}")
async def get_session(
    session_id: str,
    request: Request,
    owner_id: str = Depends(get_owner_id),
) -> dict[str, object]:
    value = await _repository(request).get_session_detail(owner_id, session_id)
    await _hydrate(request, value['messages'], owner_id)
    return value


@router.get("/sessions/{session_id}/messages")
async def list_session_messages(
    session_id: str,
    request: Request,
    limit: int = Query(50, ge=1, le=200),
    cursor: str | None = None,
    owner_id: str = Depends(get_owner_id),
) -> dict[str, object]:
    value = await _repository(request).list_messages(owner_id, session_id, limit, cursor)
    await _hydrate(request, value['items'], owner_id)
    return value


async def _hydrate(request, messages, owner_id):
    from zhanggui.knowledge.media_resolver import MediaResolverService
    await MediaResolverService(request.app.state.session_factory, request.app.state.settings).rehydrate(messages, owner_id)


async def _hydrate_runs(request, runs, owner_id: str):
    from zhanggui.knowledge.media_resolver import live_event
    scheduling = await _repository(request).get_run_scheduling(owner_id, [run['run_id'] for run in runs])
    pairs = []
    for run in runs:
        if run['run_id'] in scheduling:
            run['scheduling'] = scheduling[run['run_id']]
        result = run.get('result')
        if not isinstance(result, dict) or not isinstance(result.get('blocks'), list):
            continue
        run['result'] = result = dict(result)
        if run.get('status') == 'running':
            result['blocks'] = [live_event({'block': block, 'version': block.get('deliveryVersion')}, run['run_id'])['block'] for block in result['blocks']]
        else:
            pairs.append((result, {'blocks': result['blocks'], 'run_id': run['run_id']}))
    await _hydrate(request, [message for _, message in pairs], owner_id)
    for result, message in pairs:
        result['blocks'] = message['blocks']


@router.post("/sessions/{session_id}/runs")
async def create_session_run(
    session_id: str,
    payload: CreateRunRequest,
    request: Request,
    owner_id: str = Depends(get_owner_id),
) -> dict[str, str]:
    input_value = {"query": payload.query, "artifact_ids": payload.artifact_ids,
                   **({"external_mcp": payload.external_mcp.model_dump()} if payload.external_mcp else {}),
                   **({"catalog_context": payload.catalog_context.request_value()} if payload.catalog_context else {}),
                   **({"case_id": payload.case_id, "expected_case_version": payload.expected_case_version} if payload.case_id else {})}
    if payload.catalog_context is not None and not request.app.state.settings.catalog_copilot_enabled:
        try:
            prior = await _repository(request).get_run_by_idempotency(owner_id, payload.idempotency_key)
        except PlatformError as error:
            if error.code != "REQUEST_CONFLICT":
                raise
            raise PlatformError("CATALOG_COPILOT_DISABLED", "商品伴随咨询暂不接收新任务，已有任务仍可读取。", 503) from None
        check_idempotency(prior.input_json.get("request_hash", ""), request_hash("run.create", {
            "session_id": session_id, "mode": payload.mode.value, **input_value}))
        request.state.run_id = prior.id
        return {"run_id": prior.id, "status": prior.status}
    capability = request.app.state.capabilities.capability_for_mode(payload.mode)
    if request.app.state.capabilities.executor_for(capability.id) is None:
        raise PlatformError("CAPABILITY_UNAVAILABLE", f"{capability.label}能力尚未接入统一后端。", 503)
    record, _ = await _repository(request).create_run(
        owner_id=owner_id,
        session_id=session_id,
        mode=payload.mode,
        capability_id=capability.id,
        input_value=input_value,
        idempotency_key=payload.idempotency_key,
    )
    request.state.run_id = record.id
    return {"run_id": record.id, "status": record.status}


@router.get("/runs")
async def list_runs(
    request: Request,
    limit: int = Query(20, ge=1, le=100),
    cursor: str | None = None,
    session_id: str | None = None,
    q: str | None = None,
    mode: Literal["auto", "analytics", "service", "knowledge"] | None = None,
    status: Literal["queued", "running", "cancelling", "completed", "waiting_input", "cancelled", "failed", "interrupted"] | None = None,
    origin: Literal["workspace", "catalog"] | None = None,
    owner_id: str = Depends(get_owner_id),
) -> dict[str, object]:
    return await _repository(request).list_runs(owner_id, limit, cursor, session_id,
                                                q=q, mode=mode, status=status, origin=origin)


@router.get("/runs/{run_id}")
async def get_run(
    run_id: str,
    request: Request,
    owner_id: str = Depends(get_owner_id),
) -> dict[str, object]:
    run, title, origin = await _repository(request).get_run_detail(owner_id, run_id)
    value = dict(encode_run(run), title=title, origin=origin)
    await _hydrate_runs(request, [value], owner_id)
    return value


@router.post("/runs/{run_id}/cancel")
async def cancel_run(
    run_id: str,
    request: Request,
    owner_id: str = Depends(get_owner_id),
) -> dict[str, str]:
    record = await _repository(request).cancel_run(owner_id, run_id)
    return {"run_id": record.id, "status": record.status}


@router.get("/runs/{run_id}/events")
async def stream_run_events(
    run_id: str,
    request: Request,
    last_event_id: str | None = Header(None, alias="Last-Event-ID"),
    owner_id: str = Depends(get_owner_id),
) -> StreamingResponse:
    repository = _repository(request)
    after_sequence = 0
    if last_event_id is not None:
        if not last_event_id.isascii() or not last_event_id.isdecimal() or len(last_event_id) > 19:
            raise PlatformError("INVALID_CURSOR", "事件游标格式无效。", 400)
        after_sequence = int(last_event_id)
    await repository.get_run_and_events(owner_id, run_id, after_sequence)

    async def events() -> AsyncIterator[str]:
        nonlocal after_sequence
        while not await request.is_disconnected():
            if request.app.state.settings.app_auth_enabled:
                from zhanggui.auth.middleware import COOKIE
                from zhanggui.auth.service import AuthService
                try:
                    account = await AuthService(request.app.state.session_factory).authenticate(request.cookies.get(COOKIE))
                    if account["must_change_password"] or account["owner_id"] != owner_id:
                        break
                except PlatformError:
                    break
            try:
                record, rows = await repository.get_run_and_events(owner_id, run_id, after_sequence)
            except PlatformError as error:
                if error.status_code not in (401, 403, 404, 409, 400):
                    raise
                return
            if rows:
                for event in rows:
                    after_sequence = event.sequence
                    packet = {
                        "run_id": run_id,
                        "sequence": event.sequence,
                        "type": event.event_type,
                        "step_id": event.step_id,
                        "payload": {k: v for k, v in event.payload_json.items() if k != "_evidence"},
                    }
                    if event.event_type == 'block.upsert':
                        from zhanggui.knowledge.media_resolver import live_event
                        packet['payload'] = live_event(packet['payload'], run_id)
                    elif event.event_type == 'run.completed':
                        terminal = {'run_id': run_id, 'result': packet['payload'].get('result')}
                        await _hydrate_runs(request, [terminal], owner_id)
                        packet['payload'] = {**packet['payload'], 'result': terminal['result']}
                    published = event.payload_json.get("published_at_ms")
                    if isinstance(published, int):
                        delivery_ms = int(time.time() * 1000) - published
                        logging.getLogger(__name__).info("run.sse.delivered", extra={"run_id": run_id,
                            "sse_delivery_ms": delivery_ms if delivery_ms >= 0 else None,
                            "reason": "utc_wall_clock_estimate" if delivery_ms >= 0 else "clock_skew"})
                    yield f"id: {event.sequence}\nevent: {event.event_type}\ndata: {json.dumps(packet, ensure_ascii=False, separators=(',', ':'))}\n\n"
            else:
                if record.status in {"completed", "failed", "cancelled", "interrupted", "waiting_input"}:
                    break
                yield ": keep-alive\n\n"
            if record.status in {"completed", "failed", "cancelled", "interrupted", "waiting_input"} and len(rows) < 200:
                break
            await asyncio.sleep(0.1 if rows else 0.25)

    return StreamingResponse(
        events(),
        media_type="text/event-stream",
        headers={"Cache-Control": "private, no-store", "X-Accel-Buffering": "no"},
    )


@router.post("/sessions/{session_id}/actions")
async def submit_service_action(
    session_id: str,
    payload: SubmitActionRequest,
    request: Request,
    owner_id: str = Depends(get_owner_id),
) -> dict[str, str]:
    capability = "customer_service.turn"
    if request.app.state.capabilities.executor_for(capability) is None:
        raise PlatformError("CAPABILITY_UNAVAILABLE", "客服办理状态机尚未迁入统一后端。", 503)
    run, _ = await _repository(request).create_action_run(
        owner_id=owner_id,
        session_id=session_id,
        action_id=payload.action_id,
        service_version=payload.service_version,
        idempotency_key=payload.idempotency_key,
    )
    request.state.run_id = run.id
    return {"run_id": run.id, "status": run.status}


@router.post("/sessions/{session_id}/inputs")
async def submit_interaction_input(
    session_id: str,
    payload: SubmitInputRequest,
    request: Request,
    owner_id: str = Depends(get_owner_id),
) -> dict[str, str]:
    run, _ = await _repository(request).create_input_run(
        owner_id=owner_id,
        session_id=session_id,
        interaction_id=payload.interaction_id,
        interaction_version=payload.interaction_version,
        text=payload.text,
        idempotency_key=payload.idempotency_key,
        case_id=payload.case_id,
        expected_case_version=payload.expected_case_version,
    )
    if request.app.state.capabilities.executor_for(run.capability_id) is None:
        raise PlatformError("CAPABILITY_UNAVAILABLE", "该澄清流程尚未接入统一后端。", 503)
    request.state.run_id = run.id
    return {"run_id": run.id, "status": run.status}


@router.post("/sessions/{session_id}/inputs/{interaction_id}/abandon")
async def abandon_interaction_input(
    session_id: str,
    interaction_id: str,
    payload: AbandonInputRequest,
    request: Request,
    owner_id: str = Depends(get_owner_id),
) -> dict[str, object]:
    if payload.interaction_id != interaction_id:
        raise PlatformError("STALE_INPUT", "该澄清问题标识已变化。", 409)
    await _repository(request).mark_input_abandoned(
        owner_id,
        session_id,
        interaction_id,
        payload.interaction_version,
    )
    session = await _repository(request).get_session(owner_id, session_id)
    return {"session_id": session.id, "version": session.version, "pending_input": None}
