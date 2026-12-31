import base64
import json
import uuid
import time
import logging
from datetime import datetime, timedelta
from typing import Any

from sqlalchemy import and_, func, or_, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import async_sessionmaker

from zhanggui.capabilities.registry import RunMode
from zhanggui.core.errors import PlatformError
from zhanggui.storage.models import PlatformMessage, PlatformRun, PlatformRunEvent, PlatformSession, utc_now_naive, visible_run
from zhanggui.unified.contracts import check_idempotency, request_hash
from zhanggui.unified.repository import case_for_session, finish_case, prepare_case_run, transition
from zhanggui.orchestration.delivery import apply_delivery, stable_blocks


ACTIVE_RUN_STATUSES = ("queued", "running", "cancelling")
TERMINAL_RUN_STATUSES = frozenset({"completed", "failed", "cancelled", "interrupted", "waiting_input"})
logger = logging.getLogger(__name__)


class PlatformRepository:
    def __init__(self, sessions: async_sessionmaker, worker_lease_seconds: int, worker_concurrency: int = 1) -> None:
        self._sessions = sessions
        self._worker_lease_seconds = worker_lease_seconds
        self._worker_concurrency = max(1, worker_concurrency)

    async def create_session(self, owner_id: str, mode: RunMode) -> PlatformSession:
        session_record = PlatformSession(
            id=str(uuid.uuid4()),
            owner_id=owner_id,
            title="新会话",
            mode=mode.value,
            version=1,
            state_json={},
        )
        async with self._sessions() as session, session.begin():
            session.add(session_record)
        return session_record

    async def get_session(self, owner_id: str, session_id: str) -> PlatformSession:
        async with self._sessions() as session:
            record = await session.scalar(
                select(PlatformSession).where(
                    PlatformSession.id == session_id,
                    PlatformSession.owner_id == owner_id,
                    PlatformSession.deleted_at.is_(None),
                )
            )
        if record is None:
            raise PlatformError("RESOURCE_NOT_FOUND", "未找到该会话。", 404)
        return record

    async def get_session_detail(self, owner_id: str, session_id: str) -> dict[str, Any]:
        record = await self.get_session(owner_id, session_id)
        async with self._sessions() as session:
            latest = await session.scalar(
                select(PlatformRun).where(PlatformRun.session_id == session_id, PlatformRun.owner_id == owner_id)
                .order_by(PlatformRun.created_at.desc(), PlatformRun.id.desc()).limit(1)
            )
            messages = list(
                (
                    await session.scalars(
                        select(PlatformMessage)
                        .where(PlatformMessage.session_id == session_id)
                        .where(or_(PlatformMessage.role == "user", PlatformMessage.run_id.is_(None),
                            PlatformMessage.run_id.not_in(select(PlatformRun.id).where(
                                PlatformRun.owner_id == owner_id, PlatformRun.status == "cancelled"))))
                        .order_by(PlatformMessage.created_at.desc(), PlatformMessage.id.desc())
                        .limit(51)
                    )
                ).all()
            )
        return {
            **_encode_session(record),
            **record.state_json,
            "latest_run": {"run_id": latest.id, "status": latest.status} if latest is not None else None,
            "messages": [
                {
                    "id": message.id,
                    "role": message.role,
                    "blocks": message.blocks_json,
                    "run_id": message.run_id,
                    "created_at": message.created_at.isoformat(),
                }
                for message in reversed(messages[:50])
            ],
            "next_cursor": _encode_message_cursor(messages[49]) if len(messages) > 50 else None,
        }

    async def list_sessions(
        self,
        owner_id: str,
        limit: int = 30,
        cursor: str | None = None,
        *,
        q: str | None = None,
        pinned: bool | None = None,
        offset: int = 0,
    ) -> dict[str, Any]:
        if cursor and offset:
            raise PlatformError("INVALID_CURSOR", "游标与偏移量不能同时使用。", 400)
        cursor_values = _decode_session_cursor(cursor)
        base_stmt = select(PlatformSession).where(
            PlatformSession.owner_id == owner_id,
            PlatformSession.deleted_at.is_(None),
        )
        if pinned is not None:
            base_stmt = base_stmt.where(PlatformSession.is_pinned.is_(pinned))
        keyword = q.strip().lower() if isinstance(q, str) and q.strip() else None
        if keyword:
            base_stmt = base_stmt.where(func.lower(PlatformSession.title).contains(keyword, autoescape=True))

        async with self._sessions() as session:
            total = int(await session.scalar(select(func.count()).select_from(base_stmt.subquery())) or 0)
            statement = base_stmt
            if cursor_values is not None:
                pinned_value, updated_at, record_id = cursor_values
                older = or_(
                    PlatformSession.updated_at < updated_at,
                    and_(PlatformSession.updated_at == updated_at, PlatformSession.id < record_id),
                )
                same_group = and_(PlatformSession.is_pinned.is_(pinned_value), older)
                statement = statement.where(
                    or_(PlatformSession.is_pinned.is_(False), same_group) if pinned_value else same_group
                )
            statement = (
                statement.order_by(
                    PlatformSession.is_pinned.desc(),
                    PlatformSession.updated_at.desc(),
                    PlatformSession.id.desc(),
                )
                .offset(offset)
                .limit(limit + 1)
            )
            rows = list((await session.scalars(statement)).all())
        next_cursor = _encode_session_cursor(rows[limit - 1]) if len(rows) > limit else None
        return {"items": [_encode_session(record) for record in rows[:limit]], "next_cursor": next_cursor, "total": total}

    async def update_session(
        self,
        owner_id: str,
        session_id: str,
        *,
        title: str | None = None,
        is_pinned: bool | None = None,
        expected_version: int | None = None,
    ) -> dict[str, Any]:
        now = utc_now_naive()
        async with self._sessions() as session, session.begin():
            record = await session.scalar(
                select(PlatformSession)
                .where(
                    PlatformSession.id == session_id,
                    PlatformSession.owner_id == owner_id,
                    PlatformSession.deleted_at.is_(None),
                )
                .with_for_update()
            )
            if record is None:
                raise PlatformError("RESOURCE_NOT_FOUND", "未找到该会话。", 404)
            if expected_version is not None and record.version != expected_version:
                raise PlatformError("VERSION_CONFLICT", "会话已被其他操作更新，请刷新后重试。", 409)
            if title is not None:
                cleaned = title.strip()
                if not cleaned or len(cleaned) > 120:
                    raise PlatformError("INVALID_ARGUMENT", "会话标题长度必须为1至120字。", 422)
                record.title = cleaned
            if is_pinned is not None:
                record.is_pinned = bool(is_pinned)
                record.pinned_at = now if is_pinned else None
            record.version += 1
            record.updated_at = now
        return _encode_session(record)

    async def soft_delete_session(self, owner_id: str, session_id: str, expected_version: int) -> None:
        now = utc_now_naive()
        async with self._sessions() as session, session.begin():
            record = await session.scalar(
                select(PlatformSession)
                .where(PlatformSession.id == session_id, PlatformSession.owner_id == owner_id)
                .with_for_update()
            )
            if record is None or record.deleted_at is not None:
                raise PlatformError("RESOURCE_NOT_FOUND", "未找到该会话。", 404)
            if record.version != expected_version:
                raise PlatformError("VERSION_CONFLICT", "会话已更新，请重新核对后删除。", 409)
            # 新任务、补充输入、取消和删除均先锁定父会话。
            blockers = (await session.scalars(
                select(PlatformRun).where(
                    PlatformRun.session_id == record.id, PlatformRun.owner_id == owner_id,
                    PlatformRun.status.in_((*ACTIVE_RUN_STATUSES, "waiting_input")),
                ).order_by(PlatformRun.created_at, PlatformRun.id).with_for_update()
            )).all()
            if blockers:
                raise PlatformError("SESSION_BUSY", "请先处理会话中的未结束任务。", 409, {
                    "blocking_runs": [_blocking_run(run) for run in blockers],
                })
            record.deleted_at = now
            record.is_pinned = False
            record.pinned_at = None
            record.version += 1
            record.updated_at = now

    async def list_messages(self, owner_id: str, session_id: str, limit: int, cursor: str | None) -> dict[str, Any]:
        await self.get_session(owner_id, session_id)
        cursor_values = _decode_message_cursor(cursor)
        statement = select(PlatformMessage).where(PlatformMessage.session_id == session_id)
        statement = statement.where(or_(PlatformMessage.role == "user", PlatformMessage.run_id.is_(None),
            PlatformMessage.run_id.not_in(select(PlatformRun.id).where(
                PlatformRun.owner_id == owner_id, PlatformRun.status == "cancelled"))))
        if cursor_values is not None:
            created_at, message_id = cursor_values
            statement = statement.where(
                or_(
                    PlatformMessage.created_at < created_at,
                    and_(PlatformMessage.created_at == created_at, PlatformMessage.id < message_id),
                )
            )
        statement = statement.order_by(PlatformMessage.created_at.desc(), PlatformMessage.id.desc()).limit(limit + 1)
        async with self._sessions() as session:
            rows = list((await session.scalars(statement)).all())
        next_cursor = _encode_message_cursor(rows[limit - 1]) if len(rows) > limit else None
        return {
            "items": [
                {
                    "id": record.id,
                    "role": record.role,
                    "blocks": record.blocks_json,
                    "run_id": record.run_id,
                    "created_at": record.created_at.isoformat(),
                }
                for record in reversed(rows[:limit])
            ],
            "next_cursor": next_cursor,
        }

    async def create_run(
        self,
        *,
        owner_id: str,
        session_id: str,
        mode: RunMode,
        capability_id: str,
        input_value: dict[str, Any],
        idempotency_key: str,
    ) -> tuple[PlatformRun, bool]:
        run_id = str(uuid.uuid4())
        created_at = datetime.utcnow()
        digest = request_hash("run.create", {"session_id": session_id, "mode": mode.value, **input_value})
        input_value = {**input_value, "request_hash": digest}
        try:
            async with self._sessions() as session, session.begin():
                if "catalog_context" in input_value and session.get_bind().dialect.name == "mysql":
                    await session.connection(execution_options={"isolation_level": "REPEATABLE READ"})
                session_record = await session.scalar(
                    select(PlatformSession)
                    .where(
                        PlatformSession.id == session_id,
                        PlatformSession.owner_id == owner_id,
                        PlatformSession.deleted_at.is_(None),
                    )
                    .with_for_update()
                )
                if session_record is None:
                    raise PlatformError("RESOURCE_NOT_FOUND", "未找到该会话。", 404)

                prior = await session.scalar(
                    select(PlatformRun).where(
                        PlatformRun.owner_id == owner_id,
                        PlatformRun.idempotency_key == idempotency_key,
                    )
                )
                if prior is not None:
                    if prior.session_id != session_id:
                        raise PlatformError("IDEMPOTENCY_CONFLICT", "幂等键已用于其他请求。", 409)
                    check_idempotency(prior.input_json.get("request_hash", ""), digest)
                    return prior, False

                if "catalog_context" in input_value:
                    from zhanggui.catalog.context import CatalogContext, resolve_snapshot

                    if capability_id != "orchestration.auto" or input_value.get("case_id") or session_record.state_json.get("case_id") or (
                        session_record.version > 1 and not session_record.state_json.get("catalog_thread")
                    ):
                        raise PlatformError("CATALOG_THREAD_CONFLICT", "请为商品咨询新建独立会话，不能复用业务办理线程。", 409)
                    input_value = {**input_value, "catalog_snapshot": await resolve_snapshot(
                        session, CatalogContext.model_validate(input_value["catalog_context"]))}
                    session_record.state_json = {**session_record.state_json, "catalog_thread": True}
                elif session_record.state_json.get("catalog_thread"):
                    raise PlatformError("CATALOG_THREAD_CONFLICT", "商品咨询会话不能转换为订单办理，请新建会话。", 409)
                elif capability_id == "orchestration.auto" and input_value.get("case_id"):
                    await prepare_case_run(session, session_record, input_value)
                elif capability_id == "orchestration.auto" and session_record.state_json.get("case_id"):
                    raise PlatformError("CASE_MODE_CONFLICT", "当前会话绑定服务问题，请继续原服务流程或新建工作台会话。", 409)
                elif session_record.state_json.get("case_id"):
                    raise PlatformError("CASE_MODE_CONFLICT", "服务问题会话请使用统一服务模式。", 409)

                active_run = await session.scalar(
                    select(PlatformRun.id)
                    .where(
                        PlatformRun.session_id == session_id,
                        PlatformRun.status.in_((*ACTIVE_RUN_STATUSES, "waiting_input")),
                    )
                    .limit(1)
                )
                if active_run is not None:
                    raise PlatformError("SESSION_BUSY", "当前会话已有正在处理的任务。", 409)
                pending = session_record.state_json.get("pending_input")
                if mode == RunMode.SERVICE and isinstance(pending, dict) and pending.get("source") == "service":
                    raise PlatformError("PENDING_SERVICE_INPUT", "请先完成或结束当前客服流程。", 409)

                run = PlatformRun(
                    id=run_id,
                    owner_id=owner_id,
                    session_id=session_id,
                    mode=mode.value,
                    capability_id=capability_id,
                    status="queued",
                    input_json=input_value,
                    idempotency_key=idempotency_key,
                    attempt=0,
                    last_event_sequence=0,
                )
                session_record.version += 1
                session_record.mode = mode.value
                query = input_value.get("query")
                if session_record.title == "新会话" and isinstance(query, str):
                    session_record.title = query.strip()[:96]
                if isinstance(query, str):
                    message = PlatformMessage(
                        id=str(uuid.uuid4()),
                        session_id=session_id,
                        role="user",
                        blocks_json=[{"type": "text", "text": query}],
                        created_at=created_at,
                    )
                    # 通过关系赋值，让 ORM 先写 platform_runs 再写 platform_messages，
                    # 否则外键会因插入顺序失败。
                    message.run = run
                    session.add(message)
                else:
                    session.add(run)
                _append_event(session, run, "run.queued", {
                    "mode": mode.value,
                    "channel": _configured_execution_channel(capability_id, self._worker_concurrency),
                    "queue_wait_ms": None,
                })
                await session.flush()
        except IntegrityError:
            prior = await self.get_run_by_idempotency(owner_id, idempotency_key)
            if prior.session_id != session_id:
                raise PlatformError("IDEMPOTENCY_CONFLICT", "幂等键已用于其他请求。", 409) from None
            check_idempotency(prior.input_json.get("request_hash", ""), digest)
            return prior, False
        return run, True

    async def get_run(self, owner_id: str, run_id: str) -> PlatformRun:
        async with self._sessions() as session:
            run = await session.scalar(
                select(PlatformRun).where(PlatformRun.id == run_id, visible_run(owner_id))
            )
        if run is None:
            raise PlatformError("RESOURCE_NOT_FOUND", "未找到该任务。", 404)
        return run

    async def get_latest_run_for_session(self, owner_id: str, session_id: str) -> PlatformRun:
        async with self._sessions() as session:
            record = await session.scalar(select(PlatformSession.id).where(
                PlatformSession.id == session_id, PlatformSession.owner_id == owner_id,
            ))
            if record is None:
                raise PlatformError("RESOURCE_NOT_FOUND", "未找到该会话。", 404)
            run = await session.scalar(select(PlatformRun).where(
                PlatformRun.session_id == session_id, PlatformRun.owner_id == owner_id,
            ).order_by(PlatformRun.created_at.desc(), PlatformRun.id.desc()).limit(1))
        if run is None:
            raise PlatformError("STALE_INPUT", "当前会话没有可继续的任务。", 409)
        return run

    async def get_run_scheduling(self, owner_id: str, run_ids: list[str]) -> dict[str, dict[str, Any]]:
        if not run_ids:
            return {}
        latest = (
            select(PlatformRunEvent.run_id, func.max(PlatformRunEvent.sequence).label("sequence"))
            .join(PlatformRun, PlatformRun.id == PlatformRunEvent.run_id)
            .where(
                visible_run(owner_id),
                PlatformRunEvent.run_id.in_(run_ids),
                PlatformRunEvent.event_type.in_(("run.queued", "run.started")),
            )
            .group_by(PlatformRunEvent.run_id)
            .subquery()
        )
        async with self._sessions() as session:
            rows = (await session.execute(
                select(PlatformRunEvent.run_id, PlatformRunEvent.payload_json)
                .join(latest, and_(PlatformRunEvent.run_id == latest.c.run_id,
                                  PlatformRunEvent.sequence == latest.c.sequence))
            )).all()
        return {run_id: {
            "channel": payload.get("channel"),
            "queue_wait_ms": payload.get("queue_wait_ms"),
        } for run_id, payload in rows}

    async def list_runs(
        self,
        owner_id: str,
        limit: int,
        cursor: str | None,
        session_id: str | None = None,
    ) -> dict[str, Any]:
        cursor_values = _decode_cursor(cursor)
        statement = select(PlatformRun).where(visible_run(owner_id))
        if session_id is not None:
            statement = statement.where(PlatformRun.session_id == session_id)
        if cursor_values is not None:
            created_at, record_id = cursor_values
            statement = statement.where(
                or_(
                    PlatformRun.created_at < created_at,
                    and_(PlatformRun.created_at == created_at, PlatformRun.id < record_id),
                )
            )
        statement = statement.order_by(PlatformRun.created_at.desc(), PlatformRun.id.desc()).limit(limit + 1)
        async with self._sessions() as session:
            rows = list((await session.scalars(statement)).all())
        next_cursor = _encode_cursor(rows[limit - 1]) if len(rows) > limit else None
        return {"items": [_encode_run_summary(record) for record in rows[:limit]], "next_cursor": next_cursor}

    async def cancel_run(self, owner_id: str, run_id: str) -> PlatformRun:
        started = time.monotonic()
        logger.info("run.cancel.request_received", extra={"run_id": run_id})
        async with self._sessions() as session, session.begin():
            await self._lock_session_for_run(session, run_id)
            run = await session.scalar(
                select(PlatformRun)
                .where(PlatformRun.id == run_id, visible_run(owner_id))
                .with_for_update()
            )
            if run is None:
                raise PlatformError("RESOURCE_NOT_FOUND", "未找到该任务。", 404)
            if run.status in {"queued", "waiting_input"}:
                await self._finalize_cancelled(session, run)
            elif run.status == "running":
                run.status = "cancelling"
                _append_event(session, run, "run.cancellation_requested", {})
        logger.info("run.cancel.intent_committed", extra={"run_id": run_id, "status": run.status,
                    "duration_ms": round((time.monotonic() - started) * 1000, 2)})
        return run

    async def _finalize_cancelled(self, session: Any, run: PlatformRun) -> None:
        if run.status not in {"queued", "waiting_input", "cancelling"}:
            return
        run.status = "cancelled"
        run.result_json = None
        run.error_json = None
        session_record = await session.scalar(select(PlatformSession).where(
            PlatformSession.id == run.session_id,
        ).with_for_update())
        if session_record is not None:
            pending = session_record.state_json.get("pending_input") or {}
            if pending.get("target_run_id") == run.id:
                session_record.version += 1
                session_record.state_json = {**session_record.state_json, "pending_input": None}
        _append_event(session, run, "blocks.reset", {"attempt": run.attempt})
        await finish_case(session, run, "open")
        run.lease_owner = None
        run.lease_expires_at = None
        _append_event(session, run, "run.cancelled", {})

    async def get_latest_run(self, owner_id: str, session_id: str) -> PlatformRun | None:
        await self.get_session(owner_id, session_id)
        async with self._sessions() as session:
            return await session.scalar(
                select(PlatformRun)
                .where(PlatformRun.owner_id == owner_id, PlatformRun.session_id == session_id)
                .order_by(PlatformRun.created_at.desc(), PlatformRun.id.desc())
                .limit(1)
            )

    async def create_action_run(
        self,
        *,
        owner_id: str,
        session_id: str,
        action_id: str,
        service_version: int,
        idempotency_key: str,
    ) -> tuple[PlatformRun, bool]:
        run_id = str(uuid.uuid4())
        digest = request_hash("action.submit", {"session_id": session_id, "action_id": action_id,
                                                "service_version": service_version})
        try:
            async with self._sessions() as session, session.begin():
                session_record = await session.scalar(
                    select(PlatformSession)
                    .where(
                        PlatformSession.id == session_id,
                        PlatformSession.owner_id == owner_id,
                        PlatformSession.deleted_at.is_(None),
                    )
                    .with_for_update()
                )
                if session_record is None:
                    raise PlatformError("RESOURCE_NOT_FOUND", "未找到该会话。", 404)
                prior = await session.scalar(
                    select(PlatformRun).where(
                        PlatformRun.owner_id == owner_id,
                        PlatformRun.idempotency_key == idempotency_key,
                    )
                )
                if prior is not None:
                    if prior.session_id != session_id:
                        raise PlatformError("IDEMPOTENCY_CONFLICT", "幂等键已用于其他请求。", 409)
                    check_idempotency(prior.input_json.get("request_hash", ""), digest)
                    return prior, False
                if session_record.version != service_version:
                    raise PlatformError("STALE_ACTION", "客服办理状态已更新，请刷新后重试。", 409)
                latest = await session.scalar(
                    select(PlatformRun)
                    .where(PlatformRun.session_id == session_id)
                    .order_by(PlatformRun.created_at.desc(), PlatformRun.id.desc())
                    .limit(1)
                    .with_for_update()
                )
                if latest is None or latest.status != "waiting_input" or latest.mode != RunMode.SERVICE.value:
                    raise PlatformError("STALE_ACTION", "当前会话没有可继续的客服办理任务。", 409)
                if session_record.version != service_version:
                    raise PlatformError("STALE_ACTION", "客服办理状态已更新，请刷新后重试。", 409)
                pending_action = latest.input_json.get("pending_action") or {}
                options = pending_action.get("options") or []
                selected = next((option for option in options if option.get("action_id") == action_id), None)
                if selected is None:
                    raise PlatformError("STALE_ACTION", "该办理选项已失效，请刷新后重新选择。", 409)
                active = await session.scalar(
                    select(PlatformRun.id)
                    .where(
                        PlatformRun.session_id == session_id,
                        PlatformRun.status.in_(ACTIVE_RUN_STATUSES),
                    )
                    .limit(1)
                )
                if active is not None:
                    raise PlatformError("SESSION_BUSY", "当前会话已有正在处理的任务。", 409)
                run = PlatformRun(
                    id=run_id,
                    owner_id=owner_id,
                    session_id=session_id,
                    mode=RunMode.SERVICE.value,
                    capability_id="customer_service.turn",
                    status="queued",
                    input_json={
                        "query": latest.input_json.get("query"),
                        "action_id": action_id,
                        "service_version": service_version,
                        "pending_action": pending_action,
                        "answer": selected["value"],
                        "request_hash": digest,
                    },
                    idempotency_key=idempotency_key,
                    attempt=0,
                    last_event_sequence=0,
                )
                session_record.version += 1
                latest.status = "completed"
                _append_event(session, latest, "input.consumed", {"continuation_run_id": run_id})
                session_record.state_json = {**session_record.state_json, "pending_input": None}
                session.add(run)
                _append_event(session, run, "run.queued", {
                    "mode": RunMode.SERVICE.value,
                    "channel": _configured_execution_channel(run.capability_id, self._worker_concurrency),
                    "queue_wait_ms": None,
                })
                await session.flush()
        except IntegrityError:
            prior = await self.get_run_by_idempotency(owner_id, idempotency_key)
            if prior.session_id != session_id:
                raise PlatformError("IDEMPOTENCY_CONFLICT", "幂等键已用于其他请求。", 409) from None
            check_idempotency(prior.input_json.get("request_hash", ""), digest)
            return prior, False
        return run, True

    async def create_input_run(
        self,
        *,
        owner_id: str,
        session_id: str,
        interaction_id: str,
        interaction_version: int,
        text: str,
        idempotency_key: str,
        case_id: str | None = None,
        expected_case_version: int | None = None,
        expected_capability_id: str | None = None,
    ) -> tuple[PlatformRun, bool]:
        run_id = str(uuid.uuid4())
        digest = request_hash("input.submit", {"session_id": session_id, "interaction_id": interaction_id,
                              "interaction_version": interaction_version, "text": text,
                              "case_id": case_id, "expected_case_version": expected_case_version})
        try:
            async with self._sessions() as session, session.begin():
                session_record = await session.scalar(
                    select(PlatformSession)
                    .where(
                        PlatformSession.id == session_id,
                        PlatformSession.owner_id == owner_id,
                        PlatformSession.deleted_at.is_(None),
                    )
                    .with_for_update()
                )
                if session_record is None:
                    raise PlatformError("RESOURCE_NOT_FOUND", "未找到该会话。", 404)
                prior = await session.scalar(
                    select(PlatformRun).where(
                        PlatformRun.owner_id == owner_id,
                        PlatformRun.idempotency_key == idempotency_key,
                    )
                )
                if prior is not None:
                    if prior.session_id != session_id:
                        raise PlatformError("IDEMPOTENCY_CONFLICT", "幂等键已用于其他请求。", 409)
                    check_idempotency(prior.input_json.get("request_hash", ""), digest)
                    return prior, False
                case_record = await case_for_session(session, session_record)
                if case_record is not None:
                    if case_record.id != case_id or case_record.version != expected_case_version:
                        raise PlatformError("STALE_CASE", "服务问题已更新，请刷新后继续。", 409)
                    if case_record.status != "waiting_input":
                        raise PlatformError("STALE_INPUT", "服务问题当前没有可继续的选择。", 409)
                latest = await session.scalar(
                    select(PlatformRun)
                    .where(PlatformRun.session_id == session_id)
                    .order_by(PlatformRun.created_at.desc(), PlatformRun.id.desc())
                    .limit(1)
                    .with_for_update()
                )
                if latest is None or latest.status != "waiting_input":
                    raise PlatformError("STALE_INPUT", "当前会话没有待处理的澄清问题。", 409)
                if expected_capability_id is not None and latest.capability_id != expected_capability_id:
                    raise PlatformError("STALE_INPUT", "待处理任务能力已变化，请重新读取任务状态。", 409)
                if latest.input_json.get("interaction_id") != interaction_id:
                    raise PlatformError("STALE_INPUT", "该澄清问题已失效，请刷新后重试。", 409)
                if latest.input_json.get("interaction_version") != interaction_version:
                    raise PlatformError("STALE_INPUT", "澄清状态已更新，请刷新后重试。", 409)
                if case_record is not None:
                    pending = session_record.state_json.get("pending_input") or {}
                    if (pending.get("id") != interaction_id or pending.get("version") != interaction_version
                            or pending.get("target_run_id") != latest.id or pending.get("source") != "auto"):
                        raise PlatformError("STALE_INPUT", "当前服务问题的澄清指针已变化，请重新读取状态。", 409)
                if latest.capability_id not in {"knowledge.query", "analytics.query", "customer_service.turn", "orchestration.auto"}:
                    raise PlatformError("CAPABILITY_UNAVAILABLE", "该澄清流程尚未接入统一后端。", 503)
                if latest.mode in {"service", "auto", "knowledge"}:
                    options = (latest.input_json.get("pending_action") or {}).get("options") or []
                    if options and text not in [option.get("value") for option in options]:
                        raise PlatformError("INVALID_INPUT", "请选择当前有效订单选项。", 400)
                active = await session.scalar(
                    select(PlatformRun.id)
                    .where(
                        PlatformRun.session_id == session_id,
                        PlatformRun.status.in_(ACTIVE_RUN_STATUSES),
                    )
                    .limit(1)
                )
                if active is not None:
                    raise PlatformError("SESSION_BUSY", "当前会话已有正在处理的任务。", 409)
                run = PlatformRun(
                    id=run_id,
                    owner_id=owner_id,
                    session_id=session_id,
                    mode=RunMode(latest.mode),
                    capability_id=latest.capability_id,
                    status="queued",
                    input_json={
                        "query": latest.input_json.get("query"),
                        "interaction_id": interaction_id,
                        "interaction_version": interaction_version,
                        "answer": text,
                        "request_hash": digest,
                        **({"mcp_request": latest.input_json["mcp_request"]}
                           if isinstance(latest.input_json.get("mcp_request"), dict) else {}),
                        **({"pending_action": latest.input_json.get("pending_action")} if latest.mode in {"service", "auto", "knowledge"} else {}),
                        **({"case_id": case_id} if case_record is not None else {}),
                    },
                    idempotency_key=idempotency_key,
                    attempt=0,
                    last_event_sequence=0,
                )
                session_record.version += 1
                if case_record is not None:
                    transition(session, case_record, "open", "input_consumed", run_id)
                latest.status = "completed"
                _append_event(session, latest, "input.consumed", {"continuation_run_id": run_id})
                session_record.state_json = {**session_record.state_json, "pending_input": None}
                session.add(run)
                _append_event(session, run, "run.queued", {
                    "mode": latest.mode,
                    "continuation": True,
                    "channel": _configured_execution_channel(latest.capability_id, self._worker_concurrency),
                    "queue_wait_ms": None,
                })
                await session.flush()
        except IntegrityError:
            prior = await self.get_run_by_idempotency(owner_id, idempotency_key)
            if prior.session_id != session_id:
                raise PlatformError("IDEMPOTENCY_CONFLICT", "幂等键已用于其他请求。", 409) from None
            check_idempotency(prior.input_json.get("request_hash", ""), digest)
            return prior, False
        return run, True

    async def abandon_pending_input(
        self,
        owner_id: str,
        session_id: str,
        interaction_id: str,
        interaction_version: int,
    ) -> PlatformSession:
        async with self._sessions() as session, session.begin():
            session_record = await session.scalar(
                select(PlatformSession)
                .where(PlatformSession.id == session_id, PlatformSession.owner_id == owner_id,
                       PlatformSession.deleted_at.is_(None))
                .with_for_update()
            )
            if session_record is None:
                raise PlatformError("RESOURCE_NOT_FOUND", "未找到该会话。", 404)
            latest = await session.scalar(
                select(PlatformRun)
                .where(PlatformRun.session_id == session_id)
                .order_by(PlatformRun.created_at.desc(), PlatformRun.id.desc())
                .limit(1)
                .with_for_update()
            )
            if (
                latest is None
                or latest.status != "waiting_input"
                or latest.input_json.get("interaction_id") != interaction_id
                or latest.input_json.get("interaction_version") != interaction_version
            ):
                raise PlatformError("STALE_INPUT", "该澄清问题已失效，请刷新后重试。", 409)
            if latest.capability_id not in {"knowledge.query", "analytics.query", "orchestration.auto"}:
                raise PlatformError("CAPABILITY_UNAVAILABLE", "该澄清流程尚未接入统一后端。", 503)
            await self._finalize_cancelled(session, latest)
            latest.error_json = {"code": "INPUT_ABANDONED", "message": "用户已放弃本次澄清。"}
            session.add(
                PlatformMessage(
                    id=str(uuid.uuid4()),
                    session_id=session_id,
                    run_id=latest.id,
                    role="assistant",
                    blocks_json=[{"type": "text", "text": "已放弃本次澄清，原业务办理状态已保留。"}],
                )
            )
            _append_event(session, latest, "input.abandoned", {"interaction_id": interaction_id})
            await session.flush()
        return session_record

    async def list_run_events(self, owner_id: str, run_id: str, after_sequence: int) -> list[PlatformRunEvent]:
        _, events = await self.get_run_and_events(owner_id, run_id, after_sequence)
        return events

    async def get_run_and_events(
        self, owner_id: str, run_id: str, after_sequence: int,
    ) -> tuple[PlatformRun, list[PlatformRunEvent]]:
        async with self._sessions() as session:
            run = await session.scalar(select(PlatformRun).where(PlatformRun.id == run_id, visible_run(owner_id)))
            if run is None:
                raise PlatformError("RESOURCE_NOT_FOUND", "未找到该任务。", 404)
            statement = (
                select(PlatformRunEvent)
                .join(PlatformRun, PlatformRun.id == PlatformRunEvent.run_id)
                .where(
                    PlatformRun.id == run_id,
                    PlatformRun.owner_id == owner_id,
                    PlatformRunEvent.sequence > after_sequence,
                )
                .order_by(PlatformRunEvent.sequence.asc())
                .limit(200)
            )
            events = list((await session.scalars(statement)).all())
            if after_sequence > run.last_event_sequence:
                raise PlatformError("INVALID_CURSOR", "事件游标超出当前进度。", 400)
            if (not events and after_sequence < run.last_event_sequence) or any(
                event.sequence != after_sequence + index for index, event in enumerate(events, start=1)
            ):
                raise PlatformError("EVENT_CURSOR_EXPIRED", "历史事件不完整，请重新读取任务。", 409)
            if run.status in {"cancelling", "cancelled", "failed", "interrupted"}:
                content_types = {"content.delta", "content.completed", "block.upsert", "run.completed", "run.waiting_input", "input.required"}
                events = [PlatformRunEvent(id=event.id, run_id=event.run_id, sequence=event.sequence,
                    event_type="blocks.reset", step_id=None, payload_json={"attempt": run.attempt}, created_at=event.created_at)
                    if event.event_type in content_types else event for event in events]
            return run, events

    async def claim_next_run(self, worker_id: str, *, analytics: bool | None = None) -> PlatformRun | None:
        async with self._sessions() as session, session.begin():
            now = datetime.utcnow()
            candidate = await session.scalar(
                select(PlatformRun)
                .where(
                    or_(
                        PlatformRun.status == "queued",
                        and_(PlatformRun.status.in_(("running", "cancelling")), or_(PlatformRun.lease_expires_at.is_(None), PlatformRun.lease_expires_at < now)),
                    )
                )
                .where(True if analytics is None else (
                    PlatformRun.capability_id == "analytics.query" if analytics else PlatformRun.capability_id != "analytics.query"
                ))
                .order_by(PlatformRun.created_at.asc(), PlatformRun.id.asc())
                .limit(1)
            )
            if candidate is None:
                return None
            await self._lock_session_for_run(session, candidate.id)
            candidate = await session.scalar(select(PlatformRun).where(
                PlatformRun.id == candidate.id,
                or_(PlatformRun.status == "queued", and_(PlatformRun.status.in_(("running", "cancelling")),
                    or_(PlatformRun.lease_expires_at.is_(None), PlatformRun.lease_expires_at < now))),
            ).with_for_update(skip_locked=True).execution_options(populate_existing=True))
            if candidate is None:
                return None
            if candidate.status == "cancelling":
                await self._finalize_cancelled(session, candidate)
                return None
            claimed_at = datetime.utcnow()
            candidate.status = "running"
            candidate.attempt += 1
            if candidate.attempt > 1:
                candidate.result_json = None
                _append_event(session, candidate, "blocks.reset", {"attempt": candidate.attempt})
            candidate.lease_owner = worker_id
            candidate.lease_expires_at = claimed_at + timedelta(seconds=self._worker_lease_seconds)
            channel = _claimed_execution_channel(analytics)
            wait_ms = (claimed_at - candidate.created_at).total_seconds() * 1000
            queue_wait_ms = int(wait_ms) if candidate.attempt == 1 and wait_ms >= 0 else None
            _append_event(session, candidate, "run.started", {
                "attempt": candidate.attempt,
                "channel": channel,
                "queue_wait_ms": queue_wait_ms,
                "queue_wait_basis": "created_at_to_claim" if queue_wait_ms is not None else "unavailable",
            })
            logger.info("run.queue_wait", extra={"run_id": candidate.id, "attempt": candidate.attempt,
                        "queue_wait_ms": queue_wait_ms,
                        "reason": "utc_wall_clock_estimate" if candidate.attempt == 1 and wait_ms >= 0 else "retry_or_clock_skew"})
            await session.flush()
            return candidate

    async def cancel_stale_run(self) -> PlatformRun | None:
        async with self._sessions() as session, session.begin():
            now = datetime.utcnow()
            candidate = await session.scalar(
                select(PlatformRun)
                .where(
                    PlatformRun.status == "cancelling",
                    or_(PlatformRun.lease_expires_at.is_(None), PlatformRun.lease_expires_at <= now),
                )
                .order_by(PlatformRun.updated_at.asc(), PlatformRun.id.asc())
                .limit(1)
            )
            if candidate is None:
                return None
            await self._lock_session_for_run(session, candidate.id)
            candidate = await session.scalar(select(PlatformRun).where(
                PlatformRun.id == candidate.id, PlatformRun.status == "cancelling",
                or_(PlatformRun.lease_expires_at.is_(None), PlatformRun.lease_expires_at <= now),
            ).with_for_update(skip_locked=True).execution_options(populate_existing=True))
            if candidate is None:
                return None
            await self._finalize_cancelled(session, candidate)
            await session.flush()
            return candidate

    async def extend_lease(self, run_id: str, worker_id: str, attempt: int) -> bool:
        async with self._sessions() as session, session.begin():
            run = await session.scalar(
                select(PlatformRun)
                .where(
                    PlatformRun.id == run_id,
                    PlatformRun.status == "running",
                    PlatformRun.lease_owner == worker_id,
                    PlatformRun.attempt == attempt,
                    PlatformRun.lease_expires_at > datetime.utcnow(),
                )
                .with_for_update()
            )
            if run is None:
                return False
            now = utc_now_naive()
            if run.lease_expires_at is None or run.lease_expires_at <= now:
                return False
            run.lease_expires_at = now + timedelta(
                seconds=self._worker_lease_seconds
            )
            await session.flush()
            return True

    async def should_cancel_run(self, run_id: str, worker_id: str, attempt: int) -> bool:
        return await self.execution_control(run_id, worker_id, attempt) == "cancelling"

    async def execution_control(self, run_id: str, worker_id: str, attempt: int) -> str:
        async with self._sessions() as session:
            row = (await session.execute(select(PlatformRun.status, PlatformRun.lease_owner,
                PlatformRun.attempt, PlatformRun.lease_expires_at).where(PlatformRun.id == run_id))).first()
        if row is None or row.lease_owner != worker_id or row.attempt != attempt or row.lease_expires_at is None:
            return "lease_lost"
        if row.lease_expires_at <= utc_now_naive() or row.status not in {"running", "cancelling"}:
            return "lease_lost"
        return row.status

    async def append_progress(
        self, run_id: str, worker_id: str, attempt: int, event: dict[str, Any],
    ) -> None:
        async with self._sessions() as session, session.begin():
            run = await self._owned_run(session, run_id, worker_id, attempt)
            if run.status != "running":
                return
            _append_event(session, run, "progress", {
                "step": event["step"], "status": event["status"],
            }, step_id=event["step_id"])

    async def append_delivery_batch(
        self, run_id: str, worker_id: str, attempt: int, events: list[tuple[str, dict[str, Any]]],
    ) -> None:
        started = time.monotonic()
        if not 1 <= len(events) <= 32:
            raise PlatformError("DELIVERY_INVALID", "增量事件批次数量无效。", 500)
        async with self._sessions() as session, session.begin():
            run = await self._owned_run(session, run_id, worker_id, attempt)
            if run.status != "running":
                raise PlatformError("WORKER_LEASE_LOST", "任务已取消，停止增量发布。", 409)
            allowed = {"progress", "content.delta", "content.completed", "block.upsert", "block.invalidated"}
            from zhanggui.knowledge.media_resolver import stored_event
            events = [(kind, stored_event(payload) if kind == 'block.upsert' else payload) for kind, payload in events]
            for event_type, payload in events:
                if event_type not in allowed:
                    raise PlatformError("DELIVERY_INVALID", "未知增量事件。", 500)
                _append_event(session, run, event_type, {**payload, "attempt": attempt,
                              "published_at_ms": int(time.time() * 1000)}, step_id=payload.get("step_id"))
            content_events = [(kind, payload) for kind, payload in events if kind != "progress"]
            if content_events:
                run.result_json = apply_delivery(run.result_json, content_events, attempt)
        logger.info("run.events.persisted", extra={"run_id": run_id, "attempt": attempt, "item_count": len(events),
                    "persistence_ms": round((time.monotonic() - started) * 1000, 2)})

    async def complete_run(
        self,
        run_id: str,
        worker_id: str,
        attempt: int,
        result_value: dict[str, Any],
    ) -> str:
        async with self._sessions() as session, session.begin():
            run = await self._owned_run(session, run_id, worker_id, attempt)
            if run.status == "cancelling":
                await self._finalize_cancelled(session, run)
                return "cancelled"
            if "catalog_context" in run.input_json:
                from zhanggui.catalog.validation import validate_result

                await validate_result(session, run.input_json["catalog_snapshot"], result_value)
            else:
                from zhanggui.knowledge.governance import validate_relations
                await validate_relations(session, [block['citation'] for block in result_value.get('blocks', [])
                                                   if block.get('type') == 'citation'], lock=True)
            run.status = "completed"
            requested_status = result_value.get("case_status", "answered")
            if (run.capability_id == "orchestration.auto" and "catalog_context" not in run.input_json
                    and run.input_json.get("case_id")):
                outcomes = result_value.get("outcomes")
                if not isinstance(outcomes, list) or not outcomes or not result_value.get("blocks"):
                    raise PlatformError("INVALID_CAPABILITY_RESULT", "统一服务必须返回目标处理结果和答复内容。", 500)
                extractive_fallback = any(isinstance(warning, dict) and warning.get('code') == 'KNOWLEDGE_EXTRACTIVE_FALLBACK'
                    for warning in result_value.get('warnings', []))
                expected_status = "answered" if not extractive_fallback and all(isinstance(item, dict) and item.get("status") == "succeeded" for item in outcomes) else "needs_review"
                if requested_status != expected_status:
                    raise PlatformError("INVALID_CAPABILITY_RESULT", "服务状态与目标处理结果不一致。", 500)
            if run.input_json.get("case_id") or run.capability_id != "orchestration.auto":
                result_value = await finish_case(session, run, requested_status, result_value)
                result_value.pop("case_status", None)
            elif run.capability_id == "orchestration.auto" and "catalog_context" not in run.input_json:
                outcomes = result_value.get("outcomes")
                if not isinstance(outcomes, list) or not outcomes or not result_value.get("blocks"):
                    raise PlatformError("INVALID_CAPABILITY_RESULT", "自动调度必须返回逐目标结果和答复内容。", 500)
            from zhanggui.knowledge.media_resolver import strip_transient_media
            if 'blocks' in result_value:
                result_value = {**result_value, 'blocks': strip_transient_media(result_value['blocks'])}
            run.result_json = result_value
            if run.mode == "service":
                session_record = await session.scalar(
                    select(PlatformSession).where(PlatformSession.id == run.session_id).with_for_update()
                )
                if session_record is not None:
                    session_record.version += 1
                    result_value = {
                        **result_value,
                        "service": {**result_value.get("service", {}), "version": session_record.version},
                    }
                    run.result_json = result_value
                    session_record.state_json = {
                        **session_record.state_json,
                        "pending_input": None,
                        "service": result_value["service"],
                    }
            run.lease_owner = None
            run.lease_expires_at = None
            _append_event(session, run, "run.completed", {"result": result_value})
            session.add(
                PlatformMessage(
                    id=str(uuid.uuid4()),
                    session_id=run.session_id,
                    run_id=run.id,
                    role="assistant",
                    blocks_json=_result_blocks(result_value),
                )
            )
        return "completed"

    async def fail_run(
        self,
        run_id: str,
        worker_id: str,
        attempt: int,
        error_code: str,
        message: str,
    ) -> str:
        async with self._sessions() as session, session.begin():
            run = await self._owned_run(session, run_id, worker_id, attempt)
            if run.status == "cancelling":
                await self._finalize_cancelled(session, run)
                return "cancelled"
            run.status = "failed"
            run.result_json = None
            _append_event(session, run, "blocks.reset", {"attempt": attempt})
            run.error_json = {"code": error_code, "message": message}
            await finish_case(session, run, "needs_review")
            run.lease_owner = None
            run.lease_expires_at = None
            _append_event(session, run, "run.failed", {"error": run.error_json})
            session.add(
                PlatformMessage(
                    id=str(uuid.uuid4()),
                    session_id=run.session_id,
                    run_id=run.id,
                    role="assistant",
                    blocks_json=[{"type": "text", "text": message}],
                )
            )
        return "failed"

    async def cancel_claimed_run(self, run_id: str, worker_id: str, attempt: int) -> None:
        async with self._sessions() as session, session.begin():
            run = await self._owned_run(session, run_id, worker_id, attempt)
            if run.status != "cancelling":
                return
            await self._finalize_cancelled(session, run)
        logger.info("run.cancel.terminal_committed", extra={"run_id": run_id, "attempt": attempt})

    async def await_input(
        self,
        run_id: str,
        worker_id: str,
        attempt: int,
        *,
        interaction_id: str,
        question: str,
        source: str,
        pending_action: dict[str, Any] | None = None,
        interaction_details: dict[str, Any] | None = None,
        blocks: list[dict[str, Any]] | None = None,
        service_state: dict[str, Any] | None = None,
        case_context: dict[str, Any] | None = None,
        decision_summary: dict[str, Any] | None = None,
    ) -> bool:
        async with self._sessions() as session, session.begin():
            run = await self._owned_run(session, run_id, worker_id, attempt)
            if run.status == "cancelling":
                await self._finalize_cancelled(session, run)
                return False
            if run.status != "running":
                raise PlatformError("WORKER_LEASE_LOST", "任务取消或租约失效。", 409)
            run.status = "waiting_input"
            run.input_json = {
                **run.input_json,
                "interaction_id": interaction_id,
                "interaction_version": 1,
                "question": question,
                "source": source,
                "pending_action": pending_action,
            }
            run.lease_owner = None
            run.lease_expires_at = None
            session_record = await session.scalar(
                select(PlatformSession).where(PlatformSession.id == run.session_id).with_for_update()
            )
            if session_record is None:
                raise PlatformError("RESOURCE_NOT_FOUND", "未找到该会话。", 404)
            session_record.version += 1
            session_record.state_json = {
                **session_record.state_json,
                "pending_input": {
                    "id": interaction_id,
                    "version": 1,
                    "question": question,
                    "source": source,
                    "target_run_id": run.id,
                },
                **({"service": {**service_state, "version": session_record.version}} if service_state is not None else {}),
            }
            interaction = {
                **(interaction_details or {}),
                "interaction_id": interaction_id,
                "interaction_version": 1,
                "question": question,
                "options": (pending_action or {}).get("options", []),
                "pending_action": pending_action,
                "service_version": session_record.version,
            }
            if run.mode == "auto" and run.input_json.get("case_id"):
                case_result = await finish_case(session, run, "waiting_input", {"_case_context": case_context or {}})
                interaction["service_case"] = case_result["service_case"]
                interaction["options"] = [{"id": item["value"], "label": item["label"]} for item in (pending_action or {}).get("options", [])]
                interaction.pop("pending_action", None)
            if run.mode == "service" and (pending_action or {}).get("kind") == "service_goals":
                interaction["options"] = [{key: item[key] for key in ("action_id", "value", "label")}
                                          for item in pending_action["options"]]
                interaction.pop("pending_action", None)
            if run.mode == "knowledge" and (pending_action or {}).get("kind") == "knowledge_scope":
                interaction["options"] = [{"id": item["value"], "label": item["label"]} for item in pending_action.get("options", [])]
                interaction.pop("pending_action", None)
            if run.mode == "auto" and not run.input_json.get("case_id"):
                interaction["options"] = [{"id": item.get("value"), "label": item.get("label", "选项")}
                                            for item in (pending_action or {}).get("options", [])
                                            if isinstance(item, dict) and isinstance(item.get("value"), str)]
                interaction.pop("pending_action", None)
            previous = getattr(run, "result_json", None) or {}
            previous_delivery = previous.get("delivery") or {}
            versions = previous_delivery.get("versions", {}) if previous_delivery.get("attempt") == attempt else {}
            final_blocks = stable_blocks("input", blocks or [{"type": "text", "text": question}])
            identifiers = {block["id"] for block in final_blocks}
            delivery_events = [
                ("block.invalidated", {"block_id": block["id"], "version": versions.get(block["id"], 0) + 1})
                for block in previous.get("blocks", [])
                if isinstance(block.get("id"), str) and block["id"] not in identifiers
            ]
            delivery_events.extend(
                ("content.completed" if block["type"] == "text" else "block.upsert",
                 {"block_id": block["id"], "version": versions.get(block["id"], 0) + 1,
                  "order": block["order"], "block": block})
                for block in final_blocks
            )
            from zhanggui.knowledge.media_resolver import stored_event
            delivery_events = [(kind, stored_event(payload) if kind == "block.upsert" else payload)
                               for kind, payload in delivery_events]
            delivered = apply_delivery({"blocks": previous.get("blocks", []), "delivery": previous_delivery}, delivery_events, attempt)
            run.result_json = {**delivered, "interaction": interaction}
            if decision_summary is not None:
                run.result_json = {**run.result_json, 'decision_summary': decision_summary}
                interaction = {**interaction, 'decision_summary': decision_summary}
            if run.mode == "auto" and run.input_json.get("case_id"):
                run.result_json = {**run.result_json, "service_case": case_result["service_case"]}
            session.add(
                PlatformMessage(
                    id=str(uuid.uuid4()),
                    session_id=run.session_id,
                    run_id=run.id,
                    role="assistant",
                    blocks_json=delivered["blocks"],
                )
            )
            for event_type, payload in delivery_events:
                event_payload = {**payload, "attempt": attempt}
                if len(json.dumps(event_payload, ensure_ascii=False).encode("utf-8")) <= 256 * 1024:
                    _append_event(session, run, event_type, event_payload)
                else:
                    logger.info("run.delivery.deferred", extra={"run_id": run.id, "reason": "large_block_waits_for_final_snapshot"})
            _append_event(
                session,
                run,
                "run.waiting_input" if run.mode in {"service", "auto"} else "input.required",
                interaction,
            )
        return True

    async def store_service_state(self, run_id: str, worker_id: str, attempt: int, state: dict[str, Any]) -> None:
        async with self._sessions() as session, session.begin():
            run = await self._owned_run(session, run_id, worker_id, attempt)
            if run.status != "running":
                raise PlatformError("WORKER_LEASE_LOST", "任务取消或租约失效。", 409)
            session_record = await session.scalar(
                select(PlatformSession).where(PlatformSession.id == run.session_id).with_for_update()
            )
            if session_record is None:
                raise PlatformError("RESOURCE_NOT_FOUND", "未找到该会话。", 404)
            session_record.version += 1
            session_record.state_json = {**session_record.state_json, "service": state}

    async def mark_input_abandoned(
        self,
        owner_id: str,
        session_id: str,
        interaction_id: str,
        interaction_version: int,
    ) -> None:
        async with self._sessions() as session, session.begin():
            session_record = await session.scalar(
                select(PlatformSession)
                .where(PlatformSession.id == session_id, PlatformSession.owner_id == owner_id,
                       PlatformSession.deleted_at.is_(None))
                .with_for_update()
            )
            if session_record is None:
                raise PlatformError("RESOURCE_NOT_FOUND", "未找到该会话。", 404)
            pending = session_record.state_json.get("pending_input")
            if (
                not isinstance(pending, dict)
                or pending.get("id") != interaction_id
                or pending.get("version") != interaction_version
            ):
                raise PlatformError("STALE_INPUT", "该澄清问题已失效，请刷新后重试。", 409)
            run = await session.scalar(
                select(PlatformRun)
                .where(
                    PlatformRun.id == pending.get("target_run_id"),
                    PlatformRun.session_id == session_id,
                    PlatformRun.owner_id == owner_id,
                    PlatformRun.status == "waiting_input",
                )
                .with_for_update()
            )
            if run is None:
                raise PlatformError("STALE_INPUT", "该澄清任务已变化，请刷新后重试。", 409)
            if run.capability_id not in {"knowledge.query", "analytics.query", "orchestration.auto", "customer_service.turn"}:
                raise PlatformError("CAPABILITY_UNAVAILABLE", "该澄清流程尚未接入统一后端。", 503)
            await self._finalize_cancelled(session, run)
            run.error_json = {"code": "INPUT_ABANDONED", "message": "用户已放弃本次澄清。"}
            session.add(
                PlatformMessage(
                    id=str(uuid.uuid4()),
                    session_id=session_id,
                    run_id=run.id,
                    role="assistant",
                    blocks_json=[{"type": "text", "text": "已放弃本次澄清，原业务办理状态已保留。"}],
                )
            )
            _append_event(session, run, "input.abandoned", {"interaction_id": interaction_id})

    async def get_run_by_idempotency(self, owner_id: str, idempotency_key: str) -> PlatformRun:
        async with self._sessions() as session:
            run = await session.scalar(
                select(PlatformRun).where(
                    visible_run(owner_id),
                    PlatformRun.idempotency_key == idempotency_key,
                )
            )
        if run is None:
            raise PlatformError("REQUEST_CONFLICT", "请求状态无法确认，请稍后查询任务状态。", 409)
        return run

    async def _lock_session_for_run(self, session: Any, run_id: str) -> None:
        session_id = await session.scalar(select(PlatformRun.session_id).where(PlatformRun.id == run_id))
        if session_id is not None:
            session_record = await session.scalar(select(PlatformSession).where(PlatformSession.id == session_id).with_for_update())
            if session_record is not None:
                await case_for_session(session, session_record)

    async def _owned_run(self, session: Any, run_id: str, worker_id: str, attempt: int) -> PlatformRun:
        await self._lock_session_for_run(session, run_id)
        run = await session.scalar(
            select(PlatformRun)
            .where(
                PlatformRun.id == run_id,
                PlatformRun.status.in_(("running", "cancelling")),
                PlatformRun.lease_owner == worker_id,
                PlatformRun.attempt == attempt,
                PlatformRun.lease_expires_at > datetime.utcnow(),
            )
            .with_for_update()
        )
        if run is None or run.lease_expires_at is None or run.lease_expires_at <= utc_now_naive():
            raise PlatformError("WORKER_LEASE_LOST", "任务执行租约已失效。", 409)
        return run


