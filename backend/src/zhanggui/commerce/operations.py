"""平台沙箱原操作。只有受理者可在持有轮次和操作行锁时执行业务命令。"""

import hashlib
import json
from collections.abc import Awaitable, Callable
from decimal import Decimal, InvalidOperation
from typing import Any, Literal
from uuid import uuid4

from pydantic import BaseModel, ConfigDict, Field, model_validator
from sqlalchemy import insert as sql_insert, literal, select
from sqlalchemy.dialects.mysql import insert
from sqlalchemy.exc import SQLAlchemyError

from zhanggui.admin.authorization import require_commerce_manager
from zhanggui.catalog.models import Sku
from zhanggui.commerce.models import (
    CommerceInventory, CommerceOperation, CommerceOrder, CommerceOrderLine, CommercePostsale, CommerceRound,
)
from zhanggui.commerce.service import CommerceSandboxService, _iso, current_round
from zhanggui.core.errors import PlatformError
from zhanggui.storage.models import utc_now_naive

Action = Literal[
    "create", "pay", "cancel", "advance", "toggle_anomaly", "confirm_receipt", "complete",
    "apply_postsale", "review", "return", "inspect", "refund", "reship", "postsale_advance",
    "postsale_anomaly", "replacement_receipt", "admin_advance", "admin_toggle_anomaly",
    "admin_postsale_advance", "admin_postsale_anomaly",
]
_ADMIN = {"review", "inspect", "refund", "reship", "admin_advance", "admin_toggle_anomaly",
          "admin_postsale_advance", "admin_postsale_anomaly"}
_CLAIM = {"review", "return", "inspect", "refund", "reship", "postsale_advance", "postsale_anomaly",
          "replacement_receipt", "admin_postsale_advance", "admin_postsale_anomaly"}
_REJECTIONS = {
    "CHECKOUT_CONFLICT", "ITEM_UNAVAILABLE", "ORDER_EXPIRED", "VERSION_CONFLICT",
    "INVALID_ORDER_STATE", "INVALID_POSTSALE_STATE", "LOGISTICS_BLOCKED", "POSTSALE_ACTIVE",
    "POSTSALE_QUANTITY_EXCEEDED", "POSTSALE_WINDOW_CLOSED", "POSTSALE_ELIGIBILITY_UNKNOWN",
    "REPLACEMENT_STOCK_SHORTAGE",
}
_TARGET = dict(min_length=1, max_length=50, pattern=r"^[A-Za-z0-9_-]+$")


class OperationRef(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True, strict=True)

    round_id: str = Field(min_length=1, max_length=36)
    action: Action
    order_id: str | None = Field(None, **_TARGET)
    order_detail_id: str | None = Field(None, **_TARGET)
    postsale_id: str | None = Field(None, **_TARGET)

    @model_validator(mode="after")
    def check_target(self):
        if ((self.action != "create") != bool(self.order_id)
                or (self.action in _CLAIM) != bool(self.postsale_id)
                or (self.action == "apply_postsale") != bool(self.order_detail_id)):
            raise ValueError("操作与原目标不匹配。")
        return self


def intent_hash(ref: OperationRef, body: BaseModel) -> str:
    # 业务入口先按动作完成参数校验。保留模型缺省语义、原版本、支付选择与全部业务字段。
    data = body.model_dump(mode="json", exclude_none=True)
    data.pop("idempotency_key", None)
    if data.get("round_id") != ref.round_id or any(
        field in data and data[field] != getattr(ref, field)
        for field in ("order_id", "order_detail_id", "postsale_id")
    ):
        raise PlatformError("INVALID_INPUT", "原操作的轮次或目标不一致。", 422)
    if ref.action == "create":
        try:
            lines = data["items"]
            if not lines or len({line["sku_id"] for line in lines}) != len(lines):
                raise ValueError
            for line in lines:
                cents = Decimal(str(line["expected_unit_price"])) * 100
                if not cents.is_finite() or cents != cents.to_integral_value():
                    raise ValueError
                line["expected_unit_price"] = int(cents)
            lines.sort(key=lambda line: line["sku_id"])
        except (TypeError, ValueError, KeyError, InvalidOperation):
            raise PlatformError("INVALID_INPUT", "请核对商品和每行确认价。", 422) from None
    elif type(data.get("expected_version")) is not int:
        raise PlatformError("INVALID_INPUT", "缺少原操作版本。", 422)
    canonical = json.dumps([ref.model_dump(exclude_none=True), data], sort_keys=True, separators=(",", ":"), allow_nan=False)
    return hashlib.sha256(canonical.encode()).hexdigest()


