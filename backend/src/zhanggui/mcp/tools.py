import asyncio
import json
import logging
import time
import uuid
from dataclasses import dataclass
from typing import Any
from urllib.parse import urlencode
from uuid import UUID

from pydantic import BaseModel, Field, ValidationError
from sqlalchemy import select
from sqlalchemy.exc import SQLAlchemyError

from zhanggui.api.schemas import CreateRunRequest, CreateSessionRequest, SubmitInputRequest
from zhanggui.capabilities.registry import RunMode
from zhanggui.catalog.application import read_catalog
from zhanggui.catalog.comparison import CompareSkusRequest, load_and_compare_skus
from zhanggui.catalog.schemas import Identifier, ShelfQuery, StrictModel
from zhanggui.core.config import load_settings
from zhanggui.core.errors import PlatformError
from zhanggui.knowledge.figures import ticket as figure_ticket, unavailable as figure_unavailable
from zhanggui.knowledge.ingestion.models import KnowledgeFigureAsset
from zhanggui.knowledge.ingestion.repository import IngestionRepository
from zhanggui.knowledge.originals import authorize_evidence, authorize_original
from zhanggui.mcp.authentication import authenticate
from zhanggui.mcp.models import McpAuditLog
from zhanggui.storage.models import utc_now_naive
from zhanggui.unified.repository import CaseRepository
from zhanggui.mcp.policy import (
    ensure_non_monetary_analytics_query,
    ensure_non_monetary_mcp_query,
    ensure_non_monetary_result,
)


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


class ServiceCaseInput(StrictModel):
    session_id: str = Field(min_length=1, max_length=36)
    idempotency_key: str = Field(min_length=1, max_length=128)
    catalog_sku_hint: Identifier | None = None


class McpCreateRunRequest(CreateRunRequest):
    session_id: str = Field(min_length=1, max_length=36)


class McpSubmitInputRequest(SubmitInputRequest):
    session_id: str = Field(min_length=1, max_length=36)


class KnowledgeListDocumentsInput(StrictModel):
    limit: int = Field(20, ge=1, le=100)
    offset: int = Field(0, ge=0, le=10000)
    query: str | None = Field(None, max_length=120)


class KnowledgeOriginalAccessInput(StrictModel):
    document_id: str = Field(pattern=r"^[0-9a-f]{64}$")
    revision_id: str = Field(pattern=r"^[0-9a-f]{64}$")
    run_id: str = Field(pattern=r"^[A-Za-z0-9_-]{1,128}$")
    page: int | None = Field(None, ge=1, le=10000)


class KnowledgeFigureInput(StrictModel):
    figure_id: str = Field(pattern=r"^[0-9a-f]{64}$")
    run_id: str = Field(pattern=r"^[A-Za-z0-9_-]{1,128}$")


@dataclass(frozen=True, slots=True)
class ToolDefinition:
    name: str
    description: str
    scope: str
    arguments: type[BaseModel]
    read_only: bool = True


TOOLS = (
    ToolDefinition("catalog_list_categories", "读取现有商品类目及属性定义。", "catalog.read", CategoryInput),
    ToolDefinition("catalog_search", "按现有筛选规则分页查询商品。", "catalog.read", ShelfQuery),
    ToolDefinition("catalog_get_sku", "读取商品事实与规格，不提供知识原件。", "catalog.read", SkuInput),
    ToolDefinition("catalog_get_documents", "读取商品资料关联，不授予原件访问权限。", "catalog.read", SkuInput),
    ToolDefinition("catalog_compare_skus", "对 2 至 4 个同类商品型号执行确定性规格差异比对与物理单位归一化。", "catalog.read", CompareSkusRequest),
    ToolDefinition("platform_list_sessions", "分页读取凭据所有者的会话标题和状态元数据。", "platform.self.read", SessionsInput),
    ToolDefinition("platform_get_run", "读取本人任务状态；本阶段不返回回答、错误详情或证据链接。", "platform.self.read", RunInput),
    ToolDefinition("ai_create_session", "为掌柜智元 AI 服务创建一个本人会话。", "ai.submit", CreateSessionRequest, False),
    ToolDefinition("ai_create_service_case", "创建本人范围内的客服只读咨询上下文。", "ai.service.read", ServiceCaseInput, False),
    ToolDefinition("ai_submit_task", "提交知识问答、商品咨询、经营问数或客服只读咨询任务。", "ai.submit", McpCreateRunRequest, False),
    ToolDefinition("ai_get_task", "读取本人 AI 任务的状态、结果和错误信息。", "ai.result.read", RunInput),
    ToolDefinition("ai_submit_input", "向本人处于等待输入状态的 AI 任务提交澄清信息。", "ai.submit", McpSubmitInputRequest, False),
    ToolDefinition("ai_cancel_task", "取消本人尚未完成的 AI 任务。", "ai.submit", RunInput, False),
    ToolDefinition("knowledge_list_documents", "分页读取已发布归档知识文档的元数据列表。", "knowledge.original.read", KnowledgeListDocumentsInput),
    ToolDefinition("knowledge_get_original_access", "校验归属与发布状态后返回知识文档原件的受控只读访问句柄与元数据。", "knowledge.original.read", KnowledgeOriginalAccessInput),
    ToolDefinition("knowledge_get_figure", "校验任务与证据归属后返回知识图示的元数据与短时效预签名访问链接。", "knowledge.figure.read", KnowledgeFigureInput),
)


