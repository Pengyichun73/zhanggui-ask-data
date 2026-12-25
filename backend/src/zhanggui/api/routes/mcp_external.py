import re
from typing import Annotated, Any, Literal

from fastapi import APIRouter, Depends, Path, Query, Request, Response
from pydantic import BaseModel, Field, JsonValue, SecretStr
from sqlalchemy import func, select

from zhanggui.admin.authorization import request_access
from zhanggui.api.dependencies import get_owner_id, require_admin_permission
from zhanggui.catalog.schemas import StrictModel
from zhanggui.core.errors import PlatformError
from zhanggui.mcp_client.executor import ExternalMcpExecutor
from zhanggui.mcp_client.models import ExternalMcpAuditLog
from zhanggui.mcp_client.registry import ExternalMcpRegistry
from zhanggui.mcp_client.access import active_access
from zhanggui.api.routes.mcp import require_write_origin


async def external_guard(request: Request, response: Response):
    response.headers['Cache-Control'] = 'no-store'
    if not request.app.state.settings.mcp_external_enabled:
        raise PlatformError('MCP_EXTERNAL_DISABLED', '外部 MCP 接入尚未开放。', 404)
    if request.app.state.session_factory is None:
        raise PlatformError('DEPENDENCY_UNAVAILABLE', '平台数据库未配置。', 503)
    if request.method not in {'GET', 'HEAD', 'OPTIONS'}:
        require_write_origin(request)


router = APIRouter(prefix='/mcp/external', tags=['mcp-external'], dependencies=[Depends(external_guard)])
ServerId = Annotated[str, Path(pattern=r'^[0-9a-f]{32}$')]
Slug = Annotated[str, Field(pattern=r'^[a-z][a-z0-9_]{1,46}$')]


class ToolChange(StrictModel):
    name: str = Field(min_length=1, max_length=128)
    enabled: bool
    readonly: bool = True


class CreateServer(StrictModel):
    slug: Slug
    display_name: str = Field(min_length=1, max_length=120)
    transport: Literal['streamable_http', 'sse'] = 'streamable_http'
    endpoint_url: str = Field(min_length=8, max_length=1024)
    auth_type: Literal['none', 'bearer', 'api_key_header'] = 'bearer'
    auth_header_name: str | None = Field(None, pattern=r'^[A-Za-z0-9-]{1,64}$')
    secret: SecretStr | None = Field(None, min_length=1, max_length=4096)
    allowed_roles: list[Literal['super_admin', 'platform_admin', 'catalog_admin', 'knowledge_admin', 'auditor', 'operations_reader', 'customer_user']] = Field(min_length=1, max_length=7)
    readonly_only: bool = True
    timeout_ms: int = Field(15000, ge=1000, le=60000)


class UpdateServer(StrictModel):
    expected_version: int = Field(ge=1)
    display_name: str | None = Field(None, min_length=1, max_length=120)
    transport: Literal['streamable_http', 'sse'] | None = None
    endpoint_url: str | None = Field(None, min_length=8, max_length=1024)
    auth_type: Literal['none', 'bearer', 'api_key_header'] | None = None
    auth_header_name: str | None = Field(None, pattern=r'^[A-Za-z0-9-]{1,64}$')
    secret: SecretStr | None = Field(None, min_length=1, max_length=4096)
    allowed_roles: list[Literal['super_admin', 'platform_admin', 'catalog_admin', 'knowledge_admin', 'auditor', 'operations_reader', 'customer_user']] | None = Field(None, min_length=1, max_length=7)
    readonly_only: bool | None = None
    timeout_ms: int | None = Field(None, ge=1000, le=60000)
    enabled: bool | None = None
    tools: list[ToolChange] | None = Field(None, max_length=200)


class InvokeTool(StrictModel):
    name: str = Field(pattern=r'^ext__[a-z][a-z0-9_]{1,46}__[A-Za-z][A-Za-z0-9_.-]{0,127}$')
    arguments: dict[str, JsonValue] = Field(default_factory=dict, max_length=30)


