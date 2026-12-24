import asyncio
import hashlib
import secrets
import time
import uuid
from datetime import timedelta, timezone

from sqlalchemy import delete, func, select

from zhanggui.admin.audit import append_audit
from zhanggui.admin.authorization import ROLE_PERMISSIONS, role_access
from zhanggui.admin.models import AdminRoleBinding
from zhanggui.auth.models import AppAccount, AppAuthLock, AppLoginSession, AppLoginThrottle
from zhanggui.auth.security import hash_password, normalize_username, session_digest, verify_password
from zhanggui.core.errors import PlatformError
from zhanggui.storage.models import utc_now_naive


DUMMY_PASSWORD = hash_password("not-a-real-account-password")


def account_view(account, access):
    return {"id": account.id, "username": account.username, "display_name": account.display_name,
            "active": account.active, "must_change_password": account.must_change_password,
            "roles": access["roles"], "permissions": access["permissions"],
            "avatar_preset": account.avatar_preset, "avatar_url":
            f"/api/v1/auth/avatars/{account.id}?v={int(account.avatar_updated_at.timestamp())}" if account.avatar_object_key and account.avatar_updated_at else None}


async def account_lock(session):
    if await session.get(AppAuthLock, 1, with_for_update=True) is None:
        raise PlatformError("AUTHENTICATION_UNAVAILABLE", "账号迁移尚未准备，请联系维护者。", 503)


def audit_account(session, actor, action, account_id, summary):
    append_audit(session, actor=actor, action=action, target_type="app_account", target_id=account_id,
                 command_ref=uuid.uuid4().hex, request_hash=hashlib.sha256(action.encode()).hexdigest(), summary=summary)


