from __future__ import annotations

import asyncio
import re
import uuid
from typing import Any, Literal

from pydantic import BaseModel, ConfigDict, Field, model_validator

from zhanggui.analytics.deterministic import parse_query
from zhanggui.core.errors import PlatformError
from zhanggui.core.prompts import render_prompt
from zhanggui.orchestration.citations import citation_key, remap_references
from zhanggui.orchestration.decision import needs_review
from zhanggui.orchestration.delivery import bind_delivery, reset_delivery
from zhanggui.orchestration.harness import invocation_config, publish_progress
from zhanggui.orchestration.models import build_llm
from zhanggui.service.routing import ensure_readonly_request, selected_goals

Goal = Literal["knowledge", "analytics", "service"]
GOAL_LABELS = {"knowledge": "知识问答", "analytics": "智能问数", "service": "只读客服"}
RESULT_LABELS = {"succeeded": "已返回", "awaiting_input": "待补充", "insufficient_evidence": "待核对", "failed": "执行失败"}
GOAL_CAPABILITIES = {"knowledge": "knowledge.query", "analytics": "analytics.query", "service": "customer_service.turn"}
COMPOSITE_MARKERS = ("同时", "分别", "并且", "另外", "还要", "以及", "再查", "再看", "并")
_COMPOSITE_SPLIT = re.compile(
    r"(?:同时|并且|另外|以及|还要|再查|再看|顺便|顺带|然后看|并帮我|并查看|同时看下|并)(?=\s*[，,:：]?\s*(?:请|帮我|只|统计|查询|查看|检查|分析|了解|告诉|说明|提供|获取|看下|看看|问一下|查一下|核对|推荐))"
)


def validate_dispatch(pending: dict[str, Any]) -> None:
    """受理与执行共用同一份续办条件，缺少原分支时不消费待办。"""
    route = pending.get("route")
    targets = route.get("targets") if isinstance(route, dict) else None
    current = pending.get("current_goal")
    if (not isinstance(targets, list) or current not in targets
            or not isinstance(pending.get("pending_action"), dict)
            or len(targets) > 3 or any(not isinstance(g, str) or g not in GOAL_LABELS for g in targets)
            or len(set(targets)) != len(targets)):
        raise PlatformError("STALE_INPUT", "待续办的路由目标已变化，请重新读取任务。", 409)
    retained = pending.get("retained", {})
    if (not isinstance(retained, dict) or set(retained) != set(targets) - {current}
            or any(not isinstance(item, dict) or item.get("goal") != goal for goal, item in retained.items())):
        raise PlatformError("STALE_INPUT", "多目标查询缺少原有结果，请重新发起查询。", 409)


class RouteDraft(BaseModel):
    model_config = ConfigDict(extra="forbid")
    goals: list[Goal] = Field(min_length=1, max_length=3)
    confidence: float = Field(ge=0, le=1)
    needs_clarification: bool = False
    question: str | None = Field(None, max_length=240)

    @model_validator(mode="after")
    def unique_goals(self):
        if len(set(self.goals)) != len(self.goals):
            raise ValueError("目标不能重复")
        return self


def _signals(query: str) -> list[str]:
    # 已批准的纯聚合语句优先识别，避免把“查询订单数”当成本人查单。
    if parse_query(query) is not None:
        return ["analytics"]
    goals: list[str] = []
    service_goals = selected_goals(query)
    service_requested = bool(
        service_goals.intersection({"logistics", "eligibility"})
        or "order" in service_goals and re.search(r"(?:本人|我的|购买|订单号|订单详情|订单状态|哪笔订单|查订单|查询订单)", query)
    )
    if service_requested:
        goals.append("service")
    if re.search(r"(?:GMV|AOV|客单价|销售总?额|订单数量?|订单记录数|销售数量|经营统计|按.{0,8}(?:地区|月份|日期|品牌).{0,8}(?:统计|汇总|查询))", query, re.I):
        goals.append("analytics")
    knowledge_hit = bool(re.search(
        r"(?:手册|说明书|使用指南|规格|参数|接口|端口|网口|兼容|故障|排查|怎么用|如何使用|如何设置|复位|恢复出厂|替代型号|升级方案|为什么.{0,8}(?:黑屏|断网|无法))",
        query,
    ))
    if knowledge_hit and (not service_requested or any(m in query for m in (*COMPOSITE_MARKERS, "顺便", "顺带", "并帮我", "并查看", "同时看下", "然后看"))):
        goals.append("knowledge")
    return list(dict.fromkeys(goals))