def registry(request: Request):
    if request.app.state.session_factory is None:
        raise PlatformError('DEPENDENCY_UNAVAILABLE', '平台数据库未配置。', 503)
    return ExternalMcpRegistry(request.app.state.session_factory, request.app.state.settings)


class ImportJsonRequest(BaseModel):
    mcpServers: dict[str, dict[str, Any]] = Field(min_length=1, max_length=20)
    auto_sync: bool = True
    allowed_roles: list[Literal['super_admin', 'platform_admin', 'catalog_admin', 'knowledge_admin', 'auditor', 'operations_reader', 'customer_user']] = Field(
        default_factory=lambda: ['super_admin', 'platform_admin', 'customer_user'],
        min_length=1,
        max_length=7,
    )
    readonly_only: bool = True


_FORBIDDEN_STDIO_KEYS = {'command', 'args', 'env', 'cwd'}


def _normalize_slug(raw_name: str) -> str:
    slug = re.sub(r'[^a-z0-9_]+', '_', raw_name.strip().lower()).strip('_')
    if not slug or not slug[0].isalpha():
        slug = f'mcp_{slug}' if slug else 'mcp_server'
    return slug[:47]


@router.post('/import-json', status_code=201)
async def import_mcp_json(payload: ImportJsonRequest, request: Request, owner: str = Depends(require_admin_permission('admin.access'))):
    reg = registry(request)
    imported: list[dict[str, Any]] = []
    errors: list[dict[str, str]] = []
    for raw_name, cfg in payload.mcpServers.items():
        if not isinstance(cfg, dict):
            raise PlatformError('MCP_EXTERNAL_INVALID_JSON', f'服务 "{raw_name}" 配置必须为 JSON 对象。', 422)
        bad_keys = _FORBIDDEN_STDIO_KEYS.intersection(cfg.keys())
        raw_type = str(cfg.get('type') or cfg.get('transport') or 'streamable_http').strip().lower()
        if bad_keys or raw_type == 'stdio':
            raise PlatformError(
                'MCP_EXTERNAL_STDIO_FORBIDDEN',
                f'服务 "{raw_name}" 包含本地进程字段 ({", ".join(sorted(bad_keys)) or "stdio"})。网页端外接 MCP 仅支持 HTTP/HTTPS 协议，本地 npx/uvx 服务请通过 supergateway 转为 HTTP 后接入。',
                422,
            )
        if raw_type in {'streamable-http', 'streamable_http', 'http'}:
            transport: Literal['streamable_http', 'sse'] = 'streamable_http'
        elif raw_type == 'sse':
            transport = 'sse'
        else:
            raise PlatformError('MCP_EXTERNAL_UNSUPPORTED_TRANSPORT', f'服务 "{raw_name}" 不支持传输协议 "{raw_type}"，仅支持 streamable-http 或 sse。', 422)

        url = str(cfg.get('url') or '').strip()
        if not url:
            raise PlatformError('MCP_EXTERNAL_URL_REQUIRED', f'服务 "{raw_name}" 缺少有效的 HTTP/HTTPS url 字段。', 422)

        headers = cfg.get('headers') if isinstance(cfg.get('headers'), dict) else {}
        auth_type: Literal['none', 'bearer', 'api_key_header'] = 'none'
        auth_header_name: str | None = None
        secret: SecretStr | None = None
        for hk, hv in headers.items():
            if not isinstance(hk, str) or not isinstance(hv, str) or not hv.strip():
                continue
            if hk.lower() == 'authorization' and hv.strip().lower().startswith('bearer '):
                auth_type = 'bearer'
                secret = SecretStr(hv.strip()[7:].strip())
                break
            auth_type = 'api_key_header'
            auth_header_name = hk.strip()
            secret = SecretStr(hv.strip())
            break

        timeout_sec = cfg.get('timeout_sec') or cfg.get('timeout') or 15
        try:
            timeout_ms = max(1000, min(60000, int(float(timeout_sec) * 1000)))
        except (TypeError, ValueError):
            timeout_ms = 15000

        create_req = CreateServer(
            slug=_normalize_slug(raw_name),
            display_name=raw_name.strip()[:120] or _normalize_slug(raw_name),
            transport=transport,
            endpoint_url=url,
            auth_type=auth_type,
            auth_header_name=auth_header_name,
            secret=secret,
            allowed_roles=payload.allowed_roles,
            readonly_only=payload.readonly_only,
            timeout_ms=timeout_ms,
        )
        try:
            created = await reg.create(owner, create_req)
            if payload.auto_sync and isinstance(created, dict) and created.get('id'):
                try:
                    created = await reg.sync(owner, str(created['id']))
                except Exception as sync_err:
                    errors.append({'name': raw_name, 'stage': 'sync', 'message': getattr(sync_err, 'message', str(sync_err))})
            imported.append(created)
        except Exception as err:
            errors.append({'name': raw_name, 'stage': 'create', 'message': getattr(err, 'message', str(err))})

    return {'imported': imported, 'errors': errors}