def _missing():
    return PlatformError("RESOURCE_NOT_FOUND", "记录不存在或当前账号不可访问。", 404)


def _conflict():
    return PlatformError("IDEMPOTENCY_CONFLICT", "提交内容与原操作不一致，请核对原结果。", 409)


def _original(row: CommerceOperation) -> OperationRef:
    return OperationRef(round_id=row.round_id, action=row.action,
                        order_id=None if row.action == "create" else row.order_id,
                        order_detail_id=row.order_detail_id if row.action == "apply_postsale" else None,
                        postsale_id=row.postsale_id if row.action in _CLAIM else None)


async def _authorize(session, settings, actor, ref, *, result_order=None, result_claim=None, writing=False):
    if ref.action in _ADMIN:
        await require_commerce_manager(session, settings, actor)
    order_id = ref.order_id or result_order
    if not order_id:
        return
    query = select(CommerceOrder.order_id).where(
        CommerceOrder.order_id == order_id, CommerceOrder.round_id == ref.round_id)
    if ref.action not in _ADMIN:
        query = query.where(CommerceOrder.owner_id == actor)
    claim = ref.postsale_id or result_claim
    if ref.order_detail_id or claim:
        query = query.join(CommerceOrderLine)
        if ref.order_detail_id:
            query = query.where(CommerceOrderLine.order_detail_id == ref.order_detail_id)
        if claim:
            query = query.join(CommercePostsale).where(CommercePostsale.postsale_id == claim)
    if not await session.scalar(query.with_for_update(read=not writing)):
        raise _missing()


def _operation_error(exc):
    args = getattr(getattr(exc, "orig", None), "args", ())
    if args and args[0] in (1205, 1213):
        return PlatformError("OPERATION_IN_PROGRESS", "原操作仍在处理中，请稍后核对。", 409)
    return PlatformError("COMMERCE_UNAVAILABLE", "暂未确认原操作结果，请稍后核对。", 503)


# 命令在当前事务内返回成交订单号和适用的售后单号，不自行提交。
Command = Callable[[Any, CommerceOperation], Awaitable[tuple[str, str | None]]]


