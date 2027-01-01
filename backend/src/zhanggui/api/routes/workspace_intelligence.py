from __future__ import annotations

import asyncio
import json
from datetime import datetime
import logging
import re
from typing import Any, Literal

from fastapi import APIRouter, Depends, Request, Response
from pydantic import BaseModel, ConfigDict, Field
from sqlalchemy import case, delete, func, or_, select

from zhanggui.admin.authorization import request_access
from zhanggui.api.dependencies import get_owner_id
from zhanggui.api.routes.admin_reading import _personal_read
from zhanggui.commerce.service import CommerceSandboxService
from zhanggui.catalog.models import Category, Product, Sku
from zhanggui.core.errors import PlatformError
from zhanggui.storage.repository import PlatformRepository
from zhanggui.orchestration.autocomplete import AutocompleteService
from zhanggui.storage.models import (
    PlatformRun,
    PlatformRunFeedback,
    PlatformRunSuggestion,
    PlatformWorkspaceTelemetry,
    utc_now_naive,
    visible_run,
)

logger = logging.getLogger(__name__)
router = APIRouter(tags=["workspace-intelligence"])

FeedbackReason = Literal["missing_citation", "inaccurate", "wrong_scope", "incomplete", "other"]
TelemetryEventType = Literal[
    "copy_answer",
    "click_followup",
    "accept_ghost_tab",
    "accept_typing_tab",
    "retry_run",
    "click_citation",
]


class _StrictPayload(BaseModel):
    model_config = ConfigDict(extra="forbid")


class RunFeedbackRequest(_StrictPayload):
    rating: Literal["up", "down"]
    reason_code: FeedbackReason | None = None
    comment: str | None = Field(default=None, max_length=500)


class TelemetryEventItem(_StrictPayload):
    event_type: TelemetryEventType
    session_id: str | None = Field(default=None, max_length=36)
    run_id: str | None = Field(default=None, max_length=36)
    payload: dict[str, Any] | None = None


class TelemetryBatchRequest(_StrictPayload):
    events: list[TelemetryEventItem] = Field(min_length=1, max_length=20)


class AutocompleteRequest(_StrictPayload):
    session_id: str | None = Field(default=None, max_length=36)
    last_run_id: str | None = Field(default=None, max_length=36)
    mode: Literal["auto", "knowledge", "analytics", "service"] = "auto"
    prefix: str = Field(min_length=1, max_length=200)


def _session_factory(request: Request):
    factory = getattr(request.app.state, "session_factory", None)
    if factory is None:
        raise PlatformError("DEPENDENCY_UNAVAILABLE", "请配置 PLATFORM_DATABASE_URL 并准备平台数据库。", 503)
    return factory


def _autocomplete_service(request: Request) -> AutocompleteService:
    svc = getattr(request.app.state, "autocomplete_service", None)
    if svc is None:
        settings = request.app.state.settings

        async def _default_l3_caller(mode: str, prefix: str) -> str:
            import httpx
            from zhanggui.core.prompts import render_prompt

            base_url = getattr(settings, "llm_base_url", None) or ""
            model = getattr(settings, "suggestion_model_name", None) or getattr(settings, "llm_model", None) or ""
            raw_key = getattr(settings, "llm_api_key", None)
            api_key = str(raw_key.get_secret_value()) if hasattr(raw_key, "get_secret_value") else str(raw_key or "")
            if not base_url or not model:
                return ""
            headers = {"Content-Type": "application/json"}
            if api_key:
                headers["Authorization"] = f"Bearer {api_key}"
            timeout_s = max(0.2, int(getattr(settings, "autocomplete_timeout_ms", 220) or 220) / 1000.0)
            async with httpx.AsyncClient(timeout=timeout_s) as client:
                resp = await client.post(
                    str(base_url).rstrip("/") + "/chat/completions",
                    headers=headers,
                    json={
                        "model": model,
                        "messages": [
                            {"role": "system", "content": render_prompt("workspace/typing_autocomplete_system", mode=mode)},
                            {"role": "user", "content": prefix},
                        ],
                        "max_tokens": 36,
                        "temperature": 0.1,
                    },
                )
                resp.raise_for_status()
                return str(resp.json()["choices"][0]["message"]["content"])

        svc = AutocompleteService(
            getattr(request.app.state, "session_factory", None),
            settings,
            llm_caller=_default_l3_caller,
        )
        request.app.state.autocomplete_service = svc
    return svc


