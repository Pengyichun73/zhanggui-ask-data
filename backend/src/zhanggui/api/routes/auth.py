from fastapi import APIRouter, Depends, File, Query, Request, Response, UploadFile
from pydantic import BaseModel, ConfigDict, Field, SecretStr, field_validator

from zhanggui.admin.authorization import ROLE_PERMISSIONS
from zhanggui.auth.middleware import COOKIE
from zhanggui.auth.service import AuthService
from zhanggui.core.errors import PlatformError


router = APIRouter(tags=["application-accounts"])


class LoginInput(BaseModel):
    model_config = ConfigDict(extra="forbid")
    username: str = Field(min_length=1, max_length=64)
    password: SecretStr = Field(max_length=128)


class PasswordInput(BaseModel):
    model_config = ConfigDict(extra="forbid")
    old_password: SecretStr = Field(max_length=128)
    new_password: SecretStr = Field(min_length=12, max_length=128)


class AccountRoles(BaseModel):
    model_config = ConfigDict(extra="forbid")
    roles: list[str] = Field(default_factory=list, max_length=6)

    @field_validator("roles")
    @classmethod
    def validate_roles(cls, roles):
        if roles is None:
            return roles
        if len(set(roles)) != len(roles) or any(role not in ROLE_PERMISSIONS for role in roles):
            raise ValueError("未知或重复角色")
        return roles


class CreateAccount(AccountRoles):
    username: str = Field(min_length=3, max_length=64)
    display_name: str = Field(min_length=1, max_length=80, pattern=r"^[^\x00-\x1f\x7f]+$")
    password: SecretStr = Field(min_length=12, max_length=128)


class UpdateAccount(AccountRoles):
    active: bool | None = None
    roles: list[str] | None = Field(default=None, max_length=6)
    expected_version: int | None = Field(default=None, ge=1)
    password: SecretStr | None = Field(default=None, min_length=12, max_length=128)

    @field_validator("roles")
    @classmethod
    def validate_optional_roles(cls, roles):
        return AccountRoles.validate_roles(roles) if roles is not None else None


def service(request: Request):
    settings = request.app.state.settings
    if not settings.app_auth_enabled:
        raise PlatformError("APP_AUTH_DISABLED", "应用账号模式尚未启用。", 404)
    if request.app.state.session_factory is None:
        raise PlatformError("AUTHENTICATION_UNAVAILABLE", "账号存储尚未准备。", 503)
    return AuthService(
        request.app.state.session_factory,
        cache=getattr(request.app.state, "cache", None),
        session_ttl_seconds=settings.app_auth_session_ttl_seconds,
        session_max_lifetime_seconds=settings.app_auth_session_max_lifetime_seconds,
        session_cache_ttl_seconds=settings.app_auth_session_cache_ttl_seconds,
    )


def current_account(request: Request):
    account = getattr(request.state, "app_account", None)
    if account is None:
        raise PlatformError("APP_LOGIN_REQUIRED", "请先登录应用。", 401)
    return account


def no_store(response):
    response.headers["Cache-Control"] = "private, no-store"


class ProfileInput(BaseModel):
    model_config = ConfigDict(extra="forbid")
    display_name: str | None = Field(default=None, max_length=80)
    avatar_preset: str | None = Field(default=None, max_length=32)


@router.get("/auth/status")
async def status(request: Request, response: Response):
    no_store(response)
    return {"enabled": request.app.state.settings.app_auth_enabled}


@router.post("/auth/login")
async def login(payload: LoginInput, request: Request, response: Response):
    token, user = await service(request).login(payload.username, payload.password.get_secret_value(), request.client.host if request.client else "unknown")
    no_store(response)
    response.set_cookie(COOKIE, token, max_age=request.app.state.settings.app_auth_session_ttl_seconds, httponly=True,
                        secure=request.app.state.settings.app_auth_cookie_secure, samesite="strict", path="/")
    return {"user": user}


@router.get("/auth/me")
async def me(response: Response, account=Depends(current_account)):
    no_store(response)
    return {"user": {key: value for key, value in account.items() if key != "owner_id"}}


@router.post("/auth/logout")
async def logout(request: Request, response: Response):
    await service(request).logout(request.cookies.get(COOKIE))
    response.delete_cookie(COOKIE, path="/", secure=request.app.state.settings.app_auth_cookie_secure, httponly=True, samesite="strict")
    no_store(response)
    return {"logged_out": True}


@router.post("/auth/password")
async def password(payload: PasswordInput, request: Request, response: Response, account=Depends(current_account)):
    await service(request).change_password(account["id"], payload.old_password.get_secret_value(), payload.new_password.get_secret_value())
    response.delete_cookie(COOKIE, path="/", secure=request.app.state.settings.app_auth_cookie_secure, httponly=True, samesite="strict")
    no_store(response)
    return {"login_required": True}


@router.patch("/auth/profile")
async def profile(payload: ProfileInput, request: Request, response: Response, account=Depends(current_account)):
    if not payload.model_fields_set:
        raise PlatformError("PROFILE_UPDATE_EMPTY", "没有需要保存的资料变更。", 422)
    no_store(response)
    return {"user": await service(request).update_profile(account["id"], payload.display_name, payload.avatar_preset)}


@router.post("/auth/avatar")
async def avatar(request: Request, response: Response, file: UploadFile = File(...), account=Depends(current_account)):
    data = await file.read(2 * 1024 * 1024 + 1)
    if len(data) > 2 * 1024 * 1024:
        raise PlatformError("AVATAR_TOO_LARGE", "头像文件不能超过 2MiB。", 413)
    no_store(response)
    return {"user": await service(request).save_avatar(account["id"], request.app.state.settings, data, file.content_type or "")}


@router.delete("/auth/avatar")
async def delete_avatar(request: Request, response: Response, account=Depends(current_account)):
    await service(request).remove_avatar(account["id"], request.app.state.settings)
    no_store(response)
    return {"removed": True}


@router.get("/auth/avatars/{identifier}")
async def read_avatar(identifier: str, request: Request, account=Depends(current_account)):
    from fastapi.responses import Response as FastAPIResponse
    from zhanggui.auth.avatar_media import read_avatar as read_stored_avatar
    key = await service(request).avatar_key(identifier, account["id"])
    data = await __import__("asyncio").to_thread(read_stored_avatar, request.app.state.settings, key)
    return FastAPIResponse(data, media_type="image/webp", headers={"Cache-Control": "private, max-age=3600", "X-Content-Type-Options": "nosniff"})


@router.get("/admin/accounts")
async def accounts(request: Request, response: Response, offset: int = Query(0, ge=0, le=100000), account=Depends(current_account)):
    no_store(response)
    return await service(request).list_accounts(account["id"], offset)


@router.post("/admin/accounts")
async def create(payload: CreateAccount, request: Request, response: Response, account=Depends(current_account)):
    no_store(response)
    return await service(request).create(username=payload.username, display_name=payload.display_name.strip(),
        password=payload.password.get_secret_value(), roles=payload.roles, actor_id=account["id"])


@router.patch("/admin/accounts/{identifier}")
async def update(identifier: str, payload: UpdateAccount, request: Request, response: Response, account=Depends(current_account)):
    if not payload.model_fields_set or all(getattr(payload, key) is None for key in payload.model_fields_set):
        raise PlatformError("ACCOUNT_UPDATE_EMPTY", "请选择需要修改的账号状态、角色或密码。", 422)
    no_store(response)
    return await service(request).update(account["id"], identifier, active=payload.active, roles=payload.roles,
        expected_version=payload.expected_version, password=payload.password.get_secret_value() if payload.password else None)
