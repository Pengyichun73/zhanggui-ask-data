import hmac
import re
from urllib.parse import urlsplit

from fastapi import Request
from sqlalchemy.exc import SQLAlchemyError
from starlette.responses import JSONResponse

from zhanggui.auth.service import AuthService
from zhanggui.core.errors import PlatformError


COOKIE = "zg_app_session"
PUBLIC_PATHS = frozenset({"/api/v1/auth/status", "/api/v1/auth/login", "/api/v1/auth/logout", "/api/v1/healthz"})
PASSWORD_PATHS = frozenset({"/api/v1/auth/me", "/api/v1/auth/password", "/api/v1/auth/logout"})
ANONYMOUS_MODEL_PATHS = frozenset({("POST", "/api/v1/catalog/requirements/draft")})


def validate_auth_configuration(settings):
    if not settings.app_auth_enabled:
        return
    if not settings.admin_governance_enabled:
        raise ValueError("Application authentication requires ADMIN_GOVERNANCE_ENABLED=true")
    origins = [value.strip() for value in settings.app_auth_origins.split(",") if value.strip()]
    if not origins:
        raise ValueError("Application authentication requires explicit APP_AUTH_ORIGINS")
    for origin in origins:
        parsed = urlsplit(origin)
        loopback = parsed.hostname in {"localhost", "127.0.0.1", "::1"}
        if (not parsed.hostname or parsed.username or parsed.password or parsed.path or parsed.query or parsed.fragment
                or parsed.scheme not in {"http", "https"} or parsed.scheme == "http" and not loopback):
            raise ValueError("Invalid APP_AUTH_ORIGINS")
        if (not settings.app_auth_cookie_secure or not settings.app_auth_require_gateway) and not loopback:
            raise ValueError("Insecure/direct account mode is limited to explicit loopback origins")


def require_gateway(request):
    settings = request.app.state.settings
    if not settings.app_auth_require_gateway:
        return
    expected = settings.trusted_gateway_secret.get_secret_value() if settings.trusted_gateway_secret else ""
    supplied = request.headers.get("x-zhanggui-gateway-key", "")
    subject = request.headers.get("x-zhanggui-subject", "")
    if len(expected) < 32:
        raise PlatformError("AUTHENTICATION_UNAVAILABLE", "可信入口尚未配置。", 503)
    if not hmac.compare_digest(expected.encode(), supplied.encode()) or not re.fullmatch(r"[A-Za-z0-9._:-]{1,200}", subject):
        raise PlatformError("AUTHENTICATION_REQUIRED", "请通过受邀入口访问。", 401)


def require_origin(request):
    origins = {value.strip() for value in request.app.state.settings.app_auth_origins.split(",") if value.strip()}
    if request.headers.get("origin") not in origins or request.headers.get("sec-fetch-site") == "cross-site":
        raise PlatformError("AUTH_ORIGIN_DENIED", "请求来源不受信任。", 403)


def format_session_cookie(token: str, max_age: int, *, secure: bool) -> bytes:
    parts = [f"{COOKIE}={token}", f"Max-Age={max_age}", "Path=/", "HttpOnly", "SameSite=strict"]
    if secure:
        parts.append("Secure")
    return "; ".join(parts).encode("latin-1")


class ApplicationAuthMiddleware:
    def __init__(self, app):
        self.app = app

    async def __call__(self, scope, receive, send):
        if scope["type"] != "http":
            await self.app(scope, receive, send)
            return
        request = Request(scope, receive)
        settings = request.app.state.settings
        if not settings.app_auth_enabled or not request.url.path.startswith(("/api/", "/media/")):
            await self.app(scope, receive, send)
            return
        renewed_cookie: bytes | None = None
        try:
            require_gateway(request)
            if request.method not in {"GET", "HEAD", "OPTIONS"}:
                require_origin(request)
            factory = request.app.state.session_factory
            if factory is None:
                raise PlatformError("AUTHENTICATION_UNAVAILABLE", "账号数据库尚未准备。", 503)
            anonymous_model_request = (request.method, request.url.path) in ANONYMOUS_MODEL_PATHS
            if request.url.path not in PUBLIC_PATHS and not anonymous_model_request:
                token = request.cookies.get(COOKIE)
                auth_service = AuthService(
                    factory,
                    cache=getattr(request.app.state, "cache", None),
                    session_ttl_seconds=settings.app_auth_session_ttl_seconds,
                    session_max_lifetime_seconds=settings.app_auth_session_max_lifetime_seconds,
                    session_cache_ttl_seconds=settings.app_auth_session_cache_ttl_seconds,
                )
                account, renewed_max_age = await auth_service.authenticate_session(token)
                request.state.app_account = account
                if account["must_change_password"] and request.url.path not in PASSWORD_PATHS:
                    raise PlatformError("PASSWORD_CHANGE_REQUIRED", "请先修改初始密码。", 403)
                if renewed_max_age is not None and token and request.url.path not in {"/api/v1/auth/logout", "/api/v1/auth/password"}:
                    renewed_cookie = format_session_cookie(token, renewed_max_age, secure=settings.app_auth_cookie_secure)
        except PlatformError as error:
            await JSONResponse({"error": {"code": error.code, "message": error.message}}, status_code=error.status_code,
                               headers={"Cache-Control": "private, no-store"})(scope, receive, send)
            return
        except SQLAlchemyError:
            await JSONResponse({"error": {"code": "AUTHENTICATION_UNAVAILABLE", "message": "账号存储暂不可用，请联系维护者。"}},
                               status_code=503, headers={"Cache-Control": "private, no-store"})(scope, receive, send)
            return
        if renewed_cookie is None:
            await self.app(scope, receive, send)
            return

        async def send_with_renewed_cookie(message):
            if message["type"] == "http.response.start":
                headers = list(message.get("headers", []))
                headers.append((b"set-cookie", renewed_cookie))
                message = {**message, "headers": headers}
            await send(message)

        await self.app(scope, receive, send_with_renewed_cookie)