@router.put("/runs/{run_id}/feedback")
async def upsert_run_feedback(
    run_id: str,
    payload: RunFeedbackRequest,
    request: Request,
    owner_id: str = Depends(get_owner_id),
) -> dict[str, Any]:
    factory = _session_factory(request)
    now = utc_now_naive()
    comment = payload.comment.strip() if isinstance(payload.comment, str) and payload.comment.strip() else None
    reason_code = payload.reason_code if payload.rating == "down" else None

    async with factory() as session, session.begin():
        run = await session.scalar(
            select(PlatformRun).where(PlatformRun.id == run_id, visible_run(owner_id))
        )
        if run is None:
            raise PlatformError("RESOURCE_NOT_FOUND", "未找到该任务记录。", 404)
        if run.status not in {"completed", "failed"}:
            raise PlatformError("RUN_NOT_TERMINAL", "仅允许对已完成的回答提交反馈。", 409)

        existing = await session.scalar(
            select(PlatformRunFeedback)
            .where(PlatformRunFeedback.run_id == run_id, PlatformRunFeedback.owner_id == owner_id)
            .with_for_update()
        )
        if existing is None:
            record = PlatformRunFeedback(
                run_id=run_id,
                session_id=run.session_id,
                owner_id=owner_id,
                rating=payload.rating,
                reason_code=reason_code,
                comment=comment,
                capability_id=run.capability_id,
                created_at=now,
                updated_at=now,
            )
            session.add(record)
        else:
            existing.rating = payload.rating
            existing.reason_code = reason_code
            existing.comment = comment
            existing.updated_at = now
            record = existing

    logger.info(
        "workspace.feedback.saved",
        extra={"run_id": run_id, "feedback_rating": payload.rating, "reason_code": reason_code},
    )
    return {
        "run_id": record.run_id,
        "session_id": record.session_id,
        "rating": record.rating,
        "reason_code": record.reason_code,
        "comment": record.comment,
        "updated_at": record.updated_at.isoformat(),
    }


@router.delete("/runs/{run_id}/feedback", status_code=204)
async def delete_run_feedback(
    run_id: str,
    request: Request,
    owner_id: str = Depends(get_owner_id),
) -> Response:
    factory = _session_factory(request)
    async with factory() as session, session.begin():
        if not await session.scalar(select(PlatformRun.id).where(PlatformRun.id == run_id, visible_run(owner_id))):
            raise PlatformError("RESOURCE_NOT_FOUND", "未找到该任务记录。", 404)
        await session.execute(
            delete(PlatformRunFeedback).where(
                PlatformRunFeedback.run_id == run_id,
                PlatformRunFeedback.owner_id == owner_id,
            )
        )
    return Response(status_code=204)


@router.get("/runs/{run_id}/suggestions")
async def get_run_suggestions(
    run_id: str,
    request: Request,
    owner_id: str = Depends(get_owner_id),
) -> dict[str, Any]:
    factory = _session_factory(request)
    async with factory() as session:
        run = await session.scalar(select(PlatformRun).where(PlatformRun.id == run_id, visible_run(owner_id)))
        if run is None:
            raise PlatformError("RESOURCE_NOT_FOUND", "未找到该任务记录。", 404)
        await PlatformRepository._check_result(session, run)
        if run.status != "completed" or not (run.result_json or {}).get("blocks"):
            return {"run_id": run_id, "status": "empty", "ghost_prompt": None, "follow_ups": []}
        record = await session.scalar(
            select(PlatformRunSuggestion).where(
                PlatformRunSuggestion.session_id == run.session_id,
                PlatformRunSuggestion.run_id == run_id,
                PlatformRunSuggestion.owner_id == owner_id,
            )
        )
    if record is None:
        return {"run_id": run_id, "status": "empty", "ghost_prompt": None, "follow_ups": []}
    return {
        "run_id": record.run_id,
        "status": record.status,
        "ghost_prompt": record.ghost_prompt,
        "follow_ups": record.follow_ups_json or [],
        "latency_ms": record.latency_ms,
    }


@router.post("/workspace/telemetry", status_code=202)
async def record_workspace_telemetry(
    payload: TelemetryBatchRequest,
    request: Request,
    owner_id: str = Depends(get_owner_id),
) -> dict[str, Any]:
    factory = _session_factory(request)
    now = utc_now_naive()
    rows: list[PlatformWorkspaceTelemetry] = []
    for item in payload.events:
        if item.payload is not None and len(json.dumps(item.payload, ensure_ascii=False).encode("utf-8")) > 2048:
            raise PlatformError("PAYLOAD_TOO_LARGE", "单条遥测数据不能超过 2KB。", 422)
        rows.append(
            PlatformWorkspaceTelemetry(
                owner_id=owner_id,
                session_id=item.session_id,
                run_id=item.run_id,
                event_type=item.event_type,
                payload_json=item.payload,
                created_at=now,
            )
        )
    async with factory() as session, session.begin():
        session.add_all(rows)
    return {"accepted": len(rows)}


