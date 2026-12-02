from sqlalchemy.ext.asyncio import AsyncEngine, async_sessionmaker, create_async_engine

from zhanggui.core.config import Settings


def _create_engine(
    database_dsn: str | None,
    *,
    pool_size: int,
    max_overflow: int,
    pool_timeout: float,
) -> AsyncEngine | None:
    if not database_dsn:
        return None
    if not database_dsn.startswith("mysql+asyncmy://"):
        raise ValueError("Database URLs must use the mysql+asyncmy driver")
    return create_async_engine(
        database_dsn,
        pool_pre_ping=True,
        pool_recycle=1800,
        pool_size=pool_size,
        max_overflow=max_overflow,
        pool_timeout=pool_timeout,
    )


def create_database_engine(settings: Settings) -> AsyncEngine | None:
    return _create_engine(
        settings.database_dsn,
        pool_size=settings.database_pool_size,
        max_overflow=settings.database_max_overflow,
        pool_timeout=settings.database_pool_timeout_seconds,
    )


def create_analytics_engines(settings: Settings) -> dict[str, AsyncEngine]:
    """按库分别建引擎，读写隔离：meta 承载语义层，dw 承载业务数据。"""
    engines: dict[str, AsyncEngine] = {}
    for name, dsn in (
        ("meta", settings.analytics_meta_dsn),
        ("dw", settings.analytics_dw_dsn),
    ):
        engine = _create_engine(
            dsn,
            pool_size=settings.analytics_pool_size,
            max_overflow=settings.analytics_max_overflow,
            pool_timeout=settings.database_pool_timeout_seconds,
        )
        if engine is not None:
            engines[name] = engine
    return engines


def create_customer_engine(settings: Settings) -> AsyncEngine | None:
    """客服交易域独立连接池，避免与平台/问数互相挤占。"""
    return _create_engine(
        settings.customer_dsn,
        pool_size=settings.customer_pool_size,
        max_overflow=settings.customer_max_overflow,
        pool_timeout=settings.database_pool_timeout_seconds,
    )


def create_session_factory(engine: AsyncEngine | None) -> async_sessionmaker | None:
    if engine is None:
        return None
    return async_sessionmaker(engine, expire_on_commit=False)
