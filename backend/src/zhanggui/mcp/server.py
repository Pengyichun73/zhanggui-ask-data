import asyncio
import json
import time
from contextlib import asynccontextmanager
from contextvars import ContextVar
from ipaddress import ip_address, ip_network
from importlib.metadata import version
from pathlib import Path

from starlette.applications import Starlette
from starlette.responses import JSONResponse
from starlette.routing import Mount

from zhanggui.core.config import load_settings
from zhanggui.capabilities.bootstrap import register_capabilities
from zhanggui.capabilities.registry import CapabilityRegistry
from zhanggui.core.database import create_database_engine, create_session_factory
from zhanggui.core.errors import PlatformError
from zhanggui.core.logging import configure_logging
from zhanggui.mcp.authentication import authenticate
from zhanggui.mcp.prompts import PromptService
from zhanggui.mcp.resources import ResourceService
from zhanggui.mcp.tools import ReadToolService
from zhanggui.storage.repository import PlatformRepository


authorization_context: ContextVar[str | None] = ContextVar("mcp_authorization", default=None)


def create_app():
    if version("mcp") != "2.3.0":
        raise RuntimeError("MCP SDK version must be 2.3.0; prepare the project's optional mcp dependency")
    from mcp import types
    from mcp.server.lowlevel.server import Server
    from mcp.shared.exceptions import MCPError

    settings = load_settings()
    configure_logging(settings, "mcp")
    engine = create_database_engine(settings)
    sessions = create_session_factory(engine)
    if sessions is not None:
        sessions.configure(info={"app_auth_enabled": settings.app_auth_enabled})
    repository = PlatformRepository(sessions, settings.worker_lease_seconds, settings.worker_concurrency) if sessions else None
    # 独立 MCP 只向平台队列投递，业务库由 Worker 持有。这里仅能核对注册的能力。
    capabilities = register_capabilities(CapabilityRegistry(), settings, {}, platform_sessions=sessions, relay_only=True)
    service = ReadToolService(sessions, repository, enabled=settings.mcp_enabled, settings=settings,
                              capabilities=capabilities)
    resource_service = ResourceService(sessions, enabled=settings.mcp_enabled)
    prompt_service = PromptService(sessions, enabled=settings.mcp_enabled)

    async def list_tools(context, params):
        try:
            async with asyncio.timeout(10):
                tools = await service.list_tools(authorization_context.get())
            return types.ListToolsResult(tools=[types.Tool.model_validate(tool) for tool in tools])
        except PlatformError as error:
            raise MCPError(-32000, error.message, {"code": error.code}) from None
        except Exception:
            raise MCPError(-32603, "工具目录暂不可读取。") from None

    async def call_tool(context, params):
        try:
            result = await service.call_tool(authorization_context.get(), params.name, params.arguments or {})
            return types.CallToolResult(content=[types.TextContent(type="text", text=json.dumps(result, ensure_ascii=False))], structured_content=result)
        except PlatformError as error:
            return types.CallToolResult(is_error=True, content=[types.TextContent(type="text", text=json.dumps({"error": {"code": error.code, "message": error.message}}, ensure_ascii=False))])
        except Exception:
            return types.CallToolResult(is_error=True, content=[types.TextContent(type="text", text=json.dumps({"error": {"code": "MCP_TOOL_UNAVAILABLE", "message": "工具读取暂不可用。"}}, ensure_ascii=False))])

    async def list_resources(context, params):
        try:
            async with asyncio.timeout(10):
                items = await resource_service.list_resources(authorization_context.get())
            return types.ListResourcesResult(resources=[types.Resource.model_validate(item) for item in items])
        except PlatformError as error:
            raise MCPError(-32000, error.message, {"code": error.code}) from None
        except Exception:
            raise MCPError(-32603, "资源目录暂不可读取。") from None

    async def read_resource(context, params):
        try:
            async with asyncio.timeout(15):
                mime_type, text = await resource_service.read_resource(authorization_context.get(), str(params.uri))
            return types.ReadResourceResult(contents=[types.TextResourceContents(uri=params.uri, mimeType=mime_type, text=text)])
        except PlatformError as error:
            raise MCPError(-32000, error.message, {"code": error.code}) from None
        except Exception:
            raise MCPError(-32603, "资源内容暂不可读取。") from None

    async def list_prompts(context, params):
        try:
            async with asyncio.timeout(10):
                items = await prompt_service.list_prompts(authorization_context.get())
            return types.ListPromptsResult(prompts=[types.Prompt.model_validate(item) for item in items])
        except PlatformError as error:
            raise MCPError(-32000, error.message, {"code": error.code}) from None
        except Exception:
            raise MCPError(-32603, "提示词目录暂不可读取。") from None

    async def get_prompt(context, params):
        try:
            async with asyncio.timeout(10):
                result = await prompt_service.get_prompt(authorization_context.get(), params.name, params.arguments)
            return types.GetPromptResult.model_validate(result)
        except PlatformError as error:
            raise MCPError(-32000, error.message, {"code": error.code}) from None
        except Exception:
            raise MCPError(-32603, "提示词模板暂不可读取。") from None

    server = Server(
        "zhanggui",
        version="1.1.0",
        on_list_tools=list_tools,
        on_call_tool=call_tool,
        on_list_resources=list_resources,
        on_read_resource=read_resource,
        on_list_prompts=list_prompts,
        on_get_prompt=get_prompt,
    )
    transport = server.streamable_http_app(streamable_http_path="/mcp", json_response=True,
                                           stateless_http=True, max_request_body_size=32768)

    @asynccontextmanager
    async def lifespan(app):
        try:
            async with transport.router.lifespan_context(transport):
                yield
        finally:
            if engine is not None:
                await engine.dispose()

    application = Starlette(routes=[Mount("/", app=transport)], lifespan=lifespan)
    return LocalAuthentication(application, sessions, enabled=settings.mcp_enabled,
                               container_gateway=settings.mcp_container_gateway)


