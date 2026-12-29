from __future__ import annotations

import json
import logging
from typing import Any, Literal

from fastapi import APIRouter, Depends, Request, Response
from pydantic import BaseModel, ConfigDict, Field
from sqlalchemy import delete, select

from zhanggui.api.dependencies import get_owner_id
from zhanggui.core.errors import PlatformError
from zhanggui.orchestration.autocomplete import AutocompleteService
from zhanggui.storage.models import (
    PlatformRun,
    PlatformRunFeedback,
    PlatformRunSuggestion,
    PlatformWorkspaceTelemetry,
    utc_now_naive,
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
            select(PlatformRun).where(PlatformRun.id == run_id, PlatformRun.owner_id == owner_id)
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
        run = await session.scalar(
            select(PlatformRun.id).where(PlatformRun.id == run_id, PlatformRun.owner_id == owner_id)
        )
        if run is None:
            raise PlatformError("RESOURCE_NOT_FOUND", "未找到该任务记录。", 404)
        record = await session.scalar(
            select(PlatformRunSuggestion).where(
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


@router.get("/workspace/search")
async def workspace_global_search(
    request: Request,
    q: str = "",
    limit: int = 5,
    owner_id: str = Depends(get_owner_id),
) -> dict[str, Any]:
    import hashlib
    from sqlalchemy import text as sa_text

    keyword = q.strip()[:80]
    safe_limit = max(1, min(limit, 10))
    if not keyword:
        return {"query": "", "products": [], "documents": [], "sessions": []}

    cache = getattr(request.app.state, "cache", None)
    digest = hashlib.sha256(f"{owner_id}:{keyword}:{safe_limit}".encode()).hexdigest()[:24]

    async def compute() -> dict[str, Any]:
        factory = _session_factory(request)
        pattern = f"%{keyword}%"
        async with factory() as session:
            prod_rows = (await session.execute(sa_text("""
                SELECT s.id AS sku_id, p.name, p.brand, s.model_code, c.name AS category_name
                FROM catalog_skus s
                JOIN catalog_products p ON p.id = s.product_id
                JOIN catalog_categories c ON c.id = p.category_id
                WHERE p.name LIKE :kw OR p.brand LIKE :kw OR s.model_code LIKE :kw OR p.description LIKE :kw
                ORDER BY s.catalog_version DESC, s.id ASC
                LIMIT :lim
            """), {"kw": pattern, "lim": safe_limit})).mappings().all()

            doc_rows = (await session.execute(sa_text("""
                SELECT id, title, status
                FROM knowledge_documents
                WHERE published_revision_id IS NOT NULL
                  AND (title LIKE :kw OR id LIKE :kw)
                ORDER BY updated_at DESC
                LIMIT :lim
            """), {"kw": pattern, "lim": safe_limit})).mappings().all()

            sess_rows = (await session.execute(sa_text("""
                SELECT id, title, updated_at
                FROM platform_sessions
                WHERE owner_id = :owner AND deleted_at IS NULL AND title LIKE :kw
                ORDER BY pinned DESC, updated_at DESC
                LIMIT :lim
            """), {"owner": owner_id, "kw": pattern, "lim": safe_limit})).mappings().all()

        return {
            "query": keyword,
            "products": [
                {
                    "sku_id": r["sku_id"],
                    "title": r["name"],
                    "subtitle": f"{r['brand']} · {r['model_code']} · {r['category_name']}",
                    "route": f"/catalog/products/{r['sku_id']}",
                }
                for r in prod_rows
            ],
            "documents": [
                {
                    "document_id": r["id"],
                    "title": r["title"],
                    "subtitle": "已发布知识文档",
                    "route": f"/knowledge/documents/{r['id']}",
                }
                for r in doc_rows
            ],
            "sessions": [
                {
                    "session_id": r["id"],
                    "title": r["title"],
                    "subtitle": r["updated_at"].isoformat() if r["updated_at"] else "",
                    "route": f"/workspace?session={r['id']}",
                }
                for r in sess_rows
            ],
        }

    if cache is not None:
        return await cache.get_or_set(f"workspace:search:{digest}", 30, compute)
    return await compute()
