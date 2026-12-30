import hashlib
import json
import uuid

from sqlalchemy import func, select
from sqlalchemy.exc import IntegrityError

from zhanggui.mcp_client.policy import readonly_tool
from zhanggui.core.errors import PlatformError
from zhanggui.mcp_client.client import discover_tools, validate_auth
from zhanggui.mcp_client.access import active_access
from zhanggui.mcp_client.crypto import encrypt_secret, mask_secret
from zhanggui.mcp_client.models import ExternalMcpServer
from zhanggui.mcp_client.ssrf import validate_endpoint
from zhanggui.storage.models import utc_now_naive


_ADMIN_ROLES = {'super_admin', 'platform_admin'}


def _is_admin(access):
    return bool(_ADMIN_ROLES.intersection(access.get('roles') or ()))


def _personal_slug(owner: str, slug: str) -> str:
    if slug.startswith('u_'):
        return slug[:47]
    digest = hashlib.sha256(owner.encode('utf-8')).hexdigest()[:6]
    return f'u_{digest}_{slug}'[:47]


def tools_of(server):
    try:
        value = json.loads(server.cached_tools_json or '[]')
    except ValueError:
        return []
    return value if isinstance(value, list) else []


def roles_of(server):
    try:
        value = json.loads(server.allowed_roles_json or '[]')
    except ValueError:
        return []
    return [item for item in value if isinstance(item, str)]


def view(server, include_tools=False, owner=None):
    scope = 'personal' if server.slug.startswith('u_') else 'shared'
    result = {'id': server.id, 'slug': server.slug, 'display_name': server.display_name, 'transport': server.transport,
              'endpoint_url': server.endpoint_url, 'auth_type': server.auth_type, 'auth_header_name': server.auth_header_name,
              'secret_configured': bool(server.encrypted_secret), 'allowed_roles': roles_of(server), 'readonly_only': server.readonly_only,
              'timeout_ms': server.timeout_ms, 'enabled': server.enabled, 'health_status': server.health_status,
              'last_synced_at': server.last_synced_at.isoformat() + 'Z' if server.last_synced_at else None,
              'last_error': server.last_error, 'tool_count': len(tools_of(server)), 'version': server.version,
              'scope': scope, 'is_owner': (server.created_by == owner) if owner is not None else False}
    if include_tools:
        result['tools'] = [{**tool, 'namespaced_name': f"ext__{server.slug}__{tool.get('name', '')}"} for tool in tools_of(server)]
    return result


