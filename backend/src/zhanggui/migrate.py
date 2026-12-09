import asyncio
import argparse
from pathlib import Path

from sqlalchemy import text

from zhanggui.core.config import PROJECT_ROOT, load_settings
from zhanggui.core.database import create_database_engine
from zhanggui.core.errors import PlatformError


MIGRATIONS = ("0001_platform_core.sql", "0006_service_checkpoints.sql", "0007_knowledge_ingestion.sql", "0008_unified_service.sql", "0009_catalog.sql", "0010_catalog_management.sql", "0011_knowledge_governance_and_figures.sql")


async def main(only: str | None = None) -> None:
    if only is not None and only not in MIGRATIONS:
        raise PlatformError("INVALID_MIGRATION", "只允许执行已登记的迁移脚本。", 422)
    engine = create_database_engine(load_settings())
    if engine is None:
        raise PlatformError("DEPENDENCY_UNAVAILABLE", "平台迁移需要 PLATFORM_DATABASE_URL。", 503)
    names = (only,) if only is not None else MIGRATIONS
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
    parser = argparse.ArgumentParser(description="Explicit additive platform migration")
    parser.add_argument("--only", choices=MIGRATIONS)
    asyncio.run(main(parser.parse_args().only))
