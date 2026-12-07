from collections.abc import AsyncIterator
import hashlib
import hmac
import re

from fastapi import Request
from sqlalchemy.ext.asyncio import AsyncSession

from zhanggui.core.errors import PlatformError
from zhanggui.core.performance import measurement


def get_owner_id(request: Request) -> str:
    with measurement("authorization_ms", step_id="http.identity"):
        return _resolve_owner(request)


def _resolve_owner(request: Request) -> str:
    settings = request.app.state.settings
    if settings.environment == "local":
        return "local-user"
    secret = settings.trusted_gateway_secret
    expected = secret.get_secret_value() if secret else ""
    supplied = request.headers.get("x-zhanggui-gateway-key", "")
    subject = request.headers.get("x-zhanggui-subject", "")
    if len(expected) < 32:
        raise PlatformError("AUTHENTICATION_UNAVAILABLE", "身份认证暂时不可用，请联系管理员。", 503)
    if not supplied or not subject:
        raise PlatformError("AUTHENTICATION_REQUIRED", "请先登录后访问。", 401)
    if not hmac.compare_digest(supplied.encode(), expected.encode()) or not re.fullmatch(r"[A-Za-z0-9._:-]{1,200}", subject):
        raise PlatformError("AUTHENTICATION_INVALID", "身份认证无效，请重新登录。", 403)
    return "access:" + hashlib.sha256(subject.encode("utf-8")).hexdigest()[:48]


async def get_database_session(request: Request) -> AsyncIterator[AsyncSession]:
    factory = request.app.state.session_factory
    if factory is None:
        raise PlatformError("DEPENDENCY_UNAVAILABLE", "请配置 PLATFORM_DATABASE_URL 并准备平台数据库。", 503)
    async with factory() as session:
        yield session


def _analytics_factory(request: Request, name: str):
    factories = getattr(request.app.state, "analytics_session_factories", {})
    factory = factories.get(name)
    if factory is None:
        raise PlatformError(
            "DEPENDENCY_UNAVAILABLE",
            f"请配置 {name.upper()} 库连接后重试。",
            503,
        )
    return factory


async def get_meta_session(request: Request) -> AsyncIterator[AsyncSession]:
    """语义层元数据库（表/列/指标定义）。"""
    async with _analytics_factory(request, "meta")() as session:
        yield session


async def get_dw_session(request: Request) -> AsyncIterator[AsyncSession]:
    """数仓只读会话；执行前需经 readonly_sql 校验。"""
    async with _analytics_factory(request, "dw")() as session:
        yield session
