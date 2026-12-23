import hashlib
import hmac
import ipaddress
from datetime import timedelta

from sqlalchemy import delete, text
from sqlalchemy.exc import SQLAlchemyError

from zhanggui.catalog.models import RequirementRateLimit
from zhanggui.core.errors import PlatformError
from zhanggui.storage.models import utc_now_naive


async def consume_requirement_quota(request, address):
    settings = request.app.state.settings
    secret = settings.trusted_gateway_secret or settings.platform_database_url
    if secret is None:
        raise PlatformError("CATALOG_RATE_LIMIT_UNAVAILABLE", "需求解析保护暂不可用，请稍后重试。", 503)
    try:
        normalized = str(ipaddress.ip_address(address))
    except ValueError:
        raise PlatformError("CATALOG_RATE_LIMIT_UNAVAILABLE", "无法确认请求来源，请稍后重试。", 503) from None
    digest = hmac.new(secret.get_secret_value().encode(), normalized.encode(), hashlib.sha256).hexdigest()
    now = utc_now_naive()
    minute = now.strftime("%Y%m%d%H%M")
    day = now.strftime("%Y%m%d")
    expires = now + timedelta(days=2)
    buckets = ((f"minute:{minute}:{digest}", 3), (f"day:{day}:{digest}", 10))
    factory = request.app.state.session_factory
    if factory is None:
        raise PlatformError("CATALOG_RATE_LIMIT_UNAVAILABLE", "需求解析保护暂不可用，请稍后重试。", 503)
    try:
        limited = False
        async with factory() as session, session.begin():
            for bucket, limit in buckets:
                await session.execute(text("""
                    INSERT INTO catalog_requirement_rate_limits (bucket, attempts, expires_at)
                    VALUES (:bucket, 1, :expires_at)
                    ON DUPLICATE KEY UPDATE attempts = attempts + 1, expires_at = VALUES(expires_at)
                """), {"bucket": bucket, "expires_at": expires})
                attempts = await session.scalar(text(
                    "SELECT attempts FROM catalog_requirement_rate_limits WHERE bucket = :bucket FOR UPDATE"),
                    {"bucket": bucket})
                if attempts > limit:
                    limited = True
            await session.execute(delete(RequirementRateLimit).where(RequirementRateLimit.expires_at <= now))
        if limited:
            raise PlatformError("CATALOG_REQUIREMENT_RATE_LIMITED", "需求解析次数较多，请稍后再试。", 429)
    except PlatformError:
        raise
    except SQLAlchemyError:
        raise PlatformError("CATALOG_RATE_LIMIT_UNAVAILABLE", "需求解析保护暂不可用，请稍后重试。", 503) from None
