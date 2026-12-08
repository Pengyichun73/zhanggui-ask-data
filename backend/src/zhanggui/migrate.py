import asyncio
from pathlib import Path

from sqlalchemy import text

from zhanggui.core.config import PROJECT_ROOT, load_settings
from zhanggui.core.database import create_database_engine
from zhanggui.core.errors import PlatformError


async def main() -> None:
    engine = create_database_engine(load_settings())
    if engine is None:
        raise PlatformError("DEPENDENCY_UNAVAILABLE", "平台迁移需要 PLATFORM_DATABASE_URL。", 503)
    names = ("0001_platform_core.sql", "0006_service_checkpoints.sql", "0007_knowledge_ingestion.sql", "0008_unified_service.sql", "0009_catalog.sql")
    try:
        async with engine.connect() as connection:
            acquired = await connection.scalar(text("SELECT GET_LOCK('zhanggui_platform_migration', 60)"))
            if acquired != 1:
                raise PlatformError("MIGRATION_BUSY", "平台迁移锁暂不可用。", 503)
            try:
                for name in names:
                    source = Path(PROJECT_ROOT / "backend/migrations" / name).read_text(encoding="utf-8")
                    for statement in source.split(";"):
                        if statement.strip():
                            await connection.exec_driver_sql(statement)
                    await connection.commit()
                    print(f"Applied additive platform schema: {name}", flush=True)
            finally:
                await connection.execute(text("SELECT RELEASE_LOCK('zhanggui_platform_migration')"))
                await connection.commit()
    finally:
        await engine.dispose()


if __name__ == "__main__":
    asyncio.run(main())
