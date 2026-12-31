from sqlalchemy import select
from sqlalchemy.exc import SQLAlchemyError

from zhanggui.admin.models import AdminRoleBinding
from zhanggui.core.errors import PlatformError

ROLE_PERMISSIONS = {
    "super_admin": frozenset({"accounts.manage", "admin.access", "audit.read", "catalog.manage", "knowledge.manage", "express.read", "customers.read", "catalog.read", "ai.propose", "ai.confirm"}),
    "customer_user": frozenset(),
    "platform_admin": frozenset({"admin.access", "audit.read", "catalog.manage", "knowledge.manage", "express.read", "customers.read", "catalog.read", "ai.propose", "ai.confirm"}),
    "catalog_admin": frozenset({"admin.access", "catalog.manage", "catalog.read", "ai.propose", "ai.confirm"}),
    "knowledge_admin": frozenset({"admin.access", "knowledge.manage"}),
    "auditor": frozenset({"admin.access", "audit.read"}),
    "operations_reader": frozenset({"admin.access", "express.read", "customers.read", "catalog.read"}),
}


async def role_access(session, owner, *, lock=False):
    statement = select(AdminRoleBinding).where(AdminRoleBinding.owner_id == owner).order_by(AdminRoleBinding.role)
    records = list(await session.scalars(statement.with_for_update() if lock else statement))
    roles = sorted(record.role for record in records if record.active and record.role in ROLE_PERMISSIONS)
    permissions = sorted({permission for role in roles for permission in ROLE_PERMISSIONS[role]})
    return {"roles": roles, "permissions": permissions}


async def require_transaction_permission(session, settings, owner, permission):
    if not settings.admin_governance_enabled:
        return
    access = await role_access(session, owner, lock=True)
    if permission not in access["permissions"]:
        raise PlatformError("ADMIN_PERMISSION_REQUIRED", "当前身份未获此管理权限，请联系维护者。", 403)


async def require_commerce_manager(session, settings, owner, *, reset=False):
    if not settings.admin_governance_enabled:
        raise PlatformError("ADMIN_PERMISSION_REQUIRED", "后台履约权限不可用。", 403)
    access = await role_access(session, owner, lock=True)
    allowed = {"super_admin"} if reset else {"platform_admin", "super_admin"}
    if not allowed.intersection(access["roles"]):
        raise PlatformError("ADMIN_PERMISSION_REQUIRED", "当前账号无此沙箱管理权限。", 403)


async def request_access(request, owner):
    settings = request.app.state.settings
    if not settings.admin_governance_enabled:
        return {"enabled": False, "can_access_admin": False, "roles": [], "permissions": []}
    factory = request.app.state.session_factory
    if factory is None:
        raise PlatformError("ADMIN_GOVERNANCE_UNAVAILABLE", "管理权限库尚未准备。", 503)
    try:
        async with factory() as session:
            access = await role_access(session, owner)
    except SQLAlchemyError:
        raise PlatformError("ADMIN_GOVERNANCE_UNAVAILABLE", "管理权限暂不可读，请维护者检查连接与迁移。", 503) from None
    return {"enabled": True, "can_access_admin": "admin.access" in access["permissions"], **access}


async def management_allowed(request, owner, permission, legacy_allowed):
    if not request.app.state.settings.admin_governance_enabled:
        return legacy_allowed
    return permission in (await request_access(request, owner))["permissions"]
