from __future__ import annotations

import asyncio
import json
import logging
import re
import time
from collections.abc import Awaitable, Callable
from typing import Any

from sqlalchemy import select

from zhanggui.core.prompts import load_prompt
from zhanggui.storage.models import (
    PlatformRun,
    PlatformRunEvent,
    PlatformRunSuggestion,
    utc_now_naive,
)

logger = logging.getLogger(__name__)

LLMCaller = Callable[[str, str], Awaitable[str]]

_BOILERPLATE_PATTERNS = (
    "还有什么我可以帮您",
    "还有什么可以帮",
    "请问您还需要",
    "如需进一步帮助",
    "有任何问题请随时",
)

_SUGGESTION_CACHE: dict[tuple[str, str, tuple[str, ...]], tuple[float, str | None, list[str]]] = {}
_SUGGESTION_CACHE_TTL_SECONDS = 600.0
_SUGGESTION_CACHE_MAX_SIZE = 512


def _unwrap_secret(value: Any) -> str:
    if value is None:
        return ""
    if hasattr(value, "get_secret_value"):
        return str(value.get_secret_value() or "")
    return str(value)


def _system_prompt() -> str:
    return load_prompt("workspace/input_prefill_system")


def _strip_code_fences(text: str) -> str:
    cleaned = text.strip()
    if cleaned.startswith("```"):
        cleaned = re.sub(r"^```(?:json)?\s*", "", cleaned, flags=re.IGNORECASE)
        cleaned = re.sub(r"\s*```$", "", cleaned)
    return cleaned.strip()


def _clean_candidate(text: Any, user_query: str) -> str | None:
    if not isinstance(text, str):
        return None
    value = re.sub(r"\s+", " ", text).strip().strip("•-0123456789.、 ")
    if len(value) < 4 or len(value) > 40:
        return None
    if any(pat in value for pat in _BOILERPLATE_PATTERNS):
        return None
    norm_q = re.sub(r"\s+", "", user_query).lower()
    norm_v = re.sub(r"\s+", "", value).lower()
    if norm_q and (norm_v == norm_q or (len(norm_v) >= 6 and norm_v in norm_q)):
        return None
    return value


def parse_suggestions_payload(raw_text: str, user_query: str) -> tuple[str | None, list[str]]:
    if not raw_text or not isinstance(raw_text, str):
        return None, []
    cleaned = _strip_code_fences(raw_text)
    try:
        data = json.loads(cleaned)
    except Exception:
        match = re.search(r"\{[\s\S]*\}", cleaned)
        if not match:
            return None, []
        try:
            data = json.loads(match.group(0))
        except Exception:
            return None, []
    if not isinstance(data, dict):
        return None, []

    seen: set[str] = set()
    follow_ups: list[str] = []
    raw_list = data.get("follow_ups")
    if isinstance(raw_list, list):
        for item in raw_list:
            cand = _clean_candidate(item, user_query)
            if cand and cand not in seen:
                seen.add(cand)
                follow_ups.append(cand)
            if len(follow_ups) >= 3:
                break

    ghost = _clean_candidate(data.get("ghost_prompt"), user_query)
    if ghost is None and follow_ups:
        ghost = follow_ups[0]
    return ghost, follow_ups


def _extract_run_context(run: PlatformRun) -> tuple[str, str, list[str]]:
    user_query = str((run.input_json or {}).get("query") or "")
    result = run.result_json or {}
    blocks = result.get("blocks") if isinstance(result, dict) else []
    text_parts: list[str] = []
    entities: list[str] = []
    if isinstance(blocks, list):
        for block in blocks:
            if not isinstance(block, dict):
                continue
            btype = block.get("type")
            if btype == "text" and isinstance(block.get("text"), str):
                text_parts.append(block["text"])
            elif btype == "citation" and isinstance(block.get("citation"), dict):
                title = block["citation"].get("title")
                if isinstance(title, str) and title and title not in entities:
                    entities.append(title)
    excerpt = " ".join(text_parts).strip()[:350]
    return user_query, excerpt, entities[:5]