@router.get('/servers')
async def list_servers(request: Request, owner: str = Depends(require_admin_permission('admin.access')), offset: int = Query(0, ge=0), limit: int = Query(15, ge=1, le=50)):
    return await registry(request).list(owner, offset, limit)


@router.post('/servers', status_code=201)
async def create_server(payload: CreateServer, request: Request, owner: str = Depends(require_admin_permission('admin.access'))):
    return await registry(request).create(owner, payload)


@router.patch('/servers/{server_id}')
async def update_server(server_id: ServerId, payload: UpdateServer, request: Request, owner: str = Depends(require_admin_permission('admin.access'))):
    return await registry(request).update(owner, server_id, payload)


@router.post('/servers/{server_id}/sync')
async def sync_server(server_id: ServerId, request: Request, owner: str = Depends(require_admin_permission('admin.access'))):
    return await registry(request).sync(owner, server_id)


@router.delete('/servers/{server_id}')
async def delete_server(server_id: ServerId, request: Request, owner: str = Depends(require_admin_permission('admin.access'))):
    return await registry(request).delete(owner, server_id)


@router.get('/tools')
async def visible_tools(request: Request, owner: str = Depends(get_owner_id)):
    async with request.app.state.session_factory() as session:
        access = await active_access(session, owner)
    items = await ExternalMcpRegistry(request.app.state.session_factory, request.app.state.settings).enabled_tools(access['roles'])
    return {'items': [{'name': item['namespaced_name'], 'description': item.get('description') or '', 'server': item['display_name'], 'readonly': bool(item.get('read_only_hint'))} for item in items]}


@router.post('/tools/call')
async def call_tool(payload: InvokeTool, request: Request, owner: str = Depends(get_owner_id)):
    async with request.app.state.session_factory() as session:
        access = await active_access(session, owner)
    result = await ExternalMcpExecutor(request.app.state.session_factory, request.app.state.settings).call(owner=owner, roles=access['roles'], namespaced_name=payload.name, arguments=payload.arguments)
    return {'result': result, 'external_data': True}


@router.get('/audit')
async def audit(request: Request, owner: str = Depends(get_owner_id), offset: int = Query(0, ge=0), limit: int = Query(15, ge=1, le=100)):
    async with request.app.state.session_factory() as session:
        access = await active_access(session, owner)
    admin = 'audit.read' in access['permissions']
    async with request.app.state.session_factory() as session:
        condition = [] if admin else [ExternalMcpAuditLog.user_id == owner]
        total = await session.scalar(select(func.count()).select_from(ExternalMcpAuditLog).where(*condition))
        rows = list(await session.scalars(select(ExternalMcpAuditLog).where(*condition).order_by(ExternalMcpAuditLog.created_at.desc()).offset(offset).limit(limit)))
    return {'items': [{'id': row.id, 'run_id': row.run_id, 'server_slug': row.server_slug, 'tool': row.namespaced_tool, 'outcome': row.outcome, 'duration_ms': row.duration_ms, 'error_code': row.error_code, 'created_at': row.created_at.isoformat() + 'Z'} for row in rows], 'total': int(total or 0), 'offset': offset, 'limit': limit, 'scope': 'all' if admin else 'self'}
