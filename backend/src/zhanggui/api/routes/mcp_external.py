from typing import Annotated, Literal

from fastapi import APIRouter, Depends, Path, Query, Request, Response
from pydantic import Field, JsonValue, SecretStr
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
