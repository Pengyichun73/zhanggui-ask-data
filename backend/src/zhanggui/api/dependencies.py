from collections.abc import AsyncIterator
import hashlib
import hmac
import re

from fastapi import Depends, Request
from sqlalchemy.ext.asyncio import AsyncSession

from zhanggui.core.errors import PlatformError
from zhanggui.core.performance import measurement


def get_owner_id(request: Request) -> str:
    with measurement("authorization_ms", step_id="http.identity"):
        return _resolve_owner(request)


def _resolve_owner(request: Request) -> str:
    settings = request.app.state.settings
    if settings.app_auth_enabled:
        account = getattr(request.state, "app_account", None)
        if account is None:
            raise PlatformError("APP_LOGIN_REQUIRED", "请先登录应用。", 401)
        return account["owner_id"]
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


async def require_commerce_scope(request: Request, owner: str, scope: str) -> bool:
    if scope == "mine":
        return False
    if scope != "all":
        raise PlatformError("INVALID_INPUT", "订单读取范围无效。", 422)
    # 仅授予全部沙箱订单的查阅范围，履约与重置在事务中另行核验角色。
    from zhanggui.admin.authorization import request_access

    access = await request_access(request, owner)
    if not access["enabled"] or "express.read" not in access["permissions"]:
        raise PlatformError("ADMIN_PERMISSION_REQUIRED", "当前身份无权查看全部沙箱订单。", 403)
    return True


async def get_database_session(request: Request) -> AsyncIterator[AsyncSession]:
    factory = request.app.state.session_factory
    if factory is None:
        raise PlatformError("DEPENDENCY_UNAVAILABLE", "请配置 PLATFORM_DATABASE_URL 并准备平台数据库。", 503)
    async with factory() as session:
        yield session


def require_admin_permission(permission: str):
    from zhanggui.admin.authorization import ROLE_PERMISSIONS, request_access

    if permission not in {item for permissions in ROLE_PERMISSIONS.values() for item in permissions}:
        raise ValueError("Unknown administrator permission")

    async def dependency(request: Request, owner: str = Depends(get_owner_id)) -> str:
        access = await request_access(request, owner)
        if not access["enabled"]:
            raise PlatformError("ADMIN_GOVERNANCE_DISABLED", "管理后台尚未开放。", 404)
        if permission not in access["permissions"]:
            raise PlatformError("ADMIN_PERMISSION_REQUIRED", "当前身份未获此管理权限，请联系维护者。", 403)
        return owner

    return dependency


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
