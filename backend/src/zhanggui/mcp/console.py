import asyncio
import time

from zhanggui.core.errors import PlatformError
from zhanggui.mcp.authentication import authenticate
from zhanggui.mcp.tools import ReadToolService


class ConsoleReader:
    def __init__(self, sessions, repository, *, enabled, settings=None, customer_session_factory=None, capabilities=None):
        self.sessions = sessions
        self.enabled = enabled
        self.service = ReadToolService(
            sessions, repository, enabled=enabled,
            settings=settings, customer_session_factory=customer_session_factory, capabilities=capabilities,
        )
        self.active = 0
        self.windows = {}

    async def call(self, owner, authorization, name, arguments):
        if self.active >= 4:
            raise PlatformError("MCP_RATE_LIMITED", "MCP控制台并发超过上限。", 429)
        self.active += 1
        try:
            async with asyncio.timeout(10):
                principal = await authenticate(authorization, self.sessions, enabled=self.enabled)
            if principal.owner_id != owner:
                raise PlatformError("MCP_CREDENTIAL_OWNER_MISMATCH", "仅可使用本人接入凭据。", 403)
            now = time.monotonic()
            self.windows = {key: value for key, value in self.windows.items() if now - value[0] < 60}
            started, count = self.windows.get(principal.credential_id, (now, 0))
            if count >= 60 or (principal.credential_id not in self.windows and len(self.windows) >= 4096):
                raise PlatformError("MCP_RATE_LIMITED", "MCP控制台读取频率超过上限。", 429)
            self.windows[principal.credential_id] = (started, count + 1)
            return await self.service.call_tool(authorization, name, arguments)
        except TimeoutError:
            raise PlatformError("MCP_AUTHENTICATION_UNAVAILABLE", "MCP身份校验超时。", 503) from None
        finally:
            self.active -= 1
