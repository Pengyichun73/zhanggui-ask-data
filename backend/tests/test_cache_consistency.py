import asyncio
import fnmatch
import json

import pytest

from zhanggui.core.cache import CacheService, MemoryTTLCache


class RedisDouble:
    def __init__(self):
        self.values = {}
        self.available = True

    def ensure_available(self):
        if not self.available:
            raise ConnectionError("unavailable")

    async def get(self, key):
        self.ensure_available()
        return self.values.get(key)

    async def set(self, key, value, **options):
        self.ensure_available()
        self.values[key] = value

    async def unlink(self, *keys):
        self.ensure_available()
        removed = sum(key in self.values for key in keys)
        for key in keys:
            self.values.pop(key, None)
        return removed

    async def scan(self, *, cursor, match, count):
        self.ensure_available()
        return 0, [key for key in self.values if fnmatch.fnmatchcase(key, match)]

    async def aclose(self):
        return None


@pytest.mark.asyncio
@pytest.mark.parametrize("prefix_delete", [False, True])
async def test_invalidation_during_outage_cannot_resurrect_old_redis_values(prefix_delete):
    cache = CacheService()
    redis = RedisDouble()
    cache._redis = redis
    await cache.set("catalog:item", {"version": 1}, 120)
    redis.values["another-app:keep"] = "untouched"
    redis.available = False
    assert await cache.get("catalog:item") == (False, None)
    if prefix_delete:
        await cache.delete_prefix("catalog:")
    else:
        await cache.delete("catalog:item")
    await cache.set("catalog:item", {"version": 2}, 120)
    assert await cache.get("catalog:item") == (True, {"version": 2})
    redis.available = True
    cache._redis_disabled_until = 0
    assert await cache.get("catalog:item") == (False, None)
    assert redis.values == {"another-app:keep": "untouched"}
    await cache.set("catalog:item", {"version": 2}, 120)
    assert await cache.get("catalog:item") == (True, {"version": 2})
    await cache.close()


@pytest.mark.asyncio
async def test_singleflight_loads_only_once():
    cache = CacheService()
    calls = 0

    async def loader():
        nonlocal calls
        calls += 1
        await asyncio.sleep(0.01)
        return {"value": 7}

    results = await asyncio.gather(*(cache.get_or_set("shared", 60, loader) for index in range(8)))
    assert calls == 1
    assert all(result == {"value": 7} for result in results)


@pytest.mark.asyncio
async def test_inflight_loader_does_not_repopulate_invalidated_cache():
    cache = CacheService()
    entered, release = asyncio.Event(), asyncio.Event()

    async def loader():
        entered.set()
        await release.wait()
        return {"version": 1}

    task = asyncio.create_task(cache.get_or_set("catalog:item", 60, loader))
    await entered.wait()
    await cache.delete_prefix("catalog:")
    release.set()
    assert await task == {"version": 1}
    assert await cache.get("catalog:item") == (False, None)


@pytest.mark.asyncio
@pytest.mark.parametrize("prefix_delete", [False, True])
async def test_new_request_after_invalidation_does_not_join_old_loader(prefix_delete):
    cache = CacheService()
    entered, release = asyncio.Event(), asyncio.Event()

    async def old_loader():
        entered.set()
        await release.wait()
        return {"version": 1}

    async def new_loader():
        return {"version": 2}

    old_task = asyncio.create_task(cache.get_or_set("catalog:item", 60, old_loader))
    await entered.wait()
    if prefix_delete:
        await cache.delete_prefix("catalog:")
    else:
        await cache.delete("catalog:item")
    assert await cache.get_or_set("catalog:item", 60, new_loader) == {"version": 2}
    release.set()
    assert await old_task == {"version": 1}
    assert await cache.get("catalog:item") == (True, {"version": 2})


@pytest.mark.asyncio
async def test_loader_errors_release_all_waiters_and_allow_retry():
    cache = CacheService()

    async def broken():
        await asyncio.sleep(0.01)
        raise ValueError("loader_failed")

    results = await asyncio.gather(*(cache.get_or_set("shared", 60, broken) for index in range(3)), return_exceptions=True)
    assert all(isinstance(result, ValueError) for result in results)
    assert not cache._inflight

    async def healthy():
        return "ready"

    assert await cache.get_or_set("shared", 60, healthy) == "ready"


def test_memory_ttl_and_disabled_cache(monkeypatch):
    clock = [10.0]
    monkeypatch.setattr("zhanggui.core.cache.time.monotonic", lambda: clock[0])
    cache = MemoryTTLCache()
    cache.set("item", "value", 2)
    assert cache.get("item") == (True, "value")
    clock[0] = 13.0
    assert cache.get("item") == (False, None)


@pytest.mark.asyncio
async def test_redis_cold_hit_and_prefix_invalidation():
    cache = CacheService()
    cache._redis = RedisDouble()
    assert await cache.get("catalog:item") == (False, None)
    await cache.set("catalog:item", {"value": 3}, 60)
    assert json.loads(cache._redis.values["zg:cache:catalog:item"]) == {"value": 3}
    assert await cache.get("catalog:item") == (True, {"value": 3})
    assert await cache.delete_prefix("catalog:") == 1
    assert await cache.get("catalog:item") == (False, None)