@router.post("/workspace/autocomplete")
async def workspace_autocomplete(
    payload: AutocompleteRequest,
    request: Request,
    owner_id: str = Depends(get_owner_id),
) -> dict[str, Any]:
    service = _autocomplete_service(request)
    return await service.complete(
        owner_id,
        prefix=payload.prefix,
        mode=payload.mode,
        session_id=payload.session_id,
        last_run_id=payload.last_run_id,
        is_disconnected=request.is_disconnected,
    )


SearchGroup = Literal["products", "documents", "sessions", "runs", "orders", "actions"]
_SEARCH_GROUPS = ("products", "documents", "sessions", "runs", "orders", "actions")
_NAVIGATION = (
    ("/workspace", "AI 工作台", None),
    ("/catalog", "商品目录", None),
    ("/catalog/compare", "规格对比", None),
    ("/catalog/selection", "选型清单", None),
    ("/tasks", "任务记录", None),
    ("/knowledge/library", "可用资料", None),
    ("/mcp", "MCP 接入", None),
    ("/orders", "我的订单", None),
    ("/account", "个人资料", None),
    ("/catalog/manage", "商品管理", "catalog.manage"),
    ("/admin/knowledge", "已发布资料", "knowledge.manage"),
    ("/admin/knowledge/uploads", "上传与处理记录", "knowledge.manage"),
    ("/admin/express", "快递关联台账", "express.read"),
    ("/admin/users", "业务客户", "customers.read"),
    ("/admin/products", "商品主数据", "catalog.read"),
    ("/admin", "权限与审计", "admin.access"),
    ("/admin/accounts", "账号与角色", "accounts.manage"),
    ("/admin/proposals", "AI 商品提案", "ai.propose"),
)


async def _search_actions(request: Request, owner: str, keyword: str, limit: int):
    matches = [entry for entry in _NAVIGATION if keyword.casefold() in entry[1].casefold()]
    permissions = set()
    partial = False
    if any(permission for _, _, permission in matches):
        try:
            permissions.update((await request_access(request, owner))["permissions"])
        except PlatformError as error:
            if error.status_code == 401:
                raise
            partial = True
    settings = request.app.state.settings
    if not settings.catalog_management_enabled:
        permissions.discard("catalog.manage")
    if not settings.knowledge_uploads_enabled:
        permissions.discard("knowledge.manage")
    if not settings.catalog_management_enabled or not settings.admin_ai_mutations_enabled:
        permissions.discard("ai.propose")
    items = [{"route": route, "title": title} for route, title, permission in matches
             if permission is None or permission in permissions]
    return items[:limit], "partial" if partial else "ok"


async def _search_orders(request: Request, owner: str, keyword: str, limit: int):
    labels = {"sandbox": "当前沙箱", "archive": "历史归档", "real": "真实订单"}

    async def bounded(read, *, platform: bool):
        try:
            async with asyncio.timeout(8):
                page = await read
                candidates = []
                for row in page["items"]:
                    source, order_id = row["source"], row["order_id"]
                    if (source not in (("sandbox", "archive") if platform else ("real",))
                            or not re.fullmatch(r"[A-Za-z0-9_-]{1,50}", order_id)):
                        raise ValueError
                    created = row["create_time"]
                    stamp = datetime.fromisoformat(created).timestamp() if created is not None else float("-inf")
                    target = {"source": source, "order_id": order_id, "title": order_id,
                              "subtitle": labels[source] + " · " + (row["order_status"] or "状态未知")}
                    if source == "sandbox":
                        if row["round_id"] != page["round_id"] or not re.fullmatch(r"[A-Za-z0-9_-]{1,36}", row["round_id"]):
                            raise ValueError
                        target["round_id"] = row["round_id"]
                    candidates.append((stamp, target))
                return candidates
        except PlatformError as exc:
            if exc.status_code == 401:
                raise
        except Exception:
            logger.warning("workspace.search.orders.unavailable")
        return None

    platform, real = await asyncio.gather(
        bounded(CommerceSandboxService(getattr(request.app.state, "session_factory", None)).list_orders(
            owner, False, None, limit, None, None, None, keyword=keyword), platform=True),
        bounded(_personal_read(request, owner, None, None, limit, keyword=keyword), platform=False),
    )
    if platform is None and real is None:
        return [], {"status": "unavailable", "code": "ORDERS_UNAVAILABLE"}
    status = {"status": "ok"}
    if platform is None or real is None:
        status = {"status": "partial", "code": (
            "COMMERCE_UNAVAILABLE" if platform is None else "PERSONAL_ORDERS_UNAVAILABLE")}
    rows = [*(platform or []), *(real or [])]
    rows.sort(key=lambda pair: pair[1]["order_id"], reverse=True)
    rows.sort(key=lambda pair: pair[1]["source"])
    rows.sort(key=lambda pair: (pair[1]["order_id"] == keyword, pair[0]), reverse=True)
    return [target for _, target in rows[:limit]], status


