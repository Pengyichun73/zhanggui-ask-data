import asyncio
import json
import logging
import time
from dataclasses import dataclass
from typing import Any
from uuid import UUID

from pydantic import BaseModel, Field, ValidationError
from sqlalchemy.exc import SQLAlchemyError

from zhanggui.catalog.application import read_catalog
from zhanggui.catalog.schemas import Identifier, ShelfQuery, StrictModel
from zhanggui.core.errors import PlatformError
from zhanggui.mcp.authentication import authenticate


logger = logging.getLogger(__name__)


class CategoryInput(StrictModel):
    domain: Identifier | None = None


class SkuInput(StrictModel):
    sku_id: Identifier


class SessionsInput(StrictModel):
    limit: int = Field(20, ge=1, le=100)
    cursor: str | None = Field(None, max_length=1024)


class RunInput(StrictModel):
    run_id: UUID


@dataclass(frozen=True, slots=True)
class ToolDefinition:
    name: str
    description: str
    scope: str
    arguments: type[BaseModel]


TOOLS = (
    ToolDefinition("catalog_list_categories", "读取现有商品类目及属性定义。", "catalog.read", CategoryInput),
    ToolDefinition("catalog_search", "按现有筛选规则分页查询商品。", "catalog.read", ShelfQuery),
    ToolDefinition("catalog_get_sku", "读取商品事实与规格，不提供知识原件。", "catalog.read", SkuInput),
    ToolDefinition("catalog_get_documents", "读取商品资料关联，不授予原件访问权限。", "catalog.read", SkuInput),
    ToolDefinition("platform_list_sessions", "分页读取凭据所有者的会话标题和状态元数据。", "platform.self.read", SessionsInput),
    ToolDefinition("platform_get_run", "读取本人任务状态；本阶段不返回回答、错误详情或证据链接。", "platform.self.read", RunInput),
)


class ReadToolService:
    def __init__(self, sessions, repository, *, enabled: bool = False):
        self.sessions = sessions
        self.repository = repository
        self.enabled = enabled

    async def list_tools(self, authorization: str | None) -> list[dict[str, Any]]:
        principal = await authenticate(authorization, self.sessions, enabled=self.enabled)
        return [{"name": tool.name, "description": tool.description,
                 "inputSchema": tool.arguments.model_json_schema(),
                 "annotations": {"readOnlyHint": True, "destructiveHint": False}}
                for tool in TOOLS if tool.scope in principal.scopes]

    async def call_tool(self, authorization: str | None, name: str, arguments: dict[str, Any]) -> dict[str, Any]:
        started = time.monotonic()
        outcome = "failed"
        error_code = None
        try:
            async with asyncio.timeout(15):
                result = await self._call(authorization, name, arguments)
                outcome = "completed"
                return result
        except TimeoutError:
            error_code = "MCP_TOOL_TIMEOUT"
            raise PlatformError("MCP_TOOL_TIMEOUT", "工具读取超时，请稍后重试。", 504) from None
        except SQLAlchemyError:
            error_code = "MCP_DEPENDENCY_UNAVAILABLE"
            raise PlatformError("MCP_DEPENDENCY_UNAVAILABLE", "工具数据暂不可读取。", 503) from None
        except PlatformError as error:
            error_code = error.code
            raise
        except asyncio.CancelledError:
            outcome = "cancelled"
            raise
        finally:
            logger.info("mcp.tool.finished", extra={
                "step": name if name in {tool.name for tool in TOOLS} else "unknown",
                "outcome": outcome, "error_code": error_code,
                "duration_ms": round((time.monotonic() - started) * 1000, 2),
            })

    async def _call(self, authorization, name, arguments):
        principal = await authenticate(authorization, self.sessions, enabled=self.enabled)
        tool = next((item for item in TOOLS if item.name == name), None)
        if tool is None:
            raise PlatformError("MCP_TOOL_NOT_FOUND", "工具不存在或尚未开放。", 404)
        principal.require(tool.scope)
        try:
            if not isinstance(arguments, dict) or len(json.dumps(arguments, ensure_ascii=False).encode()) > 16384:
                raise ValueError("Invalid arguments")
            payload = tool.arguments.model_validate(arguments)
        except (ValidationError, ValueError, TypeError, OverflowError, RecursionError):
            raise PlatformError("MCP_ARGUMENTS_INVALID", "工具参数无效，请参照工具目录。", 422) from None
        if tool.scope == "catalog.read":
            async with self.sessions() as session:
                if name == "catalog_list_categories":
                    result = await read_catalog(session, "categories", payload.domain)
                elif name == "catalog_search":
                    result = await read_catalog(session, "list_skus", payload, payload.summary_attributes)
                elif name == "catalog_get_sku":
                    result = await read_catalog(session, "get_sku", payload.sku_id)
                else:
                    result = await read_catalog(session, "documents", payload.sku_id)
        else:
            if self.repository is None:
                raise PlatformError("MCP_DEPENDENCY_UNAVAILABLE", "工具数据暂不可读取。", 503)
            if name == "platform_list_sessions":
                result = await self.repository.list_sessions(principal.owner_id, payload.limit, payload.cursor)
            else:
                record = await self.repository.get_run(principal.owner_id, str(payload.run_id))
                result = {"run_id": record.id, "session_id": record.session_id, "mode": record.mode,
                          "status": record.status, "created_at": record.created_at.isoformat(),
                          "attempt": record.attempt, "last_event_sequence": record.last_event_sequence}
        if len(json.dumps(result, ensure_ascii=False).encode()) > 262144:
            raise PlatformError("MCP_OUTPUT_LIMIT", "结果超过单次读取上限，请缩小查询范围。", 422)
        return result
