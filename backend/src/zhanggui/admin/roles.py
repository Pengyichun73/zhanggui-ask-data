import argparse
import asyncio
import re

from sqlalchemy import select, text
from sqlalchemy.exc import SQLAlchemyError
from sqlalchemy.ext.asyncio import AsyncSession

from zhanggui.admin.audit import append_audit
from zhanggui.admin.authorization import ROLE_PERMISSIONS, role_access
from zhanggui.admin.models import AdminAuditLog, AdminRoleBinding
from zhanggui.core.config import load_settings
from zhanggui.core.database import create_database_engine
from zhanggui.core.errors import PlatformError
from zhanggui.storage.models import utc_now_naive
from zhanggui.unified.contracts import check_idempotency, request_hash


async def set_role(arguments):
    if (not re.fullmatch(r"local-user|access:[a-f0-9]{48}|account:[a-f0-9]{32}", arguments.owner)
            or not re.fullmatch(r"maintenance:[A-Za-z0-9._-]{1,80}", arguments.actor)
            or not re.fullmatch(r"[A-Za-z0-9_-]{1,128}", arguments.command_id)
            or arguments.expected_version < 0 or not 1 <= len(arguments.reason.strip()) <= 255):
        raise PlatformError("ADMIN_ROLE_INPUT_INVALID", "身份、版本、命令编号或维护理由无效。", 422)
    engine = create_database_engine(load_settings())
    if engine is None:
        raise PlatformError("DEPENDENCY_UNAVAILABLE", "角色维护需要平台数据库。", 503)
    digest = request_hash("admin.role.set", {"owner": arguments.owner, "role": arguments.role,
        "active": not arguments.revoke, "expected_version": arguments.expected_version, "reason": arguments.reason.strip()})
    try:
        async with engine.connect() as connection:
            if await connection.scalar(text("SELECT GET_LOCK('zhanggui_admin_roles', 15)")) != 1:
                raise PlatformError("ADMIN_ROLE_BUSY", "角色维护锁暂不可用，请稍后用原命令核对。", 409)
            await connection.commit()
            try:
                async with AsyncSession(bind=connection, expire_on_commit=False) as session, session.begin():
                    prior = await session.scalar(select(AdminAuditLog).where(AdminAuditLog.actor_owner_id == arguments.actor,
                        AdminAuditLog.command_ref == arguments.command_id, AdminAuditLog.action == "admin.role.set"))
                    if prior:
                        check_idempotency(prior.request_hash, digest)
                        return {"recorded": True, "version": prior.summary_json["version"], "replayed": True}
                    await role_access(session, arguments.owner, lock=True)
                    record = await session.get(AdminRoleBinding, (arguments.owner, arguments.role))
                    if (record.version if record else 0) != arguments.expected_version:
                        raise PlatformError("ADMIN_ROLE_VERSION_CONFLICT", "角色版本已变化，请维护者读取当前记录后核对。", 409)
                    now = utc_now_naive()
                    if record is None:
                        record = AdminRoleBinding(owner_id=arguments.owner, role=arguments.role, version=0, created_at=now)
                        session.add(record)
                    record.version += 1
                    record.active, record.granted_by = not arguments.revoke, arguments.actor
                    record.reason, record.updated_at = arguments.reason.strip(), now
                    append_audit(session, actor=arguments.actor, action="admin.role.set", target_type="admin_role_binding",
                        target_id=arguments.owner + ":" + arguments.role, command_ref=arguments.command_id, request_hash=digest,
                        summary={"role": arguments.role, "active": record.active, "version": record.version})
                    result = {"recorded": True, "version": record.version, "replayed": False}
                return result
            finally:
                await connection.execute(text("SELECT RELEASE_LOCK('zhanggui_admin_roles')"))
                await connection.commit()
    finally:
        await engine.dispose()


def main():
    parser = argparse.ArgumentParser(description="Explicit, audited platform role maintenance; never run at application startup")
    parser.add_argument("--owner", required=True)
    parser.add_argument("--role", required=True, choices=ROLE_PERMISSIONS)
    parser.add_argument("--actor", required=True)
    parser.add_argument("--reason", required=True)
    parser.add_argument("--command-id", required=True)
    parser.add_argument("--expected-version", required=True, type=int)
    parser.add_argument("--revoke", action="store_true")
    try:
        print(asyncio.run(set_role(parser.parse_args())))
    except PlatformError as error:
        raise SystemExit(error.message) from None
    except SQLAlchemyError:
        raise SystemExit("角色维护数据库操作未确认，请检查迁移、连接和权限，并用原命令编号核对。") from None


if __name__ == "__main__":
    main()
