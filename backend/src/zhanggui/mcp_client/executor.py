import asyncio
import json
import time

from jsonschema import Draft202012Validator
from sqlalchemy import select

from zhanggui.core.errors import PlatformError
from zhanggui.mcp_client.access import active_access
from zhanggui.mcp_client.audit import record_audit
from zhanggui.mcp_client.client import open_session, result_payload
from zhanggui.mcp_client.models import ExternalMcpServer
from zhanggui.mcp_client.policy import digest, parse_namespace, readonly_tool, wrap_output
from zhanggui.mcp_client.registry import roles_of, tools_of


class ExternalMcpExecutor:
    _failures = {}
    _rate_windows = {}

    def __init__(self, sessions, settings):
        self.sessions, self.settings = sessions, settings

    async def check_rate_limit(self, owner: str) -> None:
        limit = int(getattr(self.settings, 'mcp_external_rate_limit_per_minute', 30) or 30)
        now = time.monotonic()
        if self.settings.cache_backend == 'redis' and self.settings.redis_url:
            from redis.asyncio import Redis
            client = Redis.from_url(self.settings.redis_url.get_secret_value(), socket_timeout=1, socket_connect_timeout=1)
            key = f'zg:mcp-external:rl:{owner}'
            try:
                count = int(await client.eval("local n=redis.call('INCR',KEYS[1]); if n==1 then redis.call('EXPIRE',KEYS[1],60); end; return n", 1, key))
                if count > limit:
                    raise PlatformError('MCP_EXTERNAL_RATE_LIMITED', '外部 MCP 调用过于频繁，请 1 分钟后再试。', 429)
                return
            except PlatformError:
                raise
            except Exception:
                pass
            finally:
                await client.aclose()
        count, expires = self._rate_windows.get(owner, (0, 0.0))
        if expires <= now:
            count, expires = 0, now + 60.0
        count += 1
        self._rate_windows[owner] = (count, expires)
        if count > limit:
            raise PlatformError('MCP_EXTERNAL_RATE_LIMITED', '外部 MCP 调用过于频繁，请 1 分钟后再试。', 429)

    async def breaker(self, identifier, action):
        now = time.monotonic()
        count, expires = self._failures.get(identifier, (0, 0))
        if expires <= now:
            count = 0
        if action == 'success':
            self._failures.pop(identifier, None)
        elif action == 'failure':
            self._failures[identifier] = (count + 1, now + 60)
        local_open = count >= 3 and expires > now
        if self.settings.cache_backend != 'redis' or not self.settings.redis_url:
            return local_open
        from redis.asyncio import Redis
        client = Redis.from_url(self.settings.redis_url.get_secret_value(), socket_timeout=1, socket_connect_timeout=1)
        key = f'zg:mcp-external:failures:{identifier}'
        try:
            if action == 'success':
                await client.delete(key)
                return False
            if action == 'failure':
                await client.eval("local n=redis.call('INCR',KEYS[1]); redis.call('EXPIRE',KEYS[1],60); return n", 1, key)
                return False
            return int(await client.get(key) or 0) >= 3 or local_open
        except Exception:
            return local_open
        finally:
            await client.aclose()

    async def call(self, *, owner, roles=None, namespaced_name, arguments, run_id=None):
        if not self.settings.mcp_external_enabled:
            raise PlatformError('MCP_EXTERNAL_DISABLED', '外部 MCP 接入尚未开放。', 404)
        slug, tool_name = parse_namespace(namespaced_name)
        async with self.sessions() as session:
            server = await session.scalar(select(ExternalMcpServer).where(ExternalMcpServer.slug == slug))
        if server is None or not server.enabled:
            raise PlatformError('MCP_EXTERNAL_TOOL_UNAVAILABLE', '外部工具当前未启用。', 404)
        started = time.perf_counter()
        args_digest = digest(arguments)
        outcome, error = 'failed', None
        remote_started = False
        try:
            async with self.sessions() as session:
                access = await active_access(session, owner)
            if server.slug.startswith('u_'):
                if server.created_by != owner and not {'super_admin', 'platform_admin'}.intersection(access['roles']):
                    raise PlatformError('MCP_EXTERNAL_ROLE_DENIED', '当前账号无权调用他人的个人 MCP 服务。', 403)
            elif not set(access['roles']).intersection(roles_of(server)):
                raise PlatformError('MCP_EXTERNAL_ROLE_DENIED', '当前角色不能调用该外部服务。', 403)
            tool = next((item for item in tools_of(server) if item.get('name') == tool_name and item.get('enabled') is True), None)
            if tool is None:
                raise PlatformError('MCP_EXTERNAL_TOOL_DISABLED', '该外部工具尚未由管理员启用。', 403)
            if not readonly_tool(tool, server.readonly_only):
                raise PlatformError('MCP_EXTERNAL_WRITE_BLOCKED', '仅开放管理员确认的只读工具，外部写操作审批尚未接通。', 403)
            try:
                encoded = json.dumps(arguments, ensure_ascii=False, allow_nan=False)
                if len(encoded.encode()) > 32768:
                    raise ValueError()
                Draft202012Validator.check_schema(tool['input_schema'])
                Draft202012Validator(tool['input_schema']).validate(arguments)
            except Exception:
                raise PlatformError('MCP_EXTERNAL_ARGUMENTS_INVALID', '工具参数不符合已审批定义或超过大小限制。', 422) from None
            if await self.breaker(server.id, 'check'):
                raise PlatformError('MCP_EXTERNAL_CIRCUIT_OPEN', '外部服务连续失败，已临时暂停调用 60 秒。', 503)
            await self.check_rate_limit(owner)
            remote_started = True
            async with open_session(self.settings, server) as client:
                result = await client.call_tool(tool_name, arguments)
            payload = result_payload(result)
            if payload['is_error']:
                raise PlatformError('MCP_EXTERNAL_CALL_FAILED', '外部工具报告执行失败。', 502)
            await self.breaker(server.id, 'success')
            outcome = 'completed'
            return {'status': outcome, 'duration_ms': int((time.perf_counter() - started) * 1000),
                    'server': {'id': server.id, 'slug': slug, 'display_name': server.display_name},
                    'tool': namespaced_name, 'output': wrap_output(slug, payload)}
        except asyncio.CancelledError:
            outcome, error = 'cancelled', 'CANCELLED'
            raise
        except PlatformError as failure:
            error = failure.code
            if remote_started:
                await self.breaker(server.id, 'failure')
            else:
                outcome = 'blocked_policy'
            raise
        except ModuleNotFoundError:
            error = 'MCP_EXTERNAL_RUNTIME_UNAVAILABLE'
            if remote_started:
                await self.breaker(server.id, 'failure')
            raise PlatformError(error, '当前运行镜像未安装外部 MCP 客户端，未使用其他资料代替。', 503) from None
        except TimeoutError:
            error = 'MCP_EXTERNAL_TIMEOUT'
            if remote_started:
                await self.breaker(server.id, 'failure')
            raise PlatformError(error, '外部 MCP 连接或调用超时，未使用其他资料代替。', 504) from None
        except Exception:
            error = 'MCP_EXTERNAL_CALL_FAILED'
            if remote_started:
                await self.breaker(server.id, 'failure')
            raise PlatformError(error, '外部 MCP 工具调用未完成，未使用其他资料代替。', 502) from None
        finally:
            await record_audit(self.sessions, run_id=run_id, user_id=owner, server=server,
                               tool_name=tool_name, namespaced_tool=namespaced_name, outcome=outcome,
                               duration_ms=int((time.perf_counter() - started) * 1000), error_code=error, args_digest=args_digest)
