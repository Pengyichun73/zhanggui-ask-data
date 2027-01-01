from importlib.metadata import PackageNotFoundError, version
from typing import Annotated, Literal
from urllib.parse import urlsplit

from fastapi import APIRouter, Depends, Path, Query, Request
from fastapi.responses import JSONResponse
from pydantic import Field, JsonValue
from sqlalchemy import select
from sqlalchemy.exc import SQLAlchemyError

from zhanggui.api.dependencies import get_owner_id
from zhanggui.catalog.schemas import StrictModel
from zhanggui.core.errors import PlatformError
from zhanggui.mcp.credentials import CredentialService
from zhanggui.mcp.console import ConsoleReader
from zhanggui.mcp.models import McpAuditLog
from zhanggui.mcp.prompts import PROMPTS
from zhanggui.mcp.resources import RESOURCES
from zhanggui.mcp.tools import TOOLS


router = APIRouter(prefix="/mcp", tags=["mcp"], dependencies=[Depends(get_owner_id)])
CredentialId = Annotated[str, Path(pattern=r"^[0-9a-f]{32}$")]


class IssueKey(StrictModel):
    label: str = Field(min_length=1, max_length=80)
    scopes: list[Literal[
        "catalog.read", "platform.self.read", "ai.submit", "ai.result.read",
        "ai.knowledge.read", "ai.analytics.read", "ai.service.read",
        "knowledge.original.read", "knowledge.figure.read",
    ]] = Field(min_length=1, max_length=9)
    valid_days: int = Field(30, ge=1, le=90, strict=True)


class ConsoleCall(StrictModel):
    name: str = Field(min_length=1, max_length=80)
    arguments: dict[str, JsonValue] = Field(default_factory=dict)


class PurgeKeys(StrictModel):
    include_expired: bool = True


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
                             "registered_tools": len(TOOLS), "registered_resources": len(RESOURCES),
                             "registered_prompts": len(PROMPTS), "published_tools": None,
                             "stage5_enabled": True,
                             "connection_verified": False, "exposure": "separate-loopback-process",
                             "console_read_enabled": settings.mcp_enabled and settings.mcp_key_management_enabled,
                             "message": "MCP 服务与凭据管理已就绪，支持个人 API Key 签发、工具调试与调用审计。"})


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
        reader = ConsoleReader(
            request.app.state.session_factory,
            request.app.state.repository,
            enabled=request.app.state.settings.mcp_enabled,
            settings=request.app.state.settings,
            capabilities=request.app.state.capabilities,
            customer_session_factory=getattr(request.app.state, "customer_session_factory", None),
        )
        request.app.state.mcp_console_reader = reader
    return private_response({"result": await reader.call(owner, authorization, payload.name, payload.arguments),
                             "protocol_verified": False})


@router.get("/audit-logs")
async def list_audit_logs(request: Request, owner: str = Depends(get_owner_id), limit: int = Query(20, ge=1, le=100)):
    factory = request.app.state.session_factory
    if factory is None:
        return private_response({"items": [], "available": False, "message": "平台数据库未配置。"})
    try:
        async with factory() as session:
            rows = list((await session.scalars(
                select(McpAuditLog)
                .where(McpAuditLog.owner_id == owner)
                .order_by(McpAuditLog.created_at.desc())
                .limit(limit)
            )).all())
        return private_response({
            "available": True,
            "items": [
                {
                    "id": row.id,
                    "credential_id": row.credential_id,
                    "tool_name": row.tool_name,
                    "scope": row.scope,
                    "outcome": row.outcome,
                    "error_code": row.error_code,
                    "duration_ms": row.duration_ms,
                    "created_at": row.created_at.isoformat(),
                }
                for row in rows
            ],
        })
    except SQLAlchemyError:
        return private_response({"items": [], "available": False, "message": "审计日志表尚未迁移或暂不可读取。"})


@router.get("/keys")
async def list_keys(
    request: Request,
    owner: str = Depends(get_owner_id),
    status: Literal["all", "active", "revoked", "expired"] = Query("all"),
    q: str | None = Query(None, max_length=80),
    page: int = Query(1, ge=1),
    page_size: int = Query(10, ge=1, le=50),
    limit: int | None = Query(None, ge=1, le=100),
    before: str | None = Query(None, pattern=r"^[0-9a-f]{32}$"),
):
    return private_response(
        await credentials(request).list_keys(
            owner,
            status=status,
            q=q,
            page=page,
            page_size=page_size,
            limit=limit,
            before=before,
        )
    )


@router.post("/keys")
async def issue_key(payload: IssueKey, request: Request, owner: str = Depends(get_owner_id)):
    service = credentials(request)
    require_write_origin(request)
    issued = await service.issue(owner, payload.label, payload.scopes, valid_days=payload.valid_days)
    return private_response({"id": issued.id, "key": issued.key, "shown_once": True}, 201)


@router.post("/keys/purge-revoked")
async def purge_revoked_keys(
    request: Request,
    payload: PurgeKeys | None = None,
    owner: str = Depends(get_owner_id),
):
    service = credentials(request)
    require_write_origin(request)
    include_expired = payload.include_expired if payload is not None else True
    deleted_count = await service.purge_inactive(owner, include_expired=include_expired)
    return private_response({"deleted_count": deleted_count})


@router.post("/keys/{credential_id}/revoke")
async def revoke_key(credential_id: CredentialId, request: Request, owner: str = Depends(get_owner_id)):
    service = credentials(request)
    require_write_origin(request)
    await service.revoke(owner, credential_id)
    return private_response({"id": credential_id, "revoked": True})


@router.delete("/keys/{credential_id}")
async def delete_key(credential_id: CredentialId, request: Request, owner: str = Depends(get_owner_id)):
    service = credentials(request)
    require_write_origin(request)
    await service.delete(owner, credential_id)
    return private_response({"id": credential_id, "deleted": True})