async def _default_llm_caller(settings: Any, system_prompt: str, user_prompt: str) -> str:
    import httpx

    endpoints: list[tuple[str, str, str]] = []
    primary_url = getattr(settings, "llm_base_url", None) or getattr(settings, "openai_base_url", None) or ""
    primary_key = _unwrap_secret(getattr(settings, "llm_api_key", None) or getattr(settings, "openai_api_key", None))
    primary_model = (
        getattr(settings, "suggestion_model_name", None)
        or getattr(settings, "llm_model", None)
        or getattr(settings, "openai_model", None)
        or ""
    )
    if primary_url and primary_model:
        endpoints.append((str(primary_url), primary_key, str(primary_model)))

    fb_url = getattr(settings, "llm_fallback_base_url", None) or ""
    fb_model = getattr(settings, "llm_fallback_model", None) or ""
    fb_key = _unwrap_secret(getattr(settings, "llm_fallback_api_key", None))
    if fb_url and fb_model:
        endpoints.append((str(fb_url), fb_key, str(fb_model)))

    if not endpoints:
        return ""

    timeout = max(12.0, float(getattr(settings, "suggestion_timeout_seconds", 15.0) or 15.0))
    last_exc: Exception | None = None
    for idx, (base_url, api_key, model) in enumerate(endpoints):
        url = base_url.rstrip("/") + "/chat/completions"
        headers = {"Content-Type": "application/json"}
        if api_key:
            headers["Authorization"] = f"Bearer {api_key}"
        payload = {
            "model": model,
            "messages": [
                {"role": "system", "content": system_prompt},
                {"role": "user", "content": user_prompt},
            ],
            "max_tokens": 140,
            "temperature": 0.2,
            **({"reasoning_effort": "none"} if idx == 0 else {}),
        }
        try:
            async with httpx.AsyncClient(timeout=timeout) as client:
                resp = await client.post(url, headers=headers, json=payload)
                resp.raise_for_status()
                body = resp.json()
                return str(body["choices"][0]["message"]["content"])
        except Exception as exc:
            last_exc = exc
            if idx + 1 < len(endpoints):
                logger.warning("workspace.suggestions.primary_failed_switching_fallback", extra={"error": str(exc)[:160]})
                continue
    if last_exc is not None:
        raise last_exc
    return ""