def _segments(query: str) -> list[tuple[str, str]] | None:
    parts = [part.strip(" ，,。；;、:") for part in _COMPOSITE_SPLIT.split(query)
        if part.strip(" ，,。；;、")]
    if len(parts) < 2:
        return None
    result: list[tuple[str, str]] = []
    for part in parts:
        goals = _signals(part)
        if len(goals) != 1:
            return None
        result.append((goals[0], part))
    if len({goal for goal, _ in result}) != len(result):
        return None
    return result[:3] if len(result) <= 3 else None


def deterministic_route(query: str) -> list[str] | None:
    segments = _segments(query)
    if segments:
        return [goal for goal, _ in segments]
    goals = _signals(query)
    if len(goals) == 1:
        return goals
    if len(goals) > 1 and any(marker in query for marker in COMPOSITE_MARKERS):
        return goals[:3]
    return None


class AutoRouter:
    def __init__(self, settings: Any, executors: dict[str, Any], external: Any = None) -> None:
        self.settings = settings
        self.executors = executors
        self.external = external

    
    async def _external(self, request: dict[str, Any], context: Any) -> dict[str, Any]:
        if self.external is None:
            raise PlatformError("MCP_EXTERNAL_DISABLED", "外部 MCP 接入尚未开放。", 404)
        await publish_progress({"step_id": "external_mcp", "step": "调用外接 MCP", "status": "running"})
        try:
            result = await self.external.call(
                owner=context.owner_id, namespaced_name=str(request.get("name") or ""),
                arguments=request.get("arguments") if isinstance(request.get("arguments"), dict) else {},
                run_id=getattr(context, "run_id", None),
            )
        except Exception:
            await publish_progress({"step_id": "external_mcp", "step": "调用外接 MCP", "status": "error"})
            raise
        await publish_progress({"step_id": "external_mcp", "step": "调用外接 MCP", "status": "success"})
        text = result.get("output") or (result.get("blocks") or [{"text": "外部 MCP 请求已处理。"}])[0].get("text")
        return {"status": result.get("status"), "blocks": [{"type": "text", "text": "本次结果含外部 MCP 服务实时返回数据。\n" + str(text)}], "processing_path": "external_mcp", "external_mcp": {"tool": request.get("name"), "status": result.get("status"), "proposal_id": result.get("proposal_id")}}

    async def _model_route(self, query: str) -> RouteDraft | None:
        model_name = self.settings.auto_router_llm_model or self.settings.llm_model
        if not model_name:
            return None
        try:
            configured = self.settings.model_copy(update={"llm_model": model_name, "llm_request_streaming_enabled": False})
            model = build_llm(configured, temperature=0)
            if configured.llm_provider == "openai":
                model = model.bind(max_tokens=128, reasoning_effort="none")
            structured = model.with_structured_output(RouteDraft)
            prompt = render_prompt("orchestration/auto_router_system", query=query[:4000])
            async with asyncio.timeout(self.settings.auto_router_timeout_seconds):
                value = await structured.ainvoke(prompt, config=invocation_config(version="auto-router.v1"))
            draft = value if isinstance(value, RouteDraft) else RouteDraft.model_validate(value)
            return draft
        except asyncio.CancelledError:
            raise
        except Exception:
            return None

    def _clarify(self, query: str, route: dict[str, Any], question: str | None = None) -> dict[str, Any]:
        interaction_id = str(uuid.uuid4())
        options = [{"value": goal, "label": GOAL_LABELS[goal]} for goal in ("knowledge", "analytics", "service")]
        prompt = question or "我还不能可靠判断要走哪条线路。请选择本次需要的能力；不会据此访问未授权数据。"
        return {
            "status": "awaiting_input",
            "blocks": [{"type": "text", "text": prompt}, {"type": "options", "prompt": "选择处理线路", "options": [
                {"id": item["value"], "label": item["label"]} for item in options
            ], "target": {"kind": "input", "interactionId": interaction_id, "interactionVersion": 1}}],
            "interaction": {"interaction_id": interaction_id, "question": prompt, "source": "auto", "kind": "route_choice"},
            "pending_action": {"kind": "auto_route_choice", "query": query, "route": route, "options": options},
            "routing": {**route, "status": "needs_input"},
            "outcomes": [],
        }

    async def execute(self, payload: dict[str, Any], context: Any) -> dict[str, Any]:
        external_call = payload.get("external_mcp")
        if isinstance(external_call, dict):
            return await self._external(external_call, context)
        query = str(payload.get("query") or "").strip()
        if not query:
            raise PlatformError("QUERY_EMPTY", "查询内容不能为空。", 400)
        ensure_readonly_request(query)
        answer_text = str(payload.get("answer") or "").strip()
        if answer_text:
            ensure_readonly_request(answer_text)
        pending = payload.get("pending_action") or {}
        if pending.get("kind") == "auto_route_choice":
            selected = next((item for item in pending.get("options", []) if item.get("value") == payload.get("answer")), None)
            if selected is None:
                raise PlatformError("STALE_INPUT", "路由选项已失效，请重新提问。", 409)
            query = str(pending.get("query") or query)
            route = dict(pending.get("route") or {})
            route["targets"] = [selected["value"]]
            route["method"] = route.get("method", "clarification")
            return await self._dispatch(query, route, payload, context)
        if pending.get("kind") == "auto_dispatch":
            return await self._resume(payload, context, pending)

        segments = _segments(query)
        goals = [goal for goal, _ in segments] if segments else deterministic_route(query)
        target_queries = {goal: part for goal, part in segments or []}
        route = {"method": "deterministic", "confidence": 1.0}
        if goals is None:
            draft = await self._model_route(query)
            if draft is None or draft.needs_clarification or draft.confidence < 0.8:
                route = {"method": "model_or_fallback", "confidence": draft.confidence if draft else None}
                if draft is not None:
                    route["targets"] = list(draft.goals)
                return self._clarify(query, route, draft.question if draft else None)
            goals = list(draft.goals)
            route = {"method": "model", "confidence": draft.confidence}
        route["targets"] = goals
        if len(goals) > 1 and not target_queries:
            labels = "、".join(GOAL_LABELS[goal] for goal in goals)
            return self._clarify(query, route,
                                 f"我识别到{labels}多个处理方向，但无法可靠划分每个目标对应的条件。请分别说明各目标，或先选择一个处理方向。")
        route["target_queries"] = target_queries
        return await self._dispatch(query, route, payload, context)

    async def _call(self, goal: str, query: str, context: Any, *, pending_action: dict[str, Any] | None = None,
                    answer: str | None = None, mcp_request: dict[str, Any] | None = None) -> dict[str, Any]:
        capability = GOAL_CAPABILITIES[goal]
        executor = self.executors.get(capability)
        if executor is None:
            raise PlatformError("CAPABILITY_UNAVAILABLE", f"{GOAL_LABELS[goal]}能力当前不可用。", 503)
        child = {"query": query}
        if isinstance(mcp_request, dict):
            child["mcp_request"] = mcp_request
        if pending_action is not None:
            child["pending_action"] = pending_action
            child["answer"] = answer or ""
        await publish_progress({"step_id": "route_" + goal, "step": f"处理{GOAL_LABELS[goal]}问题", "status": "running"})
        # 子分支的块 ID 和引用序号尚未合并，进度独立发送，正文等待父任务定稿。
        token = bind_delivery(None)
        try:
            return await executor.execute(child, context)
        finally:
            reset_delivery(token)

    async def _dispatch(self, query: str, route: dict[str, Any], payload: dict[str, Any], context: Any,
                        *, retained: dict[str, dict[str, Any]] | None = None) -> dict[str, Any]:
        goals = list(route.get("targets") or [])[:3]
        items = []
        target_queries = route.get("target_queries") if isinstance(route.get("target_queries"), dict) else {}
        for goal in goals:
            if retained and goal in retained:
                items.append(retained[goal])
                continue
            try:
                pending_action = payload.get("pending_action")
                result = await self._call(goal, str(target_queries.get(goal) or query), context,
                                          pending_action=pending_action if isinstance(pending_action, dict)
                                          and pending_action.get("goal") == goal else None,
                                          answer=str(payload.get("answer") or ""),
                                          mcp_request=payload.get("mcp_request") if isinstance(payload.get("mcp_request"), dict) else None)
            except asyncio.CancelledError:
                raise
            except PlatformError as error:
                if error.code in {"WORKER_LEASE_LOST", "RUN_CANCELLED", "AI_RUN_TIMEOUT"}:
                    raise
                items.append({"goal": goal, "status": "failed", "blocks": [{"type": "text", "text": error.message}], "error_code": error.code})
            except Exception:
                items.append({"goal": goal, "status": "failed", "blocks": [{"type": "text", "text": "该线路执行失败，可保留其他线路结果并单独核对。"}], "error_code": "CAPABILITY_FAILED"})
            else:
                items.append(self._item(goal, result))
            status = items[-1]["status"]
            progress_status = (
                "running" if status == "awaiting_input"
                else "error" if status in {"failed", "insufficient_evidence"}
                else "success"
            )
            await publish_progress({"step_id": "route_" + goal, "step": f"{GOAL_LABELS[goal]} · {RESULT_LABELS[status]}",
                                    "status": progress_status, "awaiting_input": status == "awaiting_input"})
        return self._combine(query, route, items, context,
                             retained=retained,
                             mcp_request=payload.get("mcp_request") if isinstance(payload.get("mcp_request"), dict) else None)

    @staticmethod
    def _item(goal: str, result: dict[str, Any]) -> dict[str, Any]:
        scope = {}
        if goal == "service":
            user_id = ((result.get("service") or {}).get("slots") or {}).get("user_id")
            if user_id:
                scope["service"] = {"slots": {"user_id": user_id}}
            for key in ("_service_context", "capability_results"):
                if key in result:
                    scope[key] = result[key]
        if result.get("status") == "awaiting_input":
            return {**scope, "goal": goal, "status": "awaiting_input", "blocks": result.get("blocks") or [],
                    "pending_action": result.get("pending_action") or {}, "interaction": result.get("interaction") or {}}
        processing_path = result.get("processing_path")
        if processing_path not in {"model", "deterministic", "extractive", "mixed"}:
            processing_path = {"model": "model", "extractive_fallback": "extractive", "mixed": "mixed"}.get(result.get("answer_kind"))
        blocks = result.get("blocks") or []
        status = "insufficient_evidence" if (
            not blocks or needs_review(result)
        ) else "succeeded"
        return {**scope, "goal": goal, "status": status, "blocks": result.get("blocks") or [],
                "answer_kind": result.get("answer_kind"), "processing_path": processing_path,
                "warnings": result.get("warnings", []),
                "evidence_ids": [block.get("citation", {}).get("id") for block in (result.get("blocks") or [])
                                 if block.get("type") == "citation" and block.get("citation", {}).get("id")]}

    async def _resume(self, payload: dict[str, Any], context: Any, pending: dict[str, Any]) -> dict[str, Any]:
        validate_dispatch(pending)
        query = str(pending.get("query") or payload.get("query") or "")
        route = dict(pending["route"])
        current_goal = pending["current_goal"]
        child_pending = pending["pending_action"]
        retained = pending.get("retained", {})
        answer = str(payload.get("answer") or "")
        ensure_readonly_request(answer)
        resume_payload = {**payload, "query": query,
                          "pending_action": {**child_pending, "goal": current_goal}}
        if isinstance(pending.get("mcp_request"), dict):
            resume_payload["mcp_request"] = pending["mcp_request"]
        return await self._dispatch(query, route, resume_payload, context, retained=retained)

    def _combine(self, query: str, route: dict[str, Any], items: list[dict[str, Any]], context: Any,
                 *, mcp_request: dict[str, Any] | None = None,
                 retained: dict[str, dict[str, Any]] | None = None) -> dict[str, Any]:
        waiting = next((item for item in items if item.get("status") == "awaiting_input"), None)
        blocks: list[dict[str, Any]] = []
        outcomes = []
        next_source_number = 1
        for item in items:
            goal = item["goal"]
            blocks.append({"type": "text", "text": GOAL_LABELS[goal] + " · " + RESULT_LABELS[item["status"]]})
            if retained and goal in retained and item["status"] == "succeeded":
                blocks.append({"type": "text", "text": "沿用上轮查询结果。如需最新状态，请重新查询。"})
            child_blocks = item.get("blocks") or []
            source_map: dict[int, int] = {}
            sources: dict[int, dict[str, Any]] = {}
            ambiguous: set[int] = set()
            for child_block in child_blocks:
                citation = child_block.get("citation") if isinstance(child_block, dict) else None
                source_number = citation.get("sourceNumber") if isinstance(citation, dict) else None
                if type(source_number) is not int or source_number <= 0:
                    continue
                if source_number in sources and citation_key(sources[source_number]) != citation_key(citation):
                    ambiguous.add(source_number)
                elif source_number not in source_map:
                    sources[source_number] = citation
                    source_map[source_number] = next_source_number
                    next_source_number += 1
            for number in ambiguous:
                sources.pop(number, None)
                source_map.pop(number, None)
            for child_block in child_blocks:
                child_citation = child_block.get("citation") if isinstance(child_block, dict) else None
                if isinstance(child_citation, dict):
                    child_number = child_citation.get("sourceNumber")
                    if (type(child_number) is not int or child_number <= 0
                            or child_number in ambiguous or child_number not in source_map):
                        continue
                block = dict(child_block)
                if isinstance(block.get("id"), str):
                    block["id"] = f"auto:{goal}:{block['id']}"
                remap_references(block, sources, source_map)
                citation = block.get("citation")
                if isinstance(citation, dict):
                    citation = dict(citation)
                    prior_number = citation.get("sourceNumber")
                    if isinstance(prior_number, int):
                        citation["sourceNumber"] = source_map.get(prior_number, prior_number)
                    block["citation"] = citation
                blocks.append(block)
            outcomes.append({"goal": goal,
                             "status": "awaiting_input" if item["status"] == "awaiting_input" else
                             "succeeded" if item["status"] == "succeeded" else
                             "insufficient_evidence" if item["status"] == "insufficient_evidence" else "failed",
                             "evidence_ids": item.get("evidence_ids", []),
                             **({"processing_path": item["processing_path"]} if item.get("processing_path") else {})})
        route_value = {"schema_version": "auto-routing.v1", **route,
                       "status": "needs_input" if waiting else "partial" if any(item["status"] in {"failed", "insufficient_evidence"} for item in items) else "succeeded"}
        result = {"blocks": blocks, "routing": route_value, "outcomes": outcomes}
        warnings = []
        for item in items:
            for warning in item.get("warnings") or []:
                if isinstance(warning, dict) and warning not in warnings:
                    warnings.append(warning)
        if warnings:
            result["warnings"] = warnings
        service = next((item for item in items if item["goal"] == "service"), {})
        for key in ("service", "_service_context", "capability_results"):
            if key in service:
                result[key] = service[key]
        processing_paths = {item.get("processing_path") for item in items if item.get("processing_path")}
        if len(processing_paths) == 1:
            result["processing_path"] = next(iter(processing_paths))
        elif processing_paths:
            result["processing_path"] = "mixed"
        answer_kinds = {item.get("answer_kind") for item in items if item.get("answer_kind") in {"model", "extractive_fallback", "mixed"}}
        if len(answer_kinds) == 1:
            result["answer_kind"] = next(iter(answer_kinds))
        elif answer_kinds:
            result["answer_kind"] = "mixed"
        if waiting:
            child_interaction = waiting.get("interaction") or {}
            interaction_id = str(uuid.uuid4())
            child_pending = waiting.get("pending_action") or {}
            options = child_pending.get("options") or []
            prompt = str(child_interaction.get("question") or "请补充当前目标所需信息。")
            public_options = [{"id": item.get("value"), "label": item.get("label", "选项")} for item in options
                              if isinstance(item, dict) and isinstance(item.get("value"), str)]
            blocks = [block for block in blocks if block.get("type") != "options"]
            if public_options:
                blocks.append({"type": "options", "prompt": prompt, "options": public_options,
                               "target": {"kind": "input", "interactionId": interaction_id, "interactionVersion": 1}})
            # 保存合并前的分支，避免续接时重复改写引用编号、块 ID 或丢失其他待答目标。
            siblings = {item["goal"]: item for item in items if item is not waiting}
            result.update({"status": "awaiting_input", "interaction": {"interaction_id": interaction_id, "question": prompt,
                           "source": "auto", "kind": "routed_followup", "options": options},
                           "pending_action": {"kind": "auto_dispatch", "query": query, "route": route,
                                              "current_goal": waiting["goal"], "pending_action": child_pending,
                                              "retained": siblings,
                                              "options": options,
                                              **({"mcp_request": mcp_request} if isinstance(mcp_request, dict) else {})}})
            result["blocks"] = blocks
        return result
