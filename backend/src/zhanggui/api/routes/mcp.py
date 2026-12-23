from importlib.metadata import PackageNotFoundError, version
from typing import Annotated, Literal
from urllib.parse import urlsplit

from fastapi import APIRouter, Depends, Path, Query, Request
from fastapi.responses import JSONResponse
from pydantic import Field, JsonValue

from zhanggui.api.dependencies import get_owner_id
from zhanggui.catalog.schemas import StrictModel
from zhanggui.core.errors import PlatformError
from zhanggui.mcp.credentials import CredentialService
from zhanggui.mcp.console import ConsoleReader
from zhanggui.mcp.tools import TOOLS


router = APIRouter(prefix="/mcp", tags=["mcp"], dependencies=[Depends(get_owner_id)])
CredentialId = Annotated[str, Path(pattern=r"^[0-9a-f]{32}$")]


class IssueKey(StrictModel):
    label: str = Field(min_length=1, max_length=80)
    scopes: list[Literal[
        "catalog.read", "platform.self.read", "ai.submit", "ai.result.read",
        "ai.knowledge.read", "ai.analytics.read", "ai.service.read",
    ]] = Field(min_length=1, max_length=7)
    valid_days: int = Field(30, ge=1, le=90, strict=True)


class ConsoleCall(StrictModel):
    name: str = Field(min_length=1, max_length=80)
    arguments: dict[str, JsonValue] = Field(default_factory=dict)


def private_response(value, status_code=200):
    return JSONResponse(value, status_code=status_code, headers={"Cache-Control": "no-store", "Pragma": "no-cache"})


def credentials(request: Request):
    if not request.app.state.settings.mcp_key_management_enabled:
        raise PlatformError("MCP_KEY_MANAGEMENT_DISABLED", "MCP个人凭据管理尚未开放。", 404)
    return CredentialService(request.app.state.session_factory)


def require_write_origin(request: Request):
    origins = {value.strip() for value in request.app.state.settings.mcp_management_origins.split(",") if value.strip()}
    for value in origins:
        try:
            parsed = urlsplit(value)
            valid = (bool(parsed.hostname) and not parsed.username and not parsed.password and not parsed.path
                     and not parsed.query and not parsed.fragment and
                     (parsed.scheme == "https" or parsed.scheme == "http" and parsed.hostname in {"localhost", "127.0.0.1", "::1"}))
            parsed.port
        except ValueError:
            valid = False
        if not valid:
            raise PlatformError("MCP_MANAGEMENT_CONFIG_INVALID", "MCP管理来源配置无效。", 503)
    if (request.headers.get("origin") not in origins or request.headers.get("x-mcp-intent") != "mcp-keys.v1"
        or request.headers.get("sec-fetch-site") == "cross-site"):
        raise PlatformError("MCP_MANAGEMENT_ORIGIN_DENIED", "凭据管理请求来源未通过校验。", 403)


@router.get("/status")
async def status(request: Request):
    settings = request.app.state.settings
    try:
        sdk_version = version("mcp")
    except PackageNotFoundError:
        sdk_version = None
    return private_response({"implemented": True, "enabled": settings.mcp_enabled,
                             "transport": "streamable-http", "sdk_version": sdk_version,
                             "sdk_compatible": sdk_version == "2.3.0",
                             "database_configured": request.app.state.session_factory is not None,
                             "key_management_enabled": settings.mcp_key_management_enabled,
                             "registered_tools": len(TOOLS), "published_tools": None,
                             "connection_verified": False, "exposure": "separate-loopback-process",
                             "console_read_enabled": settings.mcp_enabled and settings.mcp_key_management_enabled,
                             "message": "状态API不探测独立MCP进程或云端发布状态；公网发布数量未知，不代表协议连通。"})


@router.get("/tools")
async def tool_catalog(request: Request):
    settings = request.app.state.settings
    return private_response({"callable_from_web": settings.mcp_enabled and settings.mcp_key_management_enabled, "items": [
        {"name": tool.name, "description": tool.description, "required_scope": tool.scope,
         "input_schema": tool.arguments.model_json_schema()} for tool in TOOLS]})


@router.post("/call")
async def console_call(payload: ConsoleCall, request: Request, owner: str = Depends(get_owner_id)):
    credentials(request)
    require_write_origin(request)
    if not request.app.state.settings.mcp_enabled:
        raise PlatformError("MCP_DISABLED", "MCP接入尚未启用。", 404)
    headers = request.headers.getlist("x-mcp-key")
    authorization = "Bearer " + headers[0] if len(headers) == 1 else None
    reader = getattr(request.app.state, "mcp_console_reader", None)
    if reader is None:
        reader = ConsoleReader(request.app.state.session_factory, request.app.state.repository,
                               enabled=request.app.state.settings.mcp_enabled)
        request.app.state.mcp_console_reader = reader
    return private_response({"result": await reader.call(owner, authorization, payload.name, payload.arguments),
                             "protocol_verified": False})


@router.get("/keys")
async def list_keys(request: Request, owner: str = Depends(get_owner_id), limit: int = Query(20, ge=1, le=100),
                    before: str | None = Query(None, pattern=r"^[0-9a-f]{32}$")):
    return private_response(await credentials(request).list_keys(owner, limit=limit, before=before))


@router.post("/keys")
async def issue_key(payload: IssueKey, request: Request, owner: str = Depends(get_owner_id)):
    service = credentials(request)
    require_write_origin(request)
    issued = await service.issue(owner, payload.label, payload.scopes, valid_days=payload.valid_days)
    return private_response({"id": issued.id, "key": issued.key, "shown_once": True}, 201)


@router.post("/keys/{credential_id}/revoke")
async def revoke_key(credential_id: CredentialId, request: Request, owner: str = Depends(get_owner_id)):
    service = credentials(request)
    require_write_origin(request)
    await service.revoke(owner, credential_id)
    return private_response({"id": credential_id, "revoked": True})