def _append_event(
    session: Any, run: PlatformRun, event_type: str, payload: dict[str, Any], *, step_id: str | None = None,
) -> None:
    run.last_event_sequence += 1
    session.add(
        PlatformRunEvent(
            run_id=run.id,
            sequence=run.last_event_sequence,
            event_type=event_type,
            step_id=step_id,
            payload_json=payload,
        )
    )


def _configured_execution_channel(capability_id: str, worker_concurrency: int) -> str:
    if worker_concurrency <= 1:
        return "shared"
    return "analytics" if capability_id == "analytics.query" else "general"


def _claimed_execution_channel(analytics: bool | None) -> str:
    if analytics is None:
        return "shared"
    return "analytics" if analytics else "general"


def _blocking_run(run: PlatformRun) -> dict[str, Any]:
    actions = ["wait"]
    if run.status == "waiting_input":
        actions = ["continue", "close_case" if run.input_json.get("case_id") else "abandon"]
    elif run.status in {"queued", "running"}:
        actions.append("cancel")
    return {"run_id": run.id, "status": run.status, "actions": actions}


def _encode_session_cursor(record: PlatformSession) -> str:
    data = json.dumps([bool(record.is_pinned), record.updated_at.isoformat(), record.id]).encode()
    return base64.urlsafe_b64encode(data).decode().rstrip("=")


