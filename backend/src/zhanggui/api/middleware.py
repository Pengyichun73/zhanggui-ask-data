import asyncio
import logging
import re
import time
import uuid

from starlette.types import ASGIApp, Message, Receive, Scope, Send
from starlette.responses import JSONResponse

from zhanggui.core.logging import log_context


logger = logging.getLogger(__name__)
_REQUEST_ID = re.compile(r"^[A-Za-z0-9_-]{1,64}$")


class RequestLoggingMiddleware:
    def __init__(self, app: ASGIApp) -> None:
        self.app = app

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        if scope["type"] != "http":
            await self.app(scope, receive, send)
            return
        incoming = next(
            (value.decode("latin-1") for key, value in scope.get("headers", []) if key.lower() == b"x-request-id"),
            "",
        )
        request_id = incoming if _REQUEST_ID.fullmatch(incoming) else uuid.uuid4().hex
        scope.setdefault("state", {})["request_id"] = request_id
        started = time.monotonic()
        status_code: int | None = None
        completed = False

        async def send_response(message: Message) -> None:
            nonlocal status_code, completed
            if message["type"] == "http.response.start":
                status_code = message["status"]
                if scope.get("path", "").startswith("/api/") or scope.get("path") == "/healthz":
                    message["headers"] = [
                        (key, value) for key, value in message.get("headers", [])
                        if key.lower() != b"cache-control"
                    ] + [(b"cache-control", b"private, no-store")]
                if re.fullmatch(r"/api/v1/knowledge/documents/[^/]+/original", scope.get("path", "")):
                    from zhanggui.knowledge.originals import ORIGINAL_HEADERS

                    protected = {key.lower().encode("ascii"): value.encode("ascii") for key, value in ORIGINAL_HEADERS.items()}
                    message["headers"] = [(key, value) for key, value in message.get("headers", []) if key.lower() not in protected] + list(protected.items())
                message["headers"] = [
                    (key, value) for key, value in message.get("headers", [])
                    if key.lower() != b"x-request-id"
                ] + [(b"x-request-id", request_id.encode("ascii"))]
            await send(message)
            if message["type"] == "http.response.body" and not message.get("more_body", False):
                completed = True

        with log_context(request_id=request_id):
            try:
                await self.app(scope, receive, send_response)
            except asyncio.CancelledError:
                logger.info("http.request.cancelled")
                raise
            except Exception:
                logger.exception("http.request.failed", extra={
                    "method": scope["method"], "route": getattr(scope.get("route"), "path", "unmatched"),
                    "error_code": "INTERNAL_ERROR", "status_code": status_code or 500,
                })
                if status_code is not None:
                    raise
                response = JSONResponse(
                    {"error": {"code": "INTERNAL_ERROR", "message": "请求处理失败，请提供请求编号以便排查。"}},
                    status_code=500,
                )
                await response(scope, receive, send_response)
            finally:
                route = getattr(scope.get("route"), "path", "unmatched")
                level = logging.DEBUG if route == "/healthz" and status_code == 200 else logging.INFO
                logger.log(
                    level,
                    "http.request.finished" if completed else "http.request.interrupted",
                    extra={
                        "method": scope["method"], "route": route, "status_code": status_code,
                        "run_id": scope["state"].get("run_id") or scope.get("path_params", {}).get("run_id"),
                        "session_id": scope.get("path_params", {}).get("session_id"),
                        "duration_ms": round((time.monotonic() - started) * 1000, 2),
                    },
                )
