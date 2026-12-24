from __future__ import annotations

import asyncio
from collections import OrderedDict
from collections.abc import Awaitable, Callable
import json
import logging
import time
from typing import Any, TypeVar


logger = logging.getLogger(__name__)
T = TypeVar("T")


class MemoryTTLCache:
    def __init__(self, *, max_entries: int = 1024):
        self._max_entries = max(32, max_entries)
        self._store: OrderedDict[str, tuple[float, Any]] = OrderedDict()

    def get(self, key: str) -> tuple[bool, Any]:
        entry = self._store.get(key)
        if entry is None:
            return False, None
        expires_at, value = entry
        if time.monotonic() >= expires_at:
            self._store.pop(key, None)
            return False, None
        self._store.move_to_end(key)
        return True, value

    def set(self, key: str, value: Any, ttl_seconds: float) -> None:
        if ttl_seconds <= 0:
            return
        self._store[key] = (time.monotonic() + ttl_seconds, value)
        self._store.move_to_end(key)
        while len(self._store) > self._max_entries:
            self._store.popitem(last=False)

    def delete(self, key: str) -> None:
        self._store.pop(key, None)

    def delete_prefix(self, prefix: str) -> int:
        keys = [item for item in self._store if item.startswith(prefix)]
        for key in keys:
            self._store.pop(key, None)
        return len(keys)

    def clear(self) -> None:
        self._store.clear()


class CacheService:
    """Unified async cache with Redis backend, automatic local LRU+TTL fallback, and singleflight."""

    def __init__(
        self,
        *,
        enabled: bool = True,
        backend: str = "memory",
        redis_url: str | None = None,
        max_entries: int = 1024,
        key_prefix: str = "zg:cache:",
    ):
        self.enabled = enabled
        self.backend = backend
        self._prefix = key_prefix
        self._memory = MemoryTTLCache(max_entries=max_entries)
        self._inflight: dict[str, asyncio.Future[Any]] = {}
        self._redis: Any = None
        self._redis_disabled_until: float = 0.0
        self._redis_needs_reset = False
        self._redis_reset_lock = asyncio.Lock()
        self._generation = 0
        if enabled and backend == "redis" and redis_url:
            try:
                from redis.asyncio import Redis  # type: ignore[import-not-found]

                self._redis = Redis.from_url(
                    redis_url,
                    encoding="utf-8",
                    decode_responses=True,
                    socket_connect_timeout=1.5,
                    socket_timeout=1.5,
                    retry_on_timeout=False,
                    health_check_interval=30,
                )
            except Exception as error:
                logger.warning("cache.redis_init_fallback", extra={"error_type": type(error).__name__})
                self._redis = None

    @property
    def active_backend(self) -> str:
        if not self.enabled:
            return "disabled"
        if self._redis is not None and time.monotonic() >= self._redis_disabled_until:
            return "redis"
        return "memory"

    def _full_key(self, key: str) -> str:
        return f"{self._prefix}{key}"

    def _mark_redis_degraded(self, error: Exception) -> None:
        self._redis_disabled_until = time.monotonic() + 30.0
        self._redis_needs_reset = True
        logger.warning("cache.redis_degraded", extra={"error_type": type(error).__name__})

    async def _clear_redis_prefix(self, prefix: str) -> int:
        removed = 0
        cursor: int | str = 0
        while True:
            cursor, keys = await self._redis.scan(cursor=cursor, match=f"{self._full_key(prefix)}*", count=100)
            if keys:
                removed += int(await self._redis.unlink(*keys))
            if cursor == 0 or cursor == "0":
                return removed

    async def _prepare_redis(self) -> bool:
        if self._redis is None or time.monotonic() < self._redis_disabled_until:
            return False
        try:
            async with self._redis_reset_lock:
                if self._redis_needs_reset:
                    await self._clear_redis_prefix("")
                    self._redis_needs_reset = False
                    self._memory.clear()
            return True
        except Exception as error:
            self._mark_redis_degraded(error)
            return False

    async def get(self, key: str) -> tuple[bool, Any]:
        if not self.enabled:
            return False, None
        if await self._prepare_redis():
            try:
                raw = await self._redis.get(self._full_key(key))
                if raw is not None:
                    return True, json.loads(raw)
                return False, None
            except Exception as error:
                self._mark_redis_degraded(error)
        return self._memory.get(key)

    async def set(self, key: str, value: Any, ttl_seconds: float) -> None:
        if not self.enabled or ttl_seconds <= 0:
            return
        if await self._prepare_redis():
            try:
                serialized = json.dumps(value, ensure_ascii=False, default=str)
                await self._redis.set(self._full_key(key), serialized, ex=max(1, int(round(ttl_seconds))))
                self._memory.delete(key)
                return
            except Exception as error:
                self._mark_redis_degraded(error)
        self._memory.set(key, value, ttl_seconds)

    async def delete(self, key: str) -> None:
        self._generation += 1
        self._inflight.pop(key, None)
        self._memory.delete(key)
        if self._redis is not None:
            self._redis_needs_reset = self._redis_needs_reset or time.monotonic() < self._redis_disabled_until
        if await self._prepare_redis():
            try:
                await self._redis.unlink(self._full_key(key))
            except Exception as error:
                self._mark_redis_degraded(error)

    async def delete_prefix(self, prefix: str) -> int:
        self._generation += 1
        for key in list(self._inflight):
            if key.startswith(prefix):
                self._inflight.pop(key, None)
        removed = self._memory.delete_prefix(prefix)
        if self._redis is not None:
            self._redis_needs_reset = self._redis_needs_reset or time.monotonic() < self._redis_disabled_until
        if await self._prepare_redis():
            try:
                removed += await self._clear_redis_prefix(prefix)
            except Exception as error:
                self._mark_redis_degraded(error)
        logger.info("cache.invalidated", extra={"prefix": prefix, "removed": removed})
        return removed

    async def get_or_set(self, key: str, ttl_seconds: float, loader: Callable[[], Awaitable[T]]) -> T:
        if not self.enabled or ttl_seconds <= 0:
            return await loader()
        hit, cached = await self.get(key)
        if hit:
            logger.debug("cache.hit", extra={"cache_key": key, "backend": self.active_backend})
            return cached
        existing = self._inflight.get(key)
        if existing is not None:
            return await asyncio.shield(existing)
        loop = asyncio.get_running_loop()
        future: asyncio.Future[Any] = loop.create_future()
        future.add_done_callback(lambda completed: None if completed.cancelled() else completed.exception())
        self._inflight[key] = future
        generation = self._generation
        try:
            value = await loader()
            if generation == self._generation:
                await self.set(key, value, ttl_seconds)
            if not future.done():
                future.set_result(value)
            return value
        except BaseException as error:
            if not future.done():
                future.set_exception(error)
            raise
        finally:
            if self._inflight.get(key) is future:
                self._inflight.pop(key, None)

    async def close(self) -> None:
        self._memory.clear()
        if self._redis is not None:
            try:
                await self._redis.aclose()
            except Exception:
                pass
            self._redis = None


def create_cache_service(settings: Any) -> CacheService:
    redis_secret = getattr(settings, "redis_url", None)
    redis_url = redis_secret.get_secret_value().strip() if redis_secret is not None else None
    return CacheService(
        enabled=bool(getattr(settings, "cache_enabled", True)),
        backend=str(getattr(settings, "cache_backend", "memory")),
        redis_url=redis_url or None,
        max_entries=int(getattr(settings, "cache_max_entries", 1024)),
    )
