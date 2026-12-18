import hashlib
import secrets
import re
import uuid
from dataclasses import dataclass, field
from datetime import timedelta

from sqlalchemy import func, select, text
from sqlalchemy.exc import SQLAlchemyError

from zhanggui.core.errors import PlatformError
from zhanggui.mcp.authentication import OWNER_PATTERN, READ_SCOPES, credential_digest
from zhanggui.mcp.models import McpApiKey
from zhanggui.storage.models import utc_now_naive


def validate_owner(owner_id: str) -> None:
    if not isinstance(owner_id, str) or not OWNER_PATTERN.fullmatch(owner_id):
        raise PlatformError("MCP_OWNER_INVALID", "必须使用已验证的业务身份。", 422)


def validate_identifier(identifier: str) -> None:
    if not isinstance(identifier, str) or not re.fullmatch(r"[0-9a-f]{32}", identifier):
        raise PlatformError("MCP_CREDENTIAL_ID_INVALID", "凭据标识格式无效。", 422)


@dataclass(frozen=True, slots=True)
class IssuedCredential:
    id: str
    key: str = field(repr=False)


class CredentialService:
    def __init__(self, sessions):
        self.sessions = sessions

    async def list_keys(self, owner_id: str, *, limit: int = 20, before: str | None = None) -> dict:
        validate_owner(owner_id)
        if before is not None:
            validate_identifier(before)
        if self.sessions is None:
            raise PlatformError("DEPENDENCY_UNAVAILABLE", "平台数据库暂不可用。", 503)
        if type(limit) is not int or not 1 <= limit <= 100:
            raise PlatformError("MCP_ARGUMENTS_INVALID", "分页大小必须为1至100。", 422)
        statement = select(McpApiKey).where(McpApiKey.owner_id == owner_id)
        if before is not None:
            statement = statement.where(McpApiKey.id < before)
        try:
            async with self.sessions() as session:
                records = list((await session.scalars(statement.order_by(McpApiKey.id.desc()).limit(limit + 1))).all())
                now = utc_now_naive()
                items = [{"id": record.id, "label": record.label, "key_prefix": record.key_prefix,
                          "scopes": record.scopes, "created_at": record.created_at.isoformat(),
                          "expires_at": record.expires_at.isoformat(),
                          "revoked_at": record.revoked_at.isoformat() if record.revoked_at else None,
                          "last_used_at": record.last_used_at.isoformat() if record.last_used_at else None,
                          "active": record.revoked_at is None and record.expires_at > now}
                         for record in records[:limit]]
                return {"items": items, "next_cursor": records[limit - 1].id if len(records) > limit else None}
        except SQLAlchemyError:
            raise PlatformError("MCP_CREDENTIAL_STORAGE_UNAVAILABLE", "凭据存储暂不可用。", 503) from None

    async def issue(self, owner_id: str, label: str, scopes: list[str], *, valid_days: int = 30) -> IssuedCredential:
        validate_owner(owner_id)
        if (not isinstance(label, str) or not label.strip() or len(label) > 80
            or any(ord(character) < 32 or ord(character) == 127 for character in label)):
            raise PlatformError("MCP_LABEL_INVALID", "凭据名称必须为不含控制字符的1至80字文本。", 422)
        if (not isinstance(scopes, list) or not scopes
            or any(not isinstance(scope, str) or scope not in READ_SCOPES for scope in scopes)):
            raise PlatformError("MCP_SCOPE_INVALID", "仅允许首期已实现的只读权限。", 422)
        if type(valid_days) is not int or not 1 <= valid_days <= 90:
            raise PlatformError("MCP_EXPIRY_INVALID", "有效期必须为1至90天。", 422)
        if self.sessions is None:
            raise PlatformError("DEPENDENCY_UNAVAILABLE", "平台数据库暂不可用。", 503)
        lock = "zg_mcp:" + hashlib.sha256(owner_id.encode()).hexdigest()[:48]
        try:
            async with self.sessions.kw["bind"].connect() as connection:
                try:
                    acquired = await connection.scalar(text("SELECT GET_LOCK(:name, 5)"), {"name": lock})
                except BaseException:
                    await connection.invalidate()
                    raise
                if acquired != 1:
                    raise PlatformError("MCP_CREDENTIAL_BUSY", "凭据操作繁忙，请稍后重试。", 409)
                try:
                    async with self.sessions(bind=connection) as session:
                        now = utc_now_naive()
                        count = await session.scalar(select(func.count()).select_from(McpApiKey).where(
                            McpApiKey.owner_id == owner_id, McpApiKey.revoked_at.is_(None), McpApiKey.expires_at > now))
                        if count >= 3:
                            raise PlatformError("MCP_KEY_LIMIT", "最多保留3把有效凭据，请先撤销旧凭据。", 409)
                        token = "zg_mcp_" + secrets.token_urlsafe(32)
                        identifier = uuid.uuid4().hex
                        session.add(McpApiKey(id=identifier, owner_id=owner_id, label=label.strip(),
                            key_prefix=token[:16], key_digest=credential_digest(token), scopes=sorted(set(scopes)),
                            created_at=now, expires_at=now + timedelta(days=valid_days)))
                        await session.commit()
                        await connection.commit()
                    return IssuedCredential(identifier, token)
                except BaseException:
                    await connection.rollback()
                    raise
                finally:
                    try:
                        await connection.execute(text("SELECT RELEASE_LOCK(:name)"), {"name": lock})
                        await connection.commit()
                    except BaseException:
                        await connection.invalidate()
                        raise
        except SQLAlchemyError:
            raise PlatformError("MCP_CREDENTIAL_STORAGE_UNAVAILABLE", "凭据存储暂不可用。", 503) from None

    async def revoke(self, owner_id: str, credential_id: str) -> None:
        validate_owner(owner_id)
        validate_identifier(credential_id)
        if self.sessions is None:
            raise PlatformError("DEPENDENCY_UNAVAILABLE", "平台数据库暂不可用。", 503)
        try:
            async with self.sessions() as session:
                record = await session.scalar(select(McpApiKey).where(
                    McpApiKey.id == credential_id, McpApiKey.owner_id == owner_id).with_for_update())
                if record is None:
                    raise PlatformError("MCP_KEY_NOT_FOUND", "未找到本人凭据。", 404)
                if record.revoked_at is None:
                    record.revoked_at = utc_now_naive()
                await session.commit()
        except SQLAlchemyError:
            raise PlatformError("MCP_CREDENTIAL_STORAGE_UNAVAILABLE", "凭据存储暂不可用。", 503) from None
