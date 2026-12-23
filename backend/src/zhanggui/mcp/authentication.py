import hashlib
import hmac
import re
from dataclasses import dataclass
from datetime import datetime

from sqlalchemy import select
from sqlalchemy.exc import SQLAlchemyError

from zhanggui.core.errors import PlatformError
from zhanggui.mcp.models import McpApiKey
from zhanggui.storage.models import utc_now_naive


READ_SCOPES = frozenset({
    "catalog.read",
    "platform.self.read",
    "ai.submit",
    "ai.result.read",
    "ai.knowledge.read",
    "ai.analytics.read",
    "ai.service.read",
    "knowledge.original.read",
    "knowledge.figure.read",
})
KEY_PATTERN = re.compile(r"zg_mcp_[A-Za-z0-9_-]{43}")
OWNER_PATTERN = re.compile(r"(?:access:[a-f0-9]{48}|account:[a-f0-9]{32}|local-user)")


@dataclass(frozen=True, slots=True)
class Principal:
    owner_id: str
    credential_id: str
    scopes: frozenset[str]
    expires_at: datetime
    auth_method: str = "personal_key"

    def require(self, scope: str) -> None:
        if scope not in READ_SCOPES or scope not in self.scopes:
            raise PlatformError("MCP_SCOPE_REQUIRED", "当前凭据未获此工具权限。", 403)


def credential_digest(token: str) -> str:
    return hashlib.sha256(token.encode("ascii")).hexdigest()


async def authenticate(authorization: str | None, sessions, *, enabled: bool) -> Principal:
    if not enabled:
        raise PlatformError("MCP_DISABLED", "MCP 接入尚未启用。", 404)
    invalid = PlatformError("MCP_CREDENTIAL_INVALID", "MCP 凭据无效、已到期或已撤销。", 401)
    if not isinstance(authorization, str) or len(authorization) > 128:
        raise invalid
    parts = authorization.split(" ")
    if len(parts) != 2 or parts[0].lower() != "bearer" or not KEY_PATTERN.fullmatch(parts[1]):
        raise invalid
    if sessions is None:
        raise PlatformError("MCP_AUTHENTICATION_UNAVAILABLE", "MCP 身份认证暂不可用。", 503)
    digest = credential_digest(parts[1])
    try:
        async with sessions() as session:
            record = await session.scalar(select(McpApiKey).where(McpApiKey.key_digest == digest))
            if (record is None or not hmac.compare_digest(record.key_digest, digest)
                or record.revoked_at is not None or record.expires_at <= utc_now_naive()
                or not OWNER_PATTERN.fullmatch(record.owner_id)
                or not isinstance(record.scopes, list) or not record.scopes
                or any(not isinstance(scope, str) or scope not in READ_SCOPES for scope in record.scopes)):
                raise invalid
            session_info = getattr(sessions, "kw", {}).get("info", {}) if hasattr(sessions, "kw") else {}
            if session_info.get("app_auth_enabled", False):
                from zhanggui.auth.models import AppAccount
                account = await session.scalar(select(AppAccount).where(AppAccount.owner_id == record.owner_id))
                if account is None or not account.active or account.must_change_password:
                    raise invalid
            return Principal(record.owner_id, record.id, frozenset(record.scopes), record.expires_at)
    except SQLAlchemyError:
        raise PlatformError("MCP_AUTHENTICATION_UNAVAILABLE", "MCP 身份认证暂不可用。", 503) from None