class AuthService:
    def __init__(
        self,
        factory,
        *,
        cache=None,
        session_ttl_seconds: int = 24 * 3600,
        session_max_lifetime_seconds: int = 7 * 24 * 3600,
        session_cache_ttl_seconds: float = 300.0,
    ):
        self.factory = factory
        self.cache = cache
        self.session_ttl_seconds = max(300, int(session_ttl_seconds))
        self.session_max_lifetime_seconds = max(self.session_ttl_seconds, int(session_max_lifetime_seconds))
        self.session_cache_ttl_seconds = max(0.0, float(session_cache_ttl_seconds))

    async def invalidate_account_sessions(self, account_id: str) -> None:
        if self.cache is None or self.session_cache_ttl_seconds <= 0:
            return
        ttl = max(self.session_cache_ttl_seconds + 60.0, 360.0)
        await self.cache.set(f"auth:acct_invalidated:{account_id}", time.time(), ttl)

    async def login(self, username, password, address):
        invalid = PlatformError("LOGIN_INVALID", "账号或密码不正确，或账号暂不可用。", 401)
        try:
            username = normalize_username(username)
        except PlatformError:
            username = "!invalid"
        async with self.factory() as session, session.begin():
            await account_lock(session)
            now = utc_now_naive()
            bucket = hashlib.sha256(address.encode()).hexdigest()
            throttle = await session.get(AppLoginThrottle, bucket)
            if throttle is None:
                throttle = AppLoginThrottle(bucket=bucket, window_start=now, attempts=0)
                session.add(throttle)
            if now - throttle.window_start >= timedelta(minutes=1):
                throttle.window_start, throttle.attempts = now, 0
            if throttle.attempts >= 30:
                raise PlatformError("LOGIN_RATE_LIMITED", "登录请求较频繁，请稍后再试。", 429)
            throttle.attempts += 1
            await session.execute(delete(AppLoginThrottle).where(AppLoginThrottle.window_start < now - timedelta(days=1)))
            account = await session.scalar(select(AppAccount).where(AppAccount.username == username).with_for_update())
            matches = await asyncio.to_thread(verify_password, password, account.password_hash if account else DUMMY_PASSWORD)
            accepted = (account is not None and account.active and matches
                        and (account.locked_until is None or account.locked_until <= now))
            if not accepted:
                if account and account.active and (account.locked_until is None or account.locked_until <= now):
                    account.failed_attempts += 1
                    if account.failed_attempts >= 5:
                        account.locked_until = now + timedelta(minutes=15)
                        account.failed_attempts = 0
                result = None
            else:
                account.failed_attempts, account.locked_until = 0, None
                token = secrets.token_urlsafe(32)
                session.add(AppLoginSession(
                    token_digest=session_digest(token),
                    account_id=account.id,
                    created_at=now,
                    last_seen_at=now,
                    expires_at=now + timedelta(seconds=self.session_ttl_seconds),
                    absolute_expires_at=now + timedelta(seconds=self.session_max_lifetime_seconds),
                ))
                await session.execute(delete(AppLoginSession).where(AppLoginSession.expires_at <= now))
                audit_account(session, account.owner_id, "account.login", account.id, {})
                result = (token, account_view(account, await role_access(session, account.owner_id)))
        if result is None:
            raise invalid
        return result

    async def authenticate_session(self, token):
        if not isinstance(token, str) or len(token) != 43:
            raise PlatformError("APP_LOGIN_REQUIRED", "请登录掌柜智元后继续。", 401)
        digest = session_digest(token)
        cache_key = f"auth:session:{digest}"
        if self.cache is not None and self.session_cache_ttl_seconds > 0:
            hit, cached = await self.cache.get(cache_key)
            if hit and isinstance(cached, dict):
                now_ts = time.time()
                expires_at_ts = float(cached.get("expires_at_ts", 0))
                abs_expires_at_ts = float(cached.get("absolute_expires_at_ts", 0))
                account_id = cached.get("account_id")
                cached_at = float(cached.get("cached_at", 0))
                if expires_at_ts > now_ts and abs_expires_at_ts > now_ts and isinstance(account_id, str):
                    inv_hit, inv_ts = await self.cache.get(f"auth:acct_invalidated:{account_id}")
                    if inv_hit and isinstance(inv_ts, (int, float)) and inv_ts >= cached_at:
                        await self.cache.delete(cache_key)
                    else:
                        remaining = expires_at_ts - now_ts
                        candidate_ts = min(now_ts + self.session_ttl_seconds, abs_expires_at_ts)
                        needs_renewal = remaining < self.session_ttl_seconds / 2 and (candidate_ts - expires_at_ts) >= 60
                        if not needs_renewal and isinstance(cached.get("account"), dict):
                            return cached["account"], None
                else:
                    await self.cache.delete(cache_key)

        async with self.factory() as session:
            now = utc_now_naive()
            record = await session.get(AppLoginSession, digest)
            if record is None:
                raise PlatformError("APP_LOGIN_REQUIRED", "登录已失效，请重新登录。", 401)
            effective_abs_exp = record.absolute_expires_at or (record.created_at + timedelta(seconds=self.session_max_lifetime_seconds))
            if record.expires_at <= now or effective_abs_exp <= now:
                raise PlatformError("APP_LOGIN_REQUIRED", "登录已失效，请重新登录。", 401)
            account = await session.get(AppAccount, record.account_id)
            if account is None or not account.active:
                raise PlatformError("APP_LOGIN_REQUIRED", "登录已失效，请重新登录。", 401)
            renewed_max_age: int | None = None
            remaining_seconds = (record.expires_at - now).total_seconds()
            candidate_expires = min(now + timedelta(seconds=self.session_ttl_seconds), effective_abs_exp)
            if remaining_seconds < self.session_ttl_seconds / 2 and (candidate_expires - record.expires_at).total_seconds() >= 60:
                record.expires_at = candidate_expires
                record.last_seen_at = now
                if record.absolute_expires_at is None:
                    record.absolute_expires_at = effective_abs_exp
                await session.commit()
                renewed_max_age = max(60, int((candidate_expires - now).total_seconds()))
            account_data = {**account_view(account, await role_access(session, account.owner_id)), "owner_id": account.owner_id}
            effective_expires_ts = record.expires_at.replace(tzinfo=timezone.utc).timestamp()
            effective_abs_ts = effective_abs_exp.replace(tzinfo=timezone.utc).timestamp()

        if self.cache is not None and self.session_cache_ttl_seconds > 0:
            ttl = min(self.session_cache_ttl_seconds, max(0.0, effective_expires_ts - time.time()))
            if ttl >= 1.0:
                await self.cache.set(
                    cache_key,
                    {
                        "account_id": account_data["id"],
                        "account": account_data,
                        "expires_at_ts": effective_expires_ts,
                        "absolute_expires_at_ts": effective_abs_ts,
                        "cached_at": time.time(),
                    },
                    ttl,
                )
        return account_data, renewed_max_age

    async def authenticate(self, token):
        account, _ = await self.authenticate_session(token)
        return account

    async def logout(self, token):
        if isinstance(token, str) and len(token) == 43:
            digest = session_digest(token)
            async with self.factory() as session, session.begin():
                await session.execute(delete(AppLoginSession).where(AppLoginSession.token_digest == digest))
            if self.cache is not None:
                await self.cache.delete(f"auth:session:{digest}")

    async def change_password(self, account_id, old_password, new_password):
        encoded = await asyncio.to_thread(hash_password, new_password)
        async with self.factory() as session, session.begin():
            await account_lock(session)
            account = await session.get(AppAccount, account_id, with_for_update=True)
            if account is None or not account.active or not await asyncio.to_thread(verify_password, old_password, account.password_hash):
                raise PlatformError("PASSWORD_CHANGE_DENIED", "原密码不正确或账号不可用。", 403)
            if await asyncio.to_thread(verify_password, new_password, account.password_hash):
                raise PlatformError("PASSWORD_UNCHANGED", "新密码不能与原密码相同。", 422)
            account.password_hash, account.must_change_password = encoded, False
            account.failed_attempts, account.locked_until, account.updated_at = 0, None, utc_now_naive()
            await session.execute(delete(AppLoginSession).where(AppLoginSession.account_id == account.id))
            audit_account(session, account.owner_id, "account.password.changed", account.id, {})
        await self.invalidate_account_sessions(account_id)

    async def update_profile(self, account_id, display_name=None, avatar_preset=None):
        from zhanggui.auth.avatar_media import validate_preset
        async with self.factory() as session, session.begin():
            account = await session.get(AppAccount, account_id, with_for_update=True)
            if account is None or not account.active:
                raise PlatformError("APP_LOGIN_REQUIRED", "请重新登录应用。", 401)
            if display_name is not None:
                value = display_name.strip()
                if not value or len(value) > 80 or any(ord(char) < 32 or ord(char) == 127 for char in value):
                    raise PlatformError("PROFILE_INVALID", "显示名称长度或字符不符合要求。", 422)
                account.display_name = value
            if avatar_preset is not None:
                account.avatar_preset = validate_preset(avatar_preset)
                account.avatar_object_key = None
            account.avatar_updated_at = utc_now_naive()
            account.updated_at = utc_now_naive()
            result = account_view(account, await role_access(session, account.owner_id))
        await self.invalidate_account_sessions(account_id)
        return result

    async def save_avatar(self, account_id, settings, data: bytes, content_type: str):
        from zhanggui.auth.avatar_media import remove_avatar, write_avatar
        from zhanggui.catalog.media import transcode
        image_data, _, _ = transcode(data, content_type)
        key = f"avatars/{account_id}/{uuid.uuid4().hex}.webp"
        await asyncio.to_thread(write_avatar, settings, key, image_data)
        old_key = None
        async with self.factory() as session, session.begin():
            account = await session.get(AppAccount, account_id, with_for_update=True)
            if account is None or not account.active:
                await asyncio.to_thread(remove_avatar, settings, key)
                raise PlatformError("APP_LOGIN_REQUIRED", "请重新登录应用。", 401)
            old_key = account.avatar_object_key
            account.avatar_object_key, account.avatar_updated_at = key, utc_now_naive()
            result = account_view(account, await role_access(session, account.owner_id))
        await self.invalidate_account_sessions(account_id)
        if old_key:
            await asyncio.to_thread(remove_avatar, settings, old_key)
        return result

    async def avatar_key(self, account_id, viewer_id):
        async with self.factory() as session:
            viewer = await session.get(AppAccount, viewer_id)
            account = await session.get(AppAccount, account_id)
            if viewer is None or account is None or (viewer.id != account.id and viewer.owner_id != account.owner_id):
                raise PlatformError("RESOURCE_NOT_FOUND", "头像不存在。", 404)
            if not account.avatar_object_key:
                raise PlatformError("RESOURCE_NOT_FOUND", "该账号使用默认头像。", 404)
            return account.avatar_object_key

    async def remove_avatar(self, account_id, settings):
        from zhanggui.auth.avatar_media import remove_avatar
        async with self.factory() as session, session.begin():
            account = await session.get(AppAccount, account_id, with_for_update=True)
            if account is None:
                raise PlatformError("APP_LOGIN_REQUIRED", "请重新登录应用。", 401)
            key = account.avatar_object_key
            account.avatar_object_key, account.avatar_updated_at = None, utc_now_naive()
        await self.invalidate_account_sessions(account_id)
        if key:
            await asyncio.to_thread(remove_avatar, settings, key)

    async def require_super(self, session, actor_id):
        actor = await session.get(AppAccount, actor_id, with_for_update=True)
        if actor is None or not actor.active or actor.must_change_password:
            raise PlatformError("ADMIN_PERMISSION_REQUIRED", "当前账号不能维护用户。", 403)
        access = await role_access(session, actor.owner_id, lock=True)
        if "accounts.manage" not in access["permissions"]:
            raise PlatformError("ADMIN_PERMISSION_REQUIRED", "此操作仅允许超级管理员。", 403)
        return actor

    async def list_accounts(self, actor_id, offset):
        async with self.factory() as session:
            await self.require_super(session, actor_id)
            accounts = list(await session.scalars(select(AppAccount).order_by(AppAccount.created_at, AppAccount.id).offset(offset).limit(21)))
            items = [account_view(account, await role_access(session, account.owner_id)) for account in accounts[:20]]
            return {"items": items, "more": len(accounts) > 20}

    async def create(self, *, username, display_name, password, roles, actor_id=None, bootstrap=False, owner_id=None):
        username = normalize_username(username)
        encoded = await asyncio.to_thread(hash_password, password)
        async with self.factory() as session, session.begin():
            await account_lock(session)
            if bootstrap:
                if await session.scalar(select(func.count()).select_from(AppAccount)):
                    raise PlatformError("BOOTSTRAP_CLOSED", "已有账号，不能重复初始化。", 409)
                actor_owner = "maintenance:account-bootstrap"
                roles = ["super_admin"]
            else:
                actor_owner = (await self.require_super(session, actor_id)).owner_id
            if not bootstrap and (not roles or "super_admin" in roles):
                raise PlatformError("ACCOUNT_ROLE_RESTRICTED", "超管不能通过普通创建接口授予超级管理员。", 422)
            if await session.scalar(select(AppAccount.id).where(AppAccount.username == username)):
                raise PlatformError("ACCOUNT_EXISTS", "该账号已存在，请读取列表核对。", 409)
            identifier = uuid.uuid4().hex
            account = AppAccount(id=identifier, username=username, display_name=display_name,
                                 owner_id=owner_id or "account:" + identifier, password_hash=encoded,
                                 active=True, must_change_password=not bootstrap, failed_attempts=0)
            session.add(account)
            self.set_roles(session, account.owner_id, roles, actor_owner, [])
            audit_account(session, actor_owner, "account.created", identifier, {"roles": roles, "legacy_owner_bound": owner_id is not None})
            await session.flush()
            return {**account_view(account, await role_access(session, account.owner_id)), "version": current_version if "current_version" in locals() else 1}

    def set_roles(self, session, owner, roles, actor, existing):
        records = {record.role: record for record in existing}
        for role in set(roles) | set(records):
            record = records.get(role)
            if record is None:
                record = AdminRoleBinding(owner_id=owner, role=role, version=0, created_at=utc_now_naive())
                session.add(record)
            record.active, record.version = role in roles, record.version + 1
            record.granted_by, record.reason, record.updated_at = actor, "应用账号角色维护", utc_now_naive()

    async def update(self, actor_id, identifier, *, active=None, roles=None, expected_version=None, password=None):
        encoded = await asyncio.to_thread(hash_password, password) if password else None
        async with self.factory() as session, session.begin():
            await account_lock(session)
            actor = await self.require_super(session, actor_id)
            account = await session.get(AppAccount, identifier, with_for_update=True)
            if account is None:
                raise PlatformError("ACCOUNT_NOT_FOUND", "账号不存在。", 404)
            existing = list(await session.scalars(select(AdminRoleBinding).where(AdminRoleBinding.owner_id == account.owner_id).with_for_update()))
            current_version = max((record.version for record in existing), default=1)
            if expected_version is not None and expected_version != current_version:
                raise PlatformError("ACCOUNT_VERSION_CONFLICT", "账号角色版本已变化，请重新读取后再提交。", 409)
            removing_super = active is False or roles is not None and "super_admin" not in roles
            if account.active and any(record.role == "super_admin" and record.active for record in existing) and removing_super:
                count = await session.scalar(select(func.count()).select_from(AppAccount).join(
                    AdminRoleBinding, AdminRoleBinding.owner_id == AppAccount.owner_id).where(
                    AppAccount.active.is_(True), AdminRoleBinding.role == "super_admin", AdminRoleBinding.active.is_(True)))
                if count <= 1:
                    raise PlatformError("LAST_SUPER_ADMIN", "不能停用或降权最后一个有效超管。", 409)
            if active is not None:
                account.active = active
            if roles is not None:
                self.set_roles(session, account.owner_id, roles, actor.owner_id, existing)
            if encoded:
                account.password_hash, account.must_change_password = encoded, True
                account.failed_attempts, account.locked_until = 0, None
            account.updated_at = utc_now_naive()
            await session.execute(delete(AppLoginSession).where(AppLoginSession.account_id == identifier))
            audit_account(session, actor.owner_id, "account.updated", identifier,
                          {"active": account.active, "roles_changed": roles is not None, "password_reset": encoded is not None})
            await session.flush()
            result = account_view(account, await role_access(session, account.owner_id))
        await self.invalidate_account_sessions(identifier)
        return result