class LocalAuthentication:
    def __init__(self, app, sessions, *, enabled, container_gateway=None):
        self.app = app
        self.sessions = sessions
        self.enabled = enabled
        self.active = 0
        self.windows = {}
        self.container_gateway = ip_address(str(container_gateway)) if container_gateway is not None else None
        if self.container_gateway is not None and not any(self.container_gateway in ip_network(network)
                for network in ("10.0.0.0/8", "172.16.0.0/12", "192.168.0.0/16")):
            raise ValueError("MCP container gateway must be an explicitly configured private IPv4 address")

    async def __call__(self, scope, receive, send):
        if scope["type"] != "http":
            await self.app(scope, receive, send)
            return
        token = None
        admitted = False
        dispatched = False
        try:
            peer = scope.get("client")
            peer_address = ip_address(peer[0]) if peer else None
            if peer_address is None or not (peer_address.is_loopback or peer_address == self.container_gateway):
                raise PlatformError("MCP_LOCAL_ONLY", "当前MCP仅允许本机连接。", 403)
            if scope.get("path") != "/mcp" or scope.get("method") != "POST":
                raise PlatformError("MCP_ENDPOINT_UNAVAILABLE", "此MCP入口不支持该路径或方法。", 404)
            headers = scope.get("headers", [])
            if any(key.lower() == b"origin" for key, value in headers):
                raise PlatformError("MCP_BROWSER_ORIGIN_DENIED", "机器入口不接受浏览器跨域请求。", 403)
            credentials = [value.decode("latin-1") for key, value in headers if key.lower() == b"authorization"]
            authorization = credentials[0] if len(credentials) == 1 else None
            if self.active >= 4:
                raise PlatformError("MCP_RATE_LIMITED", "MCP请求并发超过上限。", 429)
            self.active += 1
            admitted = True
            async with asyncio.timeout(10):
                principal = await authenticate(authorization, self.sessions, enabled=self.enabled)
            now = time.monotonic()
            self.windows = {key: value for key, value in self.windows.items() if now - value[0] < 60}
            started, count = self.windows.get(principal.credential_id, (now, 0))
            if count >= 60 or (principal.credential_id not in self.windows and len(self.windows) >= 4096):
                raise PlatformError("MCP_RATE_LIMITED", "MCP读取频率或并发超过上限。", 429)
            self.windows[principal.credential_id] = (started, count + 1)
            token = authorization_context.set(authorization)
            async def send_private(message):
                if message["type"] == "http.response.start":
                    message = {**message, "headers": [(key, value) for key, value in message.get("headers", [])
                                                      if key.lower() != b"cache-control"] + [(b"cache-control", b"no-store")]}
                await send(message)

            dispatched = True
            await self.app(scope, receive, send_private)
        except (PlatformError, TimeoutError, ValueError) as error:
            if dispatched:
                raise
            if not isinstance(error, PlatformError):
                error = PlatformError("MCP_REQUEST_UNAVAILABLE", "MCP请求暂不可处理。", 503)
            await JSONResponse({"error": {"code": error.code, "message": error.message}}, status_code=error.status_code,
                               headers={"Cache-Control": "no-store"})(scope, receive, send)
        finally:
            if token is not None:
                authorization_context.reset(token)
            if admitted:
                self.active -= 1


def main():
    import uvicorn

    settings = load_settings()
    if settings.mcp_container_gateway is not None and not Path("/.dockerenv").is_file():
        raise RuntimeError("MCP container gateway mode is restricted to Docker")
    uvicorn.run("zhanggui.mcp.server:create_app", factory=True,
                host="0.0.0.0" if settings.mcp_container_gateway is not None else "127.0.0.1", port=8011,
                proxy_headers=False, access_log=False)


if __name__ == "__main__":
    main()
