import asyncio
import argparse
import re
from pathlib import Path

from sqlalchemy import text

from zhanggui.core.config import PROJECT_ROOT, load_settings
from zhanggui.core.database import create_database_engine
from zhanggui.core.errors import PlatformError


MIGRATIONS = ("0001_platform_core.sql", "0006_service_checkpoints.sql", "0007_knowledge_ingestion.sql", "0008_unified_service.sql", "0009_catalog.sql", "0010_catalog_management.sql", "0011_knowledge_governance_and_figures.sql", "0012_admin_governance_and_ai_mutations.sql", "0012_mcp_audit_logs.sql", "0013_mcp_api_keys.sql", "0014_application_auth.sql", "0015_remove_sensitive_catalog_products.sql", "0016_catalog_requirement_rate_limits.sql", "0017_account_avatar.sql", "0018_auth_session_persistence.sql", "0019_catalog_evidence_preview.sql", "0019_external_mcp_servers.sql", "0019_workspace_intelligence.sql", "0020_external_mcp_audit_logs.sql", "0023_platform_commerce.sql", "0024_commerce_dictionary.sql", "0025_knowledge_visibility.sql")


async def existing_audit_trigger(connection, statement):
    match = re.fullmatch(r"\s*CREATE TRIGGER (admin_audit_no_(?:update|delete)) BEFORE (UPDATE|DELETE) ON admin_audit_logs FOR EACH ROW\s+(.+?)\s*", statement, flags=re.DOTALL)
    if not match:
        return False
    record = (await connection.execute(text("SELECT EVENT_MANIPULATION, EVENT_OBJECT_TABLE, ACTION_TIMING, ACTION_STATEMENT FROM information_schema.TRIGGERS WHERE TRIGGER_SCHEMA = DATABASE() AND TRIGGER_NAME = :name"), {"name": match[1]})).mappings().first()
    if record is None:
        return False
    if (record["EVENT_MANIPULATION"] != match[2] or record["EVENT_OBJECT_TABLE"] != "admin_audit_logs"
            or record["ACTION_TIMING"] != "BEFORE" or " ".join(record["ACTION_STATEMENT"].split()) != " ".join(match[3].split())):
        raise PlatformError("MIGRATION_TRIGGER_CONFLICT", "既有审计保护触发器不符合迁移定义，请维护者核对。", 409)
    return True


async def main(only: str | None = None) -> None:
    if only is not None and only not in MIGRATIONS:
        raise PlatformError("INVALID_MIGRATION", "只允许执行已登记的迁移脚本。", 422)
    engine = create_database_engine(load_settings())
    if engine is None:
        raise PlatformError("DEPENDENCY_UNAVAILABLE", "平台迁移需要 PLATFORM_DATABASE_URL。", 503)
    names = (only,) if only is not None else MIGRATIONS
    if only == "0025_knowledge_visibility.sql":
        names = ("0019_catalog_evidence_preview.sql", only)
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
                            if name == "0012_admin_governance_and_ai_mutations.sql" and await existing_audit_trigger(connection, statement):
                                continue
                            await connection.exec_driver_sql(statement)
                    await connection.commit()
                    print(f"Applied additive platform schema: {name}", flush=True)
            except BaseException:
                await connection.rollback()
                raise
            finally:
                await connection.execute(text("SELECT RELEASE_LOCK('zhanggui_platform_migration')"))
                await connection.commit()
    finally:
        await engine.dispose()


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description="Explicit additive platform migration")
    parser.add_argument("--only", choices=MIGRATIONS)
    asyncio.run(main(parser.parse_args().only))
