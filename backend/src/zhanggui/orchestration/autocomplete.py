from __future__ import annotations

import asyncio
import logging
import re
import time
from collections import deque
from collections.abc import Awaitable, Callable
from datetime import timedelta
from typing import Any

from sqlalchemy import select

from zhanggui.core.errors import PlatformError
from zhanggui.storage.models import PlatformRun, PlatformRunSuggestion, utc_now_naive, visible_run
from zhanggui.storage.repository import PlatformRepository

logger = logging.getLogger(__name__)

AutocompleteLLM = Callable[[str, str], Awaitable[str]]
DisconnectCheck = Callable[[], Awaitable[bool]]


class _OwnerRateLimiter:
    def __init__(self, max_requests: int = 30, window_seconds: float = 60.0):
        self.max_requests = max_requests
        self.window_seconds = window_seconds
        self._buckets: dict[str, deque[float]] = {}

    def allow(self, owner_id: str) -> bool:
        now = time.monotonic()
        bucket = self._buckets.setdefault(owner_id, deque())
        cutoff = now - self.window_seconds
        while bucket and bucket[0] < cutoff:
            bucket.popleft()
        if len(bucket) >= self.max_requests:
            return False
        bucket.append(now)
        return True


def _slice_suffix(candidate: str, prefix: str) -> str:
    cand = candidate.strip()
    pref = prefix
    if not cand or not pref:
        return ""
    if cand.lower().startswith(pref.lower()) and len(cand) > len(pref):
        return cand[len(pref):]
    return ""


def _clean_llm_completion(raw: str, prefix: str) -> str:
    text = raw.strip().strip('"').strip("'")
    if not text:
        return ""
    if text.lower().startswith(prefix.lower()):
        text = text[len(prefix):]
    text = text.splitlines()[0].strip()
    match = re.search(r"[。？！?!；;]", text)
    if match:
        text = text[: match.end()]
    if not text or len(text) > 32:
        return ""
    return text