class ExternalMcpRegistry:
    def __init__(self, sessions, settings):
        self.sessions, self.settings = sessions, settings

    async def require(self, session, owner, *, management=False):
        if not self.settings.mcp_external_enabled:
            raise PlatformError('MCP_EXTERNAL_DISABLED', '外部 MCP 接入尚未开放。', 404)
        access = await active_access(session, owner, management=management)
        return access, _is_admin(access)

    async def list(self, owner, offset=0, limit=15):
        async with self.sessions() as session, session.begin():
            access, is_admin = await self.require(session, owner)
            if is_admin:
                total = await session.scalar(select(func.count()).select_from(ExternalMcpServer))
                rows = list(await session.scalars(select(ExternalMcpServer).order_by(ExternalMcpServer.created_at.desc(), ExternalMcpServer.id).offset(offset).limit(limit)))
                return {'items': [view(row, include_tools=True, owner=owner) for row in rows], 'total': int(total or 0), 'offset': offset, 'limit': limit}
            user_roles = set(access.get('roles') or ())
            all_rows = list(await session.scalars(select(ExternalMcpServer).order_by(ExternalMcpServer.created_at.desc(), ExternalMcpServer.id)))
            visible = [
                row for row in all_rows
                if row.created_by == owner or (not row.slug.startswith('u_') and row.enabled and bool(user_roles.intersection(roles_of(row))))
            ]
            paged = visible[offset:offset + limit]
            return {'items': [view(row, include_tools=True, owner=owner) for row in paged], 'total': len(visible), 'offset': offset, 'limit': limit}

    async def get(self, session, identifier, *, owner=None, is_admin=True, lock=False):
        statement = select(ExternalMcpServer).where(ExternalMcpServer.id == identifier)
        if not is_admin and owner is not None:
            statement = statement.where(ExternalMcpServer.created_by == owner)
        row = await session.scalar(statement.with_for_update() if lock else statement)
        if row is None:
            raise PlatformError('RESOURCE_NOT_FOUND', '未找到外部 MCP 服务。', 404)
        return row

    async def create(self, owner, payload):
        validate_endpoint(self.settings, payload.endpoint_url)
        if '__' in payload.slug:
            raise PlatformError('MCP_EXTERNAL_SLUG_INVALID', '服务命名空间不能包含连续下划线。', 422)
        token = payload.secret.get_secret_value() if payload.secret else None
        validate_auth(payload.auth_type, payload.auth_header_name, token)
        secret = encrypt_secret(self.settings, {'token': token} if token else None)
        now = utc_now_naive()
        try:
            async with self.sessions() as session, session.begin():
                access, is_admin = await self.require(session, owner)
                effective_slug = payload.slug if is_admin else _personal_slug(owner, payload.slug)
                effective_roles = payload.allowed_roles if is_admin else (list(access.get('roles') or []) or ['customer_user'])
                effective_readonly = payload.readonly_only if is_admin else True
                row = ExternalMcpServer(id=uuid.uuid4().hex, slug=effective_slug, display_name=payload.display_name, transport=payload.transport,
                    endpoint_url=payload.endpoint_url, auth_type=payload.auth_type, auth_header_name=payload.auth_header_name, encrypted_secret=secret,
                    allowed_roles_json=json.dumps(effective_roles, ensure_ascii=False), readonly_only=effective_readonly, timeout_ms=payload.timeout_ms,
                    enabled=False, health_status='unknown', cached_tools_json='[]', version=1, created_by=owner, created_at=now, updated_at=now)
                session.add(row)
                await session.flush()
                return view(row, owner=owner)
        except IntegrityError:
            raise PlatformError('MCP_EXTERNAL_SLUG_CONFLICT', '服务命名空间已存在。', 409) from None

    async def update(self, owner, identifier, payload):
        if payload.endpoint_url:
            validate_endpoint(self.settings, payload.endpoint_url)
        async with self.sessions() as session, session.begin():
            _, is_admin = await self.require(session, owner)
            row = await self.get(session, identifier, owner=owner, is_admin=is_admin, lock=True)
            if row.version != payload.expected_version:
                raise PlatformError('MCP_EXTERNAL_VERSION_CONFLICT', '配置已被其他人修改，请刷新后重试。', 409)
            for field in ('display_name', 'transport', 'endpoint_url', 'auth_type', 'auth_header_name', 'timeout_ms', 'enabled'):
                value = getattr(payload, field)
                if value is not None:
                    setattr(row, field, value)
            if payload.readonly_only is not None and is_admin:
                row.readonly_only = payload.readonly_only
            if payload.allowed_roles is not None and is_admin:
                row.allowed_roles_json = json.dumps(payload.allowed_roles, ensure_ascii=False)
            if payload.secret:
                row.encrypted_secret = encrypt_secret(self.settings, {'token': payload.secret.get_secret_value()})
            from zhanggui.mcp_client.client import headers_for
            headers_for(self.settings, row)
            if payload.tools is not None:
                current = {tool.get('name'): tool for tool in tools_of(row)}
                for change in payload.tools:
                    if change.name not in current:
                        raise PlatformError('MCP_EXTERNAL_TOOL_INVALID', '只能调整已同步的外部工具。', 422)
                    current[change.name]['enabled'] = change.enabled
                    current[change.name]['admin_readonly'] = change.readonly
                    if change.enabled and not readonly_tool(current[change.name], row.readonly_only):
                        raise PlatformError('MCP_EXTERNAL_WRITE_BLOCKED', '仅能批准明确只读且无破坏性的工具。', 422)
                row.cached_tools_json = json.dumps(list(current.values()), ensure_ascii=False)
            if payload.endpoint_url or payload.transport or payload.auth_type or payload.secret or payload.auth_header_name:
                row.health_status, row.cached_tools_json = 'unknown', '[]'
                row.enabled = False
            row.version += 1
            row.updated_at = utc_now_naive()
            return view(row, include_tools=True, owner=owner)

    async def delete(self, owner, identifier):
        async with self.sessions() as session, session.begin():
            _, is_admin = await self.require(session, owner)
            row = await self.get(session, identifier, owner=owner, is_admin=is_admin, lock=True)
            await session.delete(row)
        return {'id': identifier, 'deleted': True}

    async def sync(self, owner, identifier):
        async with self.sessions() as session, session.begin():
            _, is_admin = await self.require(session, owner)
            row = await self.get(session, identifier, owner=owner, is_admin=is_admin, lock=True)
            snapshot = row
        try:
            discovered = await discover_tools(self.settings, snapshot)
            status, error = 'healthy', None
        except PlatformError as failure:
            discovered, status, error = tools_of(snapshot), 'degraded', failure.message
        except Exception:
            discovered, status, error = tools_of(snapshot), 'degraded', '连接或工具发现失败，未保存新工具。'
        async with self.sessions() as session, session.begin():
            _, is_admin = await self.require(session, owner)
            row = await self.get(session, identifier, owner=owner, is_admin=is_admin, lock=True)
            if row.version != snapshot.version:
                raise PlatformError('MCP_EXTERNAL_VERSION_CONFLICT', '同步期间配置已变化，请刷新后重试。', 409)
            previous = {tool.get('name'): tool for tool in tools_of(row)}
            for tool in discovered:
                old = previous.get(tool['name'])
                if old and all(old.get(key) == tool.get(key) for key in ('description', 'input_schema', 'read_only_hint', 'destructive_hint')):
                    tool['enabled'] = bool(old.get('enabled'))
                    if 'admin_readonly' in old:
                        tool['admin_readonly'] = old['admin_readonly']
            row.cached_tools_json = json.dumps(discovered, ensure_ascii=False)
            row.health_status, row.last_error = status, error
            row.last_synced_at = utc_now_naive()
            row.version += 1
            return view(row, include_tools=True, owner=owner)

    async def enabled_tools(self, roles, owner=None):
        if not self.settings.mcp_external_enabled or self.sessions is None:
            return []
        async with self.sessions() as session:
            rows = list(await session.scalars(select(ExternalMcpServer).where(ExternalMcpServer.enabled.is_(True))))
        allowed = set(roles)
        result = []
        for row in rows:
            if row.slug.startswith('u_'):
                if owner is None or row.created_by != owner:
                    continue
            elif not allowed.intersection(roles_of(row)):
                continue
            for tool in tools_of(row):
                if tool.get('enabled') is True and readonly_tool(tool, row.readonly_only):
                    result.append({'server_id': row.id, 'slug': row.slug, 'display_name': row.display_name, **tool,
                                   'namespaced_name': f"ext__{row.slug}__{tool['name']}", 'readonly_only': row.readonly_only,
                                   'scope': 'personal' if row.slug.startswith('u_') else 'shared'})
        return result
