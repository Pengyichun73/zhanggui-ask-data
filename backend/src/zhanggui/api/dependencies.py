from collections.abc import AsyncIterator

from fastapi import Request
from sqlalchemy.ext.asyncio import AsyncSession

from zhanggui.core.errors import PlatformError


def get_owner_id(request: Request) -> str:
    settings = request.app.state.settings
    if settings.environment == "local":
        return "local-user"
    raise PlatformError("AUTHENTICATION_UNAVAILABLE", "当前环境尚未配置身份认证。", 503)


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