def _decode_session_cursor(cursor: str | None) -> tuple[bool, datetime, str] | None:
    if not cursor:
        return None
    try:
        raw = base64.b64decode(cursor + "=" * (-len(cursor) % 4), altchars=b"-_", validate=True)
        pinned, updated, identifier = json.loads(raw)
        timestamp = datetime.fromisoformat(updated)
        if (not isinstance(pinned, bool) or not isinstance(identifier, str) or not identifier
                or timestamp.tzinfo is not None):
            raise ValueError
        return pinned, timestamp, identifier
    except (ValueError, TypeError, UnicodeDecodeError):
        raise PlatformError("INVALID_CURSOR", "会话游标已失效，请重新读取首页。", 400) from None


def _encode_run_summary(record: PlatformRun) -> dict[str, Any]:
    return {
        "run_id": record.id,
        "session_id": record.session_id,
        "mode": record.mode,
        "status": record.status,
        "created_at": record.created_at.isoformat(),
        "result": None if record.status in {"cancelling", "cancelled", "failed", "interrupted"} else record.result_json,
        "error": record.error_json,
    }


def _encode_session(record: PlatformSession) -> dict[str, Any]:
    return {
        "session_id": record.id,
        "title": record.title,
        "mode": record.mode,
        "version": record.version,
        "is_pinned": bool(getattr(record, "is_pinned", False)),
        "pinned_at": record.pinned_at.isoformat() if getattr(record, "pinned_at", None) else None,
        "created_at": record.created_at.isoformat(),
        "updated_at": record.updated_at.isoformat(),
    }