class OperationService:
    def __init__(self, sessions, settings):
        self.sessions = sessions
        self.settings = settings
        if sessions is None:
            raise PlatformError("COMMERCE_UNAVAILABLE", "平台沙箱暂不可用。", 503)

    async def read(self, actor: str, round_id: str, key: str):
        return await self._resolve(actor, round_id, key)

    async def close(self, actor: str, key: str, ref: OperationRef):
        return await self._resolve(actor, ref.round_id, key, ref=ref)

    async def reset(self, actor: str, previous: str, key: str):
        try:
            async with self.sessions() as session, session.begin():
                current = await session.scalar(select(CommerceRound).where(
                    CommerceRound.current_slot == 1).with_for_update())
                await require_commerce_manager(session, self.settings, actor, reset=True)
                if not current:
                    raise PlatformError("COMMERCE_UNAVAILABLE", "当前演示轮次暂不可读。", 503)
                prior = await session.scalar(select(CommerceOperation).where(
                    CommerceOperation.actor_id == actor, CommerceOperation.round_id == previous,
                    CommerceOperation.idempotency_key == key,
                ).with_for_update())
                if (prior and prior.action == "reset" and prior.outcome == "succeeded"
                        and prior.actor_id == actor and prior.round_id == previous and prior.idempotency_key == key):
                    return {**prior.result_json, "replayed": True}
                if current.round_id != previous:
                    raise PlatformError("ROUND_CHANGED", "请核对当前轮次。", 409, {"round_id": current.round_id})
                if prior:
                    raise _conflict()
                now, new_id = utc_now_naive(), str(uuid4())
                current.current_slot, current.ended_at = None, now
                await session.flush()
                session.add(CommerceRound(round_id=new_id, current_slot=1, created_at=now, reset_by=actor))
                await session.flush()
                await session.execute(sql_insert(CommerceInventory.__table__).from_select(
                    ["round_id", "sku_id", "on_hand", "locked", "reserved", "updated_at"],
                    select(literal(new_id), Sku.id, literal(999), literal(0), literal(0), literal(now))))
                receipt = {"previous_round_id": previous, "round_id": new_id, "server_time": _iso(now)}
                session.add(CommerceOperation(
                    operation_id=str(uuid4()), actor_id=actor, round_id=previous, action="reset",
                    idempotency_key=key, outcome="succeeded", result_json=receipt, created_at=now, updated_at=now))
                return {**receipt, "replayed": False}
        except (SQLAlchemyError, OSError, TimeoutError) as exc:
            raise _operation_error(exc) from None

    async def submit_claim(self, actor, action, claim_id, body, command):
        receipt = await self._resolve(actor, body.round_id, body.idempotency_key, command=command,
                                      claim_target=(action, claim_id, body))
        return self._submitted(receipt)

    async def submit(self, actor: str, ref: OperationRef, body: BaseModel, command: Command):
        key = getattr(body, "idempotency_key", None)
        if not isinstance(key, str):
            raise PlatformError("INVALID_INPUT", "原操作键无效。", 422)
        receipt = await self._resolve(actor, ref.round_id, key, ref=ref,
                                      fingerprint=intent_hash(ref, body), command=command)
        return self._submitted(receipt)

    @staticmethod
    def _submitted(receipt):
        if receipt["outcome"] == "closed":
            raise PlatformError("OPERATION_CLOSED", "原请求已关闭，迟到的提交不会执行。", 409)
        if receipt["outcome"] == "rejected":
            error = receipt["error"]
            raise PlatformError(error["code"], error["message"], 409,
                                {**error.get("details", {}), "operation": receipt["operation"]})
        if receipt["outcome"] != "succeeded":
            raise PlatformError("OPERATION_IN_PROGRESS", "原操作仍在处理。", 409)
        return {**receipt["order"], "operation": receipt["operation"]}

    async def _resolve(self, actor, round_id, key, *, ref=None, fingerprint=None, command=None, claim_target=None):
        if not 8 <= len(key) <= 128:
            raise PlatformError("INVALID_INPUT", "原操作键无效。", 422)
        try:
            async with self.sessions() as session, session.begin():
                await current_round(session, round_id)
                if claim_target:
                    action, claim_id, body = claim_target
                    # 售后路径只给出单笔编号。在轮次锁内解析所属订单，随后统一锁定并核对归属。
                    if action in _ADMIN:
                        await require_commerce_manager(session, self.settings, actor)
                    query = select(CommerceOrder.order_id).join(CommerceOrderLine).join(CommercePostsale).where(
                        CommerceOrder.round_id == round_id, CommercePostsale.postsale_id == claim_id)
                    if action not in _ADMIN:
                        query = query.where(CommerceOrder.owner_id == actor)
                    order_id = await session.scalar(query.with_for_update())
                    if not order_id:
                        raise _missing()
                    ref = OperationRef(round_id=round_id, action=action, order_id=order_id, postsale_id=claim_id)
                    fingerprint = intent_hash(ref, body)
                candidate = str(uuid4())
                if ref:
                    now = utc_now_naive()
                    statement = insert(CommerceOperation).values(
                        operation_id=candidate, actor_id=actor, idempotency_key=key,
                        **ref.model_dump(), request_hash=fingerprint, outcome="in_progress",
                        created_at=now, updated_at=now)
                    # 唯一索引让并发提交和关闭等待同一事务，不覆盖原请求内容。
                    await session.execute(statement.on_duplicate_key_update(operation_id=CommerceOperation.operation_id))
                query = select(CommerceOperation).where(
                    CommerceOperation.actor_id == actor, CommerceOperation.round_id == round_id,
                    CommerceOperation.idempotency_key == key)
                row = await session.scalar(query.with_for_update() if ref else query)
                if not row or row.action in {"reset", "expire"} or row.actor_id != actor:
                    raise _missing()
                # VARCHAR 比较可能忽略尾空格，数据库命中后仍要核对完整原键。
                if row.idempotency_key != key or row.round_id != round_id:
                    raise _conflict() if ref else _missing()
                first = ref is not None and row.operation_id == candidate and row.outcome == "in_progress"
                original = _original(row)
                if ref and (ref != original or (command and row.outcome != "closed" and row.request_hash != fingerprint)):
                    raise _conflict()
                await _authorize(session, self.settings, actor, original,
                                 result_order=row.order_id, result_claim=row.postsale_id, writing=first and command is not None)
                if not first and row.outcome == "in_progress" and ref is not None:
                    raise PlatformError("OPERATION_IN_PROGRESS", "原操作仍在处理，请稍后核对。", 409)
                if first:
                    if command is None:
                        row.outcome = "closed"
                    else:
                        await self._apply(session, row, command)
                    row.updated_at = utc_now_naive()
                    await session.flush()
                operation = {"action": row.action, "replayed": not first}
                receipt = {**original.model_dump(exclude_none=True), "outcome": row.outcome, "operation": operation}
                if row.outcome == "rejected":
                    receipt["error"] = row.result_json
                if row.outcome == "succeeded":
                    if not row.order_id:
                        raise _missing()
                    receipt["order_id"] = row.order_id
                    if row.postsale_id:
                        receipt["postsale_id"] = row.postsale_id
                        operation["postsale_id"] = row.postsale_id
            # 首次提交后读回中断仍可按原键找回结果。
            conflict = (receipt["outcome"] == "rejected" and original.order_id
                        and receipt["error"]["code"] in {"VERSION_CONFLICT", "ORDER_EXPIRED", "INVALID_ORDER_STATE"})
            if receipt["outcome"] == "succeeded" or conflict:
                is_admin = original.action in _ADMIN
                latest = await CommerceSandboxService(self.sessions, self.settings, is_admin).get_order_detail(
                    receipt["order_id"], actor, is_admin, "sandbox", round_id)
                if conflict:
                    error = receipt["error"]
                    receipt["error"] = {**error, "details": {**error.get("details", {}), "current_order": latest}}
                else:
                    receipt["order"] = latest
                async with self.sessions() as check, check.begin():
                    await current_round(check, round_id)
                    await _authorize(check, self.settings, actor, original, result_order=receipt["order_id"],
                                     result_claim=receipt.get("postsale_id"))
            return receipt
        except (SQLAlchemyError, OSError, TimeoutError) as exc:
            raise _operation_error(exc) from None

    async def _apply(self, session, row, command):
        try:
            async with session.begin_nested():
                try:
                    order_id, claim_id = await command(session, row)
                except PlatformError as exc:
                    if exc.code not in {"ORDER_EXPIRED", "CHECKOUT_CONFLICT"} or exc.status_code != 409:
                        raise
                    # 这两类拒绝只能在到期清算后、任何新交易写入前抛出。保留清算与原拒绝。
                    row.outcome = "rejected"
                    row.result_json = _rejection(exc)
                    return
                if (not order_id or (row.order_id and row.order_id != order_id)
                        or (row.action != "apply_postsale" and row.postsale_id != claim_id)
                        or (row.action == "apply_postsale" and not claim_id)):
                    raise _conflict()
                row.order_id, row.postsale_id = order_id, claim_id
                await session.flush()
                await _authorize(session, self.settings, row.actor_id, _original(row),
                                 result_order=order_id, result_claim=claim_id)
                row.outcome = "succeeded"
        except PlatformError as exc:
            if exc.status_code != 409 or exc.code not in _REJECTIONS:
                raise
            row.outcome = "rejected"
            row.result_json = _rejection(exc)


def _rejection(error: PlatformError):
    return {"code": error.code, "message": error.message, "details": error.public_details()}
