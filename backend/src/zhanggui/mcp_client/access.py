from sqlalchemy import select

from zhanggui.admin.authorization import role_access
from zhanggui.auth.models import AppAccount
from zhanggui.core.errors import PlatformError


async def active_access(session, owner, *, management=False):
    account = await session.scalar(select(AppAccount).where(AppAccount.owner_id == owner))
    if account is None or not account.active:
        raise PlatformError('MCP_EXTERNAL_ROLE_DENIED', '账号不可用。', 403)
    access = await role_access(session, owner)
    if management and not {'super_admin', 'platform_admin'}.intersection(access['roles']):
        raise PlatformError('MCP_EXTERNAL_ROLE_DENIED', '当前账号无外接 MCP 管理权限。', 403)
    return access