def _encode_cursor(record: Any) -> str:
    payload = json.dumps([record.created_at.isoformat(), record.id], separators=(",", ":")).encode()
    return base64.urlsafe_b64encode(payload).decode().rstrip("=")


def _decode_cursor(cursor: str | None) -> tuple[datetime, str] | None:
    if not cursor:
        return None
    try:
        raw = base64.urlsafe_b64decode(cursor + "=" * (-len(cursor) % 4))
        created_at, record_id = json.loads(raw)
        return datetime.fromisoformat(created_at), str(record_id)
    except (ValueError, TypeError, UnicodeDecodeError, json.JSONDecodeError):
        raise PlatformError("INVALID_CURSOR", "分页游标格式无效。", 400) from None


def _encode_message_cursor(record: PlatformMessage) -> str:
    payload = json.dumps([record.created_at.isoformat(), record.id], separators=(",", ":")).encode()
    return base64.urlsafe_b64encode(payload).decode().rstrip("=")


def _decode_message_cursor(cursor: str | None) -> tuple[datetime, str] | None:
    return _decode_cursor(cursor)


def _result_blocks(result_value: dict[str, Any]) -> list[dict[str, Any]]:
    blocks = result_value.get("blocks")
    if isinstance(blocks, list):
        return blocks
    text = result_value.get("text")
    if isinstance(text, str):
        return [{"type": "text", "text": text}]
    return [{"type": "text", "text": "任务已完成。"}]