async def _search_group(request: Request, owner: str, group: str, keyword: str, limit: int):
    if group == "actions":
        return await _search_actions(request, owner, keyword, limit)
    if group == "sessions":
        page = await request.app.state.repository.list_sessions(owner, limit, None, q=keyword)
        return [{"session_id": item["session_id"], "title": item["title"], "mode": item["mode"],
                 "subtitle": item["updated_at"]} for item in page["items"]], "ok"
    if group == "products":
        relevance = case(
            (func.lower(Sku.id) == keyword.lower(), 0),
            (func.lower(Sku.model_code) == keyword.lower(), 1),
            (func.lower(Product.name) == keyword.lower(), 2),
            (Sku.model_code.istartswith(keyword, autoescape=True), 3),
            (Product.name.istartswith(keyword, autoescape=True), 4),
            (func.lower(Product.brand) == keyword.lower(), 5),
            (Sku.model_code.icontains(keyword, autoescape=True), 6),
            (Product.name.icontains(keyword, autoescape=True), 7),
            (Product.brand.icontains(keyword, autoescape=True), 8),
            else_=9,
        )
        statement = (
            select(Sku.id, Product.name, Product.brand, Sku.model_code, Category.name.label("category"))
            .join(Product, Product.id == Sku.product_id)
            .join(Category, Category.id == Product.category_id)
            .where(or_(func.lower(Sku.id) == keyword.lower(), *(field.icontains(keyword, autoescape=True)
                         for field in (Product.name, Product.brand, Sku.model_code, Product.description))))
            .order_by(relevance, Sku.catalog_version.desc(), Sku.id).limit(limit)
        )
        async with _session_factory(request)() as session:
            rows = (await session.execute(statement)).all()
        return [{"sku_id": row.id, "title": row.name,
                 "subtitle": f"{row.brand} · {row.model_code} · {row.category}"} for row in rows], "ok"
    if group == "orders":
        return await _search_orders(request, owner, keyword, limit)
    if group == "documents":
        from zhanggui.api.routes.knowledge import documents
        page = await documents(request, limit=limit, offset=0, status="published", owner_id=owner, q=keyword, view="user")
        return [{"document_id": item["id"], "revision_id": item["revision_id"],
                 "title": item["title"], "subtitle": "已发布资料"} for item in page["items"]], "ok"
    if group == "runs":
        page = await request.app.state.repository.list_runs(owner, limit, None, q=keyword)
        return [dict(item, subtitle=item["created_at"]) for item in page["items"]], "ok"
    return [], "unavailable"


@router.get("/workspace/search")
async def workspace_global_search(
    request: Request,
    response: Response,
    q: str = "",
    limit: int = 5,
    group: SearchGroup | None = None,
    owner_id: str = Depends(get_owner_id),
) -> dict[str, Any]:
    keyword = q.strip()[:80]
    safe_limit = max(1, min(limit, 10))
    response.headers["Cache-Control"] = "private, no-store"
    statuses: dict[str, dict[str, str]] = {}
    result: dict[str, Any] = {"query": keyword, "group_status": statuses}

    async def load(name: str):
        items, status = [], "ok"
        if keyword:
            try:
                if name == "orders":
                    # 两个订单来源各有独立时限，保留已经返回的一侧。
                    items, status = await _search_group(request, owner_id, name, keyword, safe_limit)
                else:
                    async with asyncio.timeout(8):
                        items, status = await _search_group(request, owner_id, name, keyword, safe_limit)
            except PlatformError as error:
                if error.status_code == 401:
                    raise
                status = "unavailable"
            except Exception:
                logger.warning("workspace.search.unavailable", extra={"group": name})
                status = "unavailable"
        return name, items, status

    names = (group,) if group else _SEARCH_GROUPS
    for name, items, status in await asyncio.gather(*(load(name) for name in names)):
        result[name] = items
        statuses[name] = status if isinstance(status, dict) else {"status": status}
    if all(entry["status"] == "unavailable" for entry in statuses.values()):
        response.status_code = 503
        result["error"] = {"code": "DEPENDENCY_UNAVAILABLE", "message": "搜索服务暂不可用。"}
    return result