class AutocompleteService:
    def __init__(
        self,
        session_factory: Any,
        settings: Any,
        *,
        llm_caller: AutocompleteLLM | None = None,
        rate_limit_per_minute: int = 30,
    ):
        self.session_factory = session_factory
        self.settings = settings
        self.llm_caller = llm_caller
        self._limiter = _OwnerRateLimiter(max_requests=rate_limit_per_minute, window_seconds=60.0)
        self._l3_cache: dict[tuple[str, str, str, str], tuple[float, str]] = {}

    async def complete(
        self,
        owner_id: str,
        *,
        prefix: str,
        mode: str = "auto",
        session_id: str | None = None,
        last_run_id: str | None = None,
        is_disconnected: DisconnectCheck | None = None,
    ) -> dict[str, Any]:
        started = time.perf_counter()
        if not prefix or not prefix.strip():
            return {"completion": "", "source": "none", "latency_ms": 0}
        if not self._limiter.allow(owner_id):
            return {"completion": "", "source": "none", "latency_ms": 0}

        # L1: Turn-boundary cache (<5ms)
        if last_run_id and session_id and self.session_factory is not None:
            try:
                async with self.session_factory() as session:
                    match = (await session.execute(
                        select(PlatformRunSuggestion, PlatformRun)
                        .join(PlatformRun, PlatformRun.id == PlatformRunSuggestion.run_id)
                        .where(
                            visible_run(owner_id),
                            PlatformRun.session_id == session_id,
                            PlatformRun.mode == mode,
                            PlatformRun.status == "completed",
                            PlatformRunSuggestion.session_id == session_id,
                            PlatformRunSuggestion.run_id == last_run_id,
                            PlatformRunSuggestion.owner_id == owner_id,
                        )
                    )).one_or_none()
                    row = None
                    if match is not None:
                        suggestion, run = match
                        await PlatformRepository._check_result(session, run)
                        if (run.result_json or {}).get("blocks"):
                            row = suggestion
                if row is not None and row.status == "ready":
                    candidates: list[str] = []
                    if row.ghost_prompt:
                        candidates.append(row.ghost_prompt)
                    if isinstance(row.follow_ups_json, list):
                        candidates.extend(str(item) for item in row.follow_ups_json if isinstance(item, str))
                    for cand in candidates:
                        suffix = _slice_suffix(cand, prefix)
                        if suffix:
                            latency_ms = int((time.perf_counter() - started) * 1000)
                            logger.info(
                                "workspace.autocomplete",
                                extra={"autocomplete_source": "turn_cache", "autocomplete_latency_ms": latency_ms},
                            )
                            return {"completion": suffix, "source": "turn_cache", "latency_ms": latency_ms}
            except Exception:
                pass

        # L2: Owner's recent 30-day query history prefix match (<15ms, strictly owner-isolated)
        if self.session_factory is not None:
            try:
                cutoff = utc_now_naive() - timedelta(days=30)
                async with self.session_factory() as session:
                    runs = list(
                        (
                            await session.scalars(
                                select(PlatformRun)
                                .where(
                                    visible_run(owner_id),
                                    PlatformRun.status == "completed",
                                    PlatformRun.created_at >= cutoff,
                                )
                                .order_by(PlatformRun.created_at.desc())
                                .limit(50)
                            )
                        ).all()
                    )
                    for run in runs:
                        q = (run.input_json or {}).get("query")
                        if not isinstance(q, str):
                            continue
                        suffix = _slice_suffix(q, prefix)
                        if suffix:
                            try:
                                await PlatformRepository._check_result(session, run)
                            except PlatformError:
                                continue
                            if not (run.result_json or {}).get("blocks"):
                                continue
                            latency_ms = int((time.perf_counter() - started) * 1000)
                            logger.info(
                                "workspace.autocomplete",
                                extra={"autocomplete_source": "prefix_trie", "autocomplete_latency_ms": latency_ms},
                            )
                            return {"completion": suffix[:32], "source": "prefix_trie", "latency_ms": latency_ms}
            except Exception:
                pass

        # L3: Ultra-fast LLM fallback (hard timeout 220ms, only when enabled and prefix >= 4 chars)
        llm_enabled = bool(getattr(self.settings, "autocomplete_llm_enabled", False))
        if not llm_enabled or len(prefix.strip()) < 4 or self.llm_caller is None:
            latency_ms = int((time.perf_counter() - started) * 1000)
            return {"completion": "", "source": "none", "latency_ms": latency_ms}

        if is_disconnected is not None and await is_disconnected():
            return {"completion": "", "source": "none", "latency_ms": int((time.perf_counter() - started) * 1000)}

        cache_key = (owner_id, mode, session_id or "", prefix.strip().lower())
        cached = self._l3_cache.get(cache_key)
        now_mono = time.monotonic()
        if cached and cached[0] > now_mono:
            latency_ms = int((time.perf_counter() - started) * 1000)
            return {"completion": cached[1], "source": "llm" if cached[1] else "none", "latency_ms": latency_ms}

        timeout_ms = int(getattr(self.settings, "autocomplete_timeout_ms", 220) or 220)
        try:
            raw = await asyncio.wait_for(self.llm_caller(mode, prefix), timeout=timeout_ms / 1000.0)
            if is_disconnected is not None and await is_disconnected():
                return {"completion": "", "source": "none", "latency_ms": int((time.perf_counter() - started) * 1000)}
            completion = _clean_llm_completion(raw, prefix)
            self._l3_cache[cache_key] = (now_mono + 60.0, completion)
            latency_ms = int((time.perf_counter() - started) * 1000)
            source = "llm" if completion else "none"
            logger.info(
                "workspace.autocomplete",
                extra={"autocomplete_source": source, "autocomplete_latency_ms": latency_ms},
            )
            return {"completion": completion, "source": source, "latency_ms": latency_ms}
        except Exception:
            latency_ms = int((time.perf_counter() - started) * 1000)
            return {"completion": "", "source": "none", "latency_ms": latency_ms}