class ReadToolService:
    def __init__(self, sessions, repository, *, enabled: bool = False, case_repository=None,
                 settings=None, customer_session_factory=None, capabilities=None):
        self.sessions = sessions
        self.repository = repository
        self.case_repository = case_repository or (CaseRepository(sessions) if sessions is not None else None)
        self.enabled = enabled
        self.settings = settings
        self.customer_session_factory = customer_session_factory
        self.capabilities = capabilities

    async def list_tools(self, authorization: str | None) -> list[dict[str, Any]]:
        principal = await authenticate(authorization, self.sessions, enabled=self.enabled)
        return [{"name": tool.name, "description": tool.description,
                 "inputSchema": tool.arguments.model_json_schema(),
                 "annotations": {"readOnlyHint": tool.read_only, "destructiveHint": False}}
                for tool in TOOLS if tool.scope in principal.scopes]

    async def call_tool(self, authorization: str | None, name: str, arguments: dict[str, Any]) -> dict[str, Any]:
        started = time.monotonic()
        outcome = "failed"
        error_code = None
        audit_context: dict[str, str] = {}
        try:
            async with asyncio.timeout(15):
                result = await self._call(authorization, name, arguments, audit_context)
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
            duration_ms = round((time.monotonic() - started) * 1000, 2)
            logger.info("mcp.tool.finished", extra={
                "step": name if name in {tool.name for tool in TOOLS} else "unknown",
                "outcome": outcome, "error_code": error_code,
                "duration_ms": duration_ms,
            })
            if audit_context.get("owner_id") and audit_context.get("credential_id") and self.sessions is not None:
                await self._record_audit(
                    owner_id=audit_context["owner_id"],
                    credential_id=audit_context["credential_id"],
                    tool_name=audit_context.get("tool_name", name[:80]),
                    scope=audit_context.get("scope", "unknown"),
                    outcome=outcome,
                    error_code=error_code,
                    duration_ms=duration_ms,
                )

    async def _record_audit(self, *, owner_id: str, credential_id: str, tool_name: str, scope: str,
                            outcome: str, error_code: str | None, duration_ms: float) -> None:
        try:
            async with self.sessions() as session:
                session.add(McpAuditLog(
                    id=uuid.uuid4().hex,
                    owner_id=owner_id,
                    credential_id=credential_id,
                    tool_name=tool_name[:80],
                    scope=scope[:48],
                    outcome=outcome[:24],
                    error_code=error_code[:64] if error_code else None,
                    duration_ms=duration_ms,
                    created_at=utc_now_naive(),
                ))
                await session.commit()
        except Exception:
            logger.debug("mcp.audit.write_skipped", extra={"tool_name": tool_name, "outcome": outcome})

    async def _call(self, authorization, name, arguments, audit_context: dict[str, str]):
        principal = await authenticate(authorization, self.sessions, enabled=self.enabled)
        audit_context["owner_id"] = principal.owner_id
        audit_context["credential_id"] = principal.credential_id
        tool = next((item for item in TOOLS if item.name == name), None)
        if tool is None:
            raise PlatformError("MCP_TOOL_NOT_FOUND", "工具不存在或尚未开放。", 404)
        audit_context["tool_name"] = tool.name
        audit_context["scope"] = tool.scope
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
                    result = await read_catalog(session, "list_skus", payload, payload.summary_attributes, owner_id=principal.owner_id)
                elif name == "catalog_get_sku":
                    result = await read_catalog(session, "get_sku", payload.sku_id, owner_id=principal.owner_id)
                elif name == "catalog_compare_skus":
                    _, result = await load_and_compare_skus(session, payload.sku_ids, owner_id=principal.owner_id)
                else:
                    result = await read_catalog(session, "documents", payload.sku_id, owner_id=principal.owner_id)
        elif name in {"platform_list_sessions", "platform_get_run"}:
            if self.repository is None:
                raise PlatformError("MCP_DEPENDENCY_UNAVAILABLE", "工具数据暂不可读取。", 503)
            if name == "platform_list_sessions":
                result = await self.repository.list_sessions(principal.owner_id, payload.limit, payload.cursor)
            else:
                record = await self.repository.get_run(principal.owner_id, str(payload.run_id))
                result = {"run_id": record.id, "session_id": record.session_id, "mode": record.mode,
                          "status": record.status, "created_at": record.created_at.isoformat(),
                          "attempt": record.attempt, "last_event_sequence": record.last_event_sequence}
        elif name in {"knowledge_list_documents", "knowledge_get_original_access", "knowledge_get_figure"}:
            result = await self._call_knowledge_evidence(principal, name, payload)
        else:
            result = await self._call_ai(principal, name, payload)
        if len(json.dumps(result, ensure_ascii=False).encode()) > 262144:
            raise PlatformError("MCP_OUTPUT_LIMIT", "结果超过单次读取上限，请缩小查询范围。", 422)
        return result

    async def _call_knowledge_evidence(self, principal, name: str, payload: BaseModel) -> dict[str, Any]:
        if self.sessions is None:
            raise PlatformError("MCP_DEPENDENCY_UNAVAILABLE", "知识库元数据暂不可读取。", 503)
        settings = self.settings or load_settings()
        if name == "knowledge_list_documents":
            ensure_non_monetary_mcp_query(payload.query or "")
            repo = IngestionRepository(self.sessions)
            listing = await repo.list_documents(limit=payload.limit, offset=payload.offset, status="published",
                                                reader=principal.owner_id, q=payload.query)
            items = listing.get("items", []) if isinstance(listing, dict) else []
            filtered = []
            for item in items:
                title = str(item.get("title") or item.get("name") or "")
                filtered.append({
                    "document_id": item.get("id"),
                    "title": title,
                    "published_revision_id": item.get("published_revision_id"),
                    "page_count": item.get("page_count"),
                    "published_at": item.get("published_at"),
                })
            ensure_non_monetary_result(filtered)
            return {"items": filtered, "total": listing.get("total", len(filtered)),
                    "limit": payload.limit, "offset": payload.offset}
        if name == "knowledge_get_original_access":
            await authorize_original(
                settings, self.sessions, self.customer_session_factory,
                principal.owner_id, payload.document_id, payload.revision_id, payload.run_id,
            )
            repo = IngestionRepository(self.sessions)
            doc = await repo.get_document(payload.document_id, reader=principal.owner_id)
            if doc["published_revision_id"] != payload.revision_id:
                raise PlatformError("RESOURCE_NOT_FOUND", "未找到这份知识文档。", 404)
            query = urlencode({"revision_id": payload.revision_id, "run_id": payload.run_id})
            result = {
                "document_id": payload.document_id,
                "revision_id": payload.revision_id,
                "title": doc.get("title") or doc.get("name"),
                "page_count": doc.get("page_count"),
                "requested_page": payload.page,
                "sha256": doc["id"],
                "access_mode": "controlled_readonly_endpoint",
                "original_path": f"/api/v1/knowledge/documents/{payload.document_id}/original?{query}",
                "note": "仅返回受控只读访问句柄与元数据，不内联原始文件字节流。",
            }
            ensure_non_monetary_result(result)
            return result
        if name == "knowledge_get_figure":
            if not settings.knowledge_governance_read_enabled or not settings.knowledge_figures_enabled:
                raise figure_unavailable()
            async with self.sessions() as session:
                asset = await session.get(KnowledgeFigureAsset, payload.figure_id)
                if asset is None or asset.status != "active":
                    raise figure_unavailable()
            await authorize_evidence(
                settings, self.sessions, self.customer_session_factory,
                principal.owner_id, asset.document_id, asset.revision_id, payload.run_id, figure=asset,
            )
            signed = figure_ticket(settings, payload.figure_id, payload.run_id, principal.owner_id)
            result = {
                "figure_id": asset.id,
                "document_id": asset.document_id,
                "revision_id": asset.revision_id,
                "page": asset.page_number,
                "caption": asset.caption,
                "mime_type": asset.mime_type,
                "access_mode": "short_lived_signed_url",
                "ticket": signed,
            }
            ensure_non_monetary_result(result)
            return result
        raise PlatformError("MCP_TOOL_NOT_FOUND", "工具不存在或尚未开放。", 404)

    async def _call_ai(self, principal, name: str, payload: BaseModel) -> dict[str, Any]:
        owner_id = principal.owner_id
        if self.repository is None:
            raise PlatformError("MCP_DEPENDENCY_UNAVAILABLE", "AI任务数据暂不可用。", 503)
        if name == "ai_create_session":
            if payload.mode == RunMode.AUTO and "ai.service.read" in principal.scopes:
                principal.require("ai.service.read")
            else:
                principal.require(_scope_for_mode(payload.mode))
            record = await self.repository.create_session(owner_id, payload.mode)
            return {"session_id": record.id, "mode": record.mode, "version": record.version}
        if name == "ai_create_service_case":
            principal.require("ai.service.read")
            if self.case_repository is None:
                raise PlatformError("MCP_DEPENDENCY_UNAVAILABLE", "客服服务暂不可用。", 503)
            session_record = await self.repository.get_session(owner_id, payload.session_id)
            if session_record.mode != RunMode.AUTO.value:
                raise PlatformError("CASE_MODE_CONFLICT", "统一客服上下文只能绑定自动路由会话。", 409)
            return await self.case_repository.create(owner_id, payload.session_id, payload.idempotency_key,
                                                     payload.catalog_sku_hint)
        if name == "ai_submit_task":
            if payload.mode == RunMode.SERVICE and not payload.case_id:
                raise PlatformError("CASE_REQUIRED", "客服咨询需要先创建服务上下文。", 422)
            if payload.mode == RunMode.KNOWLEDGE:
                principal.require("ai.knowledge.read")
                ensure_non_monetary_mcp_query(payload.query)
            elif payload.mode == RunMode.ANALYTICS:
                principal.require("ai.analytics.read")
                _ensure_non_monetary_analytics_query(payload.query)
            elif payload.mode == RunMode.SERVICE:
                principal.require("ai.service.read")
            elif payload.mode == RunMode.AUTO:
                if payload.case_id is not None:
                    principal.require("ai.service.read")
                else:
                    if payload.catalog_context is None:
                        raise PlatformError("MCP_MODE_UNSUPPORTED", "MCP 自动路由需要商品上下文或客服服务上下文。", 422)
                    principal.require("ai.knowledge.read")
            elif payload.catalog_context is not None:
                raise PlatformError("MCP_ARGUMENTS_INVALID", "商品目录上下文只能与 auto 模式配合。", 422)
            ensure_non_monetary_mcp_query(payload.query)
            capability_id = {
                "auto": "orchestration.auto",
                "knowledge": "knowledge.query",
                "analytics": "analytics.query",
                "service": "customer_service.turn",
            }[payload.mode.value]
            input_value = {"query": payload.query, "artifact_ids": payload.artifact_ids,
                           "mcp_request": {"non_monetary_analytics": payload.mode in {RunMode.ANALYTICS, RunMode.AUTO}}}
            if payload.catalog_context is not None:
                input_value["catalog_context"] = payload.catalog_context.request_value()
            if payload.case_id:
                input_value.update({"case_id": payload.case_id, "expected_case_version": payload.expected_case_version})
            record, _ = await self.repository.create_run(
                owner_id=owner_id, session_id=payload.session_id, mode=payload.mode,
                capability_id=capability_id, input_value=input_value, idempotency_key=payload.idempotency_key,
            )
            return {"run_id": record.id, "session_id": record.session_id, "mode": record.mode, "status": record.status}
        if name == "ai_get_task":
            record = await self.repository.get_run(owner_id, str(payload.run_id))
            _require_run_scopes(principal, record)
            ensure_non_monetary_result(record.result_json)
            ensure_non_monetary_result(record.error_json)
            return {
                "run_id": record.id, "session_id": record.session_id, "mode": record.mode,
                "status": record.status, "result": record.result_json, "error": record.error_json,
                "created_at": record.created_at.isoformat(), "attempt": record.attempt,
                "last_event_sequence": record.last_event_sequence,
            }
        if name == "ai_submit_input":
            latest = await self.repository.input_target(owner_id, payload.session_id, payload.idempotency_key)
            _require_run_scopes(principal, latest, payload.text)
            ensure_non_monetary_mcp_query(latest.input_json.get("query", ""))
            ensure_non_monetary_mcp_query(payload.text)
            record, _ = await self.repository.create_input_run(
                owner_id=owner_id, session_id=payload.session_id, interaction_id=payload.interaction_id,
                interaction_version=payload.interaction_version, text=payload.text,
                idempotency_key=payload.idempotency_key, case_id=payload.case_id,
                expected_case_version=payload.expected_case_version,
                expected_capability_id=latest.capability_id,
                capabilities=self.capabilities,
            )
            return {"run_id": record.id, "session_id": record.session_id, "mode": record.mode, "status": record.status}
        if name == "ai_cancel_task":
            record = await self.repository.get_run(owner_id, str(payload.run_id))
            _require_run_scopes(principal, record)
            record = await self.repository.cancel_run(owner_id, str(payload.run_id))
            return {"run_id": record.id, "status": record.status}
        raise PlatformError("MCP_TOOL_NOT_FOUND", "工具不存在或尚未开放。", 404)


