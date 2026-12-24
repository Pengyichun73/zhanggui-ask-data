import asyncio
from datetime import datetime, timezone
import json
import uuid

from redis.asyncio import Redis

from zhanggui.core.cache import CacheService
from zhanggui.core.config import load_settings


async def main():
    settings = load_settings()
    prefix = "zg:acceptance:" + uuid.uuid4().hex + ":"
    report = {"schema_version": "backend-cache-acceptance.v1", "observed_at": datetime.now(timezone.utc).isoformat(),
              "scope": "real_redis_isolated_client_disconnect_and_recovery", "namespace": prefix,
              "business_cache_modified": False, "server_stopped": False, "checks": []}
    control = Redis.from_url(settings.redis_url.get_secret_value(), decode_responses=True,
                             socket_connect_timeout=3, socket_timeout=3)
    cache = CacheService(backend="redis", redis_url=settings.redis_url.get_secret_value(), key_prefix=prefix)

    def check(identifier, condition):
        report["checks"].append({"id": identifier, "status": "passed" if condition else "failed"})
        if not condition:
            raise AssertionError(identifier)

    async def unavailable_connection(*args, **kwargs):
        raise ConnectionError("acceptance isolated client disconnect")

    pool = cache._redis.connection_pool
    original_get_connection = pool.get_connection
    try:
        check("redis.ping", await control.ping())
        await control.set(prefix + "outside:keep", "unchanged", ex=120)
        cache._prefix = prefix + "cache:"
        await cache.set("item", {"version": 1}, 120)
        check("redis.cold_write_read", await cache.get("item") == (True, {"version": 1}))
        check("redis.real_storage", json.loads(await control.get(cache._full_key("item"))) == {"version": 1})
        await pool.disconnect()
        pool.get_connection = unavailable_connection
        check("redis.isolated_outage", await cache.get("item") == (False, None))
        check("cache.memory_fallback", cache.active_backend == "memory")
        await cache.delete("item")
        await cache.set("item", {"version": 2}, 120)
        check("cache.fallback_updated", await cache.get("item") == (True, {"version": 2}))
        check("redis.old_value_present_before_recovery", json.loads(await control.get(cache._full_key("item"))) == {"version": 1})
        pool.get_connection = original_get_connection
        cache._redis_disabled_until = 0
        check("cache.no_stale_after_recovery", await cache.get("item") == (False, None))
        check("cache.namespace_isolation", await control.get(prefix + "outside:keep") == "unchanged")
        await cache.set("item", {"version": 2}, 120)
        check("cache.recovered_write_read", await cache.get("item") == (True, {"version": 2}))
        await cache.delete_prefix("")
        check("cache.invalidation", await cache.get("item") == (False, None))
    except Exception as error:
        report["error_type"] = type(error).__name__
    finally:
        pool.get_connection = original_get_connection
        await cache.close()
        keys = [key async for key in control.scan_iter(match=prefix + "*")]
        if keys:
            await control.unlink(*keys)
        report["temporary_keys_cleaned"] = not any([key async for key in control.scan_iter(match=prefix + "*")])
        await control.aclose()
    report["status"] = "passed" if not report.get("error_type") and report["temporary_keys_cleaned"] else "failed"
    print("BACKEND_CACHE_ACCEPTANCE=" + json.dumps(report, ensure_ascii=False))


if __name__ == "__main__":
    asyncio.run(main())