class SuggestionGenerator:
    def __init__(self, session_factory: Any, settings: Any, llm_caller: LLMCaller | None = None):
        self.session_factory = session_factory
        self.settings = settings
        self.llm_caller = llm_caller

    async def ensure_pending(self, run_id: str, session_id: str, owner_id: str) -> None:
        now = utc_now_naive()
        async with self.session_factory() as session, session.begin():
            existing = await session.scalar(
                select(PlatformRunSuggestion).where(PlatformRunSuggestion.run_id == run_id)
            )
            if existing is None:
                session.add(
                    PlatformRunSuggestion(
                        run_id=run_id,
                        session_id=session_id,
                        owner_id=owner_id,
                        status="pending",
                        ghost_prompt=None,
                        follow_ups_json=[],
                        created_at=now,
                        updated_at=now,
                    )
                )

    async def generate_for_run(self, run_id: str) -> PlatformRunSuggestion | None:
        started = time.perf_counter()
        timeout_seconds = max(12.0, float(getattr(self.settings, "suggestion_timeout_seconds", 15.0) or 15.0))
        model_name = (
            getattr(self.settings, "suggestion_model_name", None)
            or getattr(self.settings, "llm_model", None)
            or getattr(self.settings, "openai_model", None)
            or "default"
        )
        try:
            async with self.session_factory() as session:
                run = await session.scalar(select(PlatformRun).where(PlatformRun.id == run_id))
                if run is None or run.status != "completed":
                    return None
                session_id = run.session_id
                owner_id = run.owner_id
                mode = run.mode
                user_query, excerpt, entities = _extract_run_context(run)

            await self.ensure_pending(run_id, session_id, owner_id)

            norm_q = re.sub(r"\s+", " ", user_query.strip()).lower()[:180]
            cache_key = (str(mode or "auto"), norm_q, tuple(entities))
            now_mono = time.monotonic()
            cached = _SUGGESTION_CACHE.get(cache_key)
            if cached and cached[0] > now_mono:
                ghost, follow_ups = cached[1], list(cached[2])
            else:
                user_prompt = json.dumps(
                    {
                        "mode": mode,
                        "user_query": user_query[:240],
                        "answer_excerpt": excerpt,
                        "hit_entities": entities,
                    },
                    ensure_ascii=False,
                )
                caller = self.llm_caller or (lambda s, u: _default_llm_caller(self.settings, s, u))
                raw = await asyncio.wait_for(caller(_system_prompt(), user_prompt), timeout=timeout_seconds)
                ghost, follow_ups = parse_suggestions_payload(raw, user_query)
                if ghost or follow_ups:
                    if len(_SUGGESTION_CACHE) >= _SUGGESTION_CACHE_MAX_SIZE:
                        _SUGGESTION_CACHE.clear()
                    _SUGGESTION_CACHE[cache_key] = (now_mono + _SUGGESTION_CACHE_TTL_SECONDS, ghost, list(follow_ups))
            latency_ms = int((time.perf_counter() - started) * 1000)
            final_status = "ready" if (ghost or follow_ups) else "empty"

            now = utc_now_naive()
            async with self.session_factory() as session, session.begin():
                record = await session.scalar(
                    select(PlatformRunSuggestion).where(PlatformRunSuggestion.run_id == run_id)
                )
                if record is None:
                    record = PlatformRunSuggestion(
                        run_id=run_id,
                        session_id=session_id,
                        owner_id=owner_id,
                        created_at=now,
                    )
                    session.add(record)
                record.status = final_status
                record.ghost_prompt = ghost
                record.follow_ups_json = follow_ups
                record.model_name = model_name[:96]
                record.latency_ms = latency_ms
                record.updated_at = now

                if final_status == "ready":
                    run_row = await session.scalar(
                        select(PlatformRun).where(PlatformRun.id == run_id).with_for_update()
                    )
                    if run_row is not None:
                        run_row.last_event_sequence += 1
                        session.add(
                            PlatformRunEvent(
                                run_id=run_id,
                                sequence=run_row.last_event_sequence,
                                event_type="suggestions.ready",
                                step_id=None,
                                payload_json={"ghost_prompt": ghost, "follow_ups": follow_ups},
                                created_at=now,
                            )
                        )

            logger.info(
                "workspace.suggestions.generated",
                extra={"run_id": run_id, "status": final_status, "suggestion_latency_ms": latency_ms},
            )
            return record
        except Exception:
            latency_ms = int((time.perf_counter() - started) * 1000)
            logger.warning(
                "workspace.suggestions.degraded",
                extra={"run_id": run_id, "suggestion_latency_ms": latency_ms},
            )
            try:
                now = utc_now_naive()
                async with self.session_factory() as session, session.begin():
                    record = await session.scalar(
                        select(PlatformRunSuggestion).where(PlatformRunSuggestion.run_id == run_id)
                    )
                    if record is not None:
                        record.status = "empty"
                        record.ghost_prompt = None
                        record.follow_ups_json = []
                        record.latency_ms = latency_ms
                        record.updated_at = now
            except Exception:
                pass
            return None


def schedule_run_suggestions(
    session_factory: Any,
    settings: Any,
    run_id: str,
    *,
    llm_caller: LLMCaller | None = None,
) -> asyncio.Task | None:
    if not getattr(settings, "suggestions_enabled", True):
        return None
    generator = SuggestionGenerator(session_factory, settings, llm_caller=llm_caller)
    return asyncio.create_task(generator.generate_for_run(run_id))