def _ensure_non_monetary_analytics_query(query: str) -> None:
    ensure_non_monetary_analytics_query(query)


def _require_run_scopes(principal, record, answer=None):
    principal.require(_scope_for_run(record))
    if record.capability_id != "orchestration.auto" or record.input_json.get("case_id"):
        return
    # 普通工作台的组合任务还须具备实际分支权限，包含待续办的兄弟分支。
    result = record.result_json or {}
    pending = record.input_json.get("pending_action") or {}
    goals = {item.get("goal") for item in result.get("outcomes", [])}
    if pending.get("kind") == "auto_dispatch":
        from zhanggui.orchestration.auto_router import validate_dispatch
        validate_dispatch(pending)
        goals.update(pending["route"]["targets"])
    if pending.get("kind") == "auto_route_choice":
        goals.add(record.input_json.get("answer") or answer)
    if "service" in goals or record.input_json.get("service"):
        principal.require("ai.service.read")
    if "analytics" in goals:
        principal.require("ai.analytics.read")


def _scope_for_run(record) -> str:
    input_json = getattr(record, "input_json", {}) or {}
    if record.capability_id == "orchestration.auto" and input_json.get("case_id"):
        return "ai.service.read"
    return _scope_for_capability(record.capability_id)


def _scope_for_mode(mode: RunMode) -> str:
    return _scope_for_capability({
        RunMode.AUTO: "orchestration.auto",
        RunMode.KNOWLEDGE: "knowledge.query",
        RunMode.ANALYTICS: "analytics.query",
        RunMode.SERVICE: "customer_service.turn",
    }[mode])


def _scope_for_capability(capability_id: str) -> str:
    scopes = {
        "orchestration.auto": "ai.knowledge.read",
        "knowledge.query": "ai.knowledge.read",
        "analytics.query": "ai.analytics.read",
        "customer_service.turn": "ai.service.read",
    }
    scope = scopes.get(capability_id)
    if scope is None:
        raise PlatformError("MCP_SCOPE_REQUIRED", "当前凭据不允许访问此任务能力。", 403)
    return scope
