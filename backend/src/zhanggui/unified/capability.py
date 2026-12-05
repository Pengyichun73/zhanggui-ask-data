import uuid
from dataclasses import dataclass
from datetime import UTC, datetime
from typing import Any, TypedDict
from zoneinfo import ZoneInfo

from langgraph.graph import END, START, StateGraph
from langgraph.runtime import Runtime

from zhanggui.core.errors import PlatformError
from zhanggui.knowledge.capability import KnowledgeExecutor, to_blocks
from zhanggui.knowledge.scope import resolve_scope
from zhanggui.orchestration.harness import invocation_config, publish_progress
from zhanggui.service.repository import CustomerRepository
from zhanggui.unified.contracts import CapabilityResult, evaluate_eligibility, explicit_order_id, query_goals, technical_question
from zhanggui.unified.repository import CaseRepository, ScopeRepository


class ServiceState(TypedDict, total=False):
    result: dict[str, Any]
    plan: dict[str, Any]
    detail: Any
    line: Any


@dataclass
class ServiceRuntime:
    executor: Any
    payload: dict[str, Any]
    context: Any


async def advance(state: ServiceState, runtime: Runtime[ServiceRuntime]) -> ServiceState:
    service = runtime.context
    return await service.executor.resolve(service.payload, service.context)


async def read_and_respond(state: ServiceState, runtime: Runtime[ServiceRuntime]) -> ServiceState:
    return {"result": await runtime.context.executor.read_and_respond(state, runtime.context.context)}


def build_service_graph() -> Any:
    builder = StateGraph(ServiceState, context_schema=ServiceRuntime)
    builder.add_node("resolve_scope", advance)
    builder.add_node("read_and_respond", read_and_respond)
    builder.add_edge(START, "resolve_scope")
    builder.add_conditional_edges("resolve_scope", lambda state: END if state.get("result") else "read_and_respond")
    builder.add_edge("read_and_respond", END)
    return builder.compile()


service_graph = build_service_graph()


class UnifiedServiceExecutor:
    def __init__(self, settings: Any, platform_sessions: Any, customer_sessions: Any) -> None:
        self.settings = settings
        self.platform_sessions = platform_sessions
        self.customer_sessions = customer_sessions
        self.scopes = ScopeRepository(platform_sessions)
        self.cases = CaseRepository(platform_sessions)
        self.knowledge = KnowledgeExecutor(settings, platform_sessions)

    async def execute(self, payload: dict[str, Any], context: Any) -> dict[str, Any]:
        state = await service_graph.ainvoke(
            {}, context=ServiceRuntime(self, payload, context), config=invocation_config(version="unified-service.v1"),
        )
        return state["result"]

    def waiting(
        self, plan: dict[str, Any], kind: str, question: str,
        candidates: list[tuple[str, str]], field: str,
    ) -> dict[str, Any]:
        options = [{"value": str(uuid.uuid4()), "label": label, "entity_value": value} for value, label in candidates]
        public_options = [{"id": item["value"], "label": item["label"]} for item in options]
        interaction_id = str(uuid.uuid4())
        blocks: list[dict[str, Any]] = [{"type": "text", "text": question}]
        if options:
            blocks.append({"type": "options", "prompt": question, "options": public_options, "target": {
                "kind": "input", "interactionId": interaction_id, "interactionVersion": 1,
            }})
        return {
            "status": "awaiting_input", "blocks": blocks,
            "interaction": {"interaction_id": interaction_id, "question": question, "kind": kind, "source": "auto"},
            "pending_action": {"context": plan, "field": field, "options": options},
            "_case_context": plan,
        }

    async def resolve(self, payload: dict[str, Any], context: Any) -> ServiceState:
        case = await self.cases.get(context.owner_id, str(payload.get("case_id") or ""))
        if case["session_id"] != context.session_id:
            raise PlatformError("CASE_NOT_FOUND", "服务问题与会话不匹配。", 404)
        pending = payload.get("pending_action") or {}
        if pending:
            plan = dict(pending["context"])
            answer = str(payload.get("answer") or "")
            field = pending.get("field")
            if pending.get("options"):
                selected = next((item for item in pending["options"] if item["value"] == answer), None)
                if selected is None:
                    raise PlatformError("STALE_INPUT", "该选项已失效，请刷新服务问题。", 409)
                plan[field] = selected["entity_value"]
            elif field == "query":
                plan["query"] = answer
                plan["goals"] = query_goals(answer)
            else:
                raise PlatformError("INVALID_INPUT", "当前交互不接受此输入。", 400)
        else:
            query = str(payload.get("query") or "").strip()
            plan = {"query": query, "goals": query_goals(query)}
            for field, source in (("customer_id", "customer_ref"), ("order_id", "order_ref"), ("line_id", "order_line_ref")):
                if case.get(source):
                    plan[field] = case[source]["source_id"]
            if not plan.get("order_id"):
                selected_order = explicit_order_id(query)
                if selected_order:
                    plan["order_id"] = selected_order
        if not plan["goals"]:
            return {"result": self.waiting(plan, "collect_detail", "请说明需要查询订单、物流、设备资料还是售后资格。", [], "query")}
        grants = await self.scopes.grants(context.owner_id)
        if not grants:
            return {"result": self.unavailable(plan, "CUSTOMER_SCOPE_REQUIRED", "尚未配置此登录用户的业务客户访问范围，未查询默认演示客户。")}
        if len(grants) > 100:
            return {"result": self.unavailable(plan, "CUSTOMER_SCOPE_TOO_LARGE", "授权客户过多，请先由管理员缩小当前服务范围。")}
        if not plan.get("customer_id"):
            if len(grants) != 1:
                return {"result": self.waiting(plan, "select_customer", "请选择已授权的业务客户。", [
                    (grant["customer_id"], ("演示客户 " if grant["demo"] else "客户 ") + grant["customer_id"]) for grant in grants
                ], "customer_id")}
            plan["customer_id"] = grants[0]["customer_id"]
        grant = next((item for item in grants if item["customer_id"] == plan["customer_id"]), None)
        if grant is None:
            raise PlatformError("CUSTOMER_SCOPE_REQUIRED", "业务客户授权已变化，无法继续原查询。", 403)
        plan["demo"] = grant["demo"]
        if self.customer_sessions is None:
            return {"result": self.unavailable(plan, "DEPENDENCY_UNAVAILABLE", "客服交易数据源尚未配置。")}
        async with self.customer_sessions() as session:
            repository = CustomerRepository(session)
            if not plan.get("order_id"):
                orders = await repository.list_orders(plan["customer_id"], limit=11)
                if not orders:
                    return {"result": self.unavailable(plan, "ORDER_NOT_FOUND", "已授权客户范围内没有可选订单。")}
                return {"result": self.waiting(plan, "select_order", "请选择订单（最多展示最近 10 笔，不代表全部订单）。", [
                    (order.order_id, f"{order.order_status} · {order.order_id} · {order.item_summary}") for order in orders[:10]
                ], "order_id")}
            detail = await repository.get_order(plan["customer_id"], plan["order_id"])
        if detail is None:
            return {"result": self.unavailable(plan, "ORDER_NOT_FOUND", "当前范围内无法读取所选订单，请重新开始选择。")}
        needs_product = "troubleshooting" in plan["goals"]
        if needs_product and not plan.get("line_id"):
            if len(detail.items) == 1:
                plan["line_id"] = detail.items[0]["order_detail_id"]
            elif detail.items:
                return {"result": self.waiting(plan, "select_order_line", "请选择本次咨询的具体商品。", [
                    (item["order_detail_id"], item["sku_name"]) for item in detail.items
                ], "line_id")}
        line = next((item for item in detail.items if item["order_detail_id"] == plan.get("line_id")), None)
        if needs_product and line is None:
            return {"result": self.unavailable(plan, "ORDER_LINE_REQUIRED", "所选订单商品不可用，请重新选择。")}
        return {"plan": plan, "detail": detail, "line": line}

    async def read_and_respond(self, state: ServiceState, context: Any) -> dict[str, Any]:
        plan, detail, line = state["plan"], state["detail"], state.get("line")
        results: list[CapabilityResult] = []
        blocks: list[dict[str, Any]] = [{"type": "text", "text": f"订单 {detail.order_id} · 当前记录状态：{detail.order_status}"}]
        observed_at = datetime.now(UTC).isoformat()
        for goal in plan["goals"]:
            await publish_progress({"step_id": goal, "step": {"order": "查询订单", "logistics": "查询物流", "troubleshooting": "检索适用资料", "eligibility": "检查售后资格"}[goal], "status": "running"})
            try:
                result, goal_blocks = await self.read_goal(goal, plan, detail, line, observed_at)
            except PlatformError as error:
                result = CapabilityResult(capability_id=goal, step_id=goal, status="unavailable", error={
                    "code": error.code, "message": error.message, "retryable": False,
                })
                goal_blocks = [{"type": "text", "text": error.message}]
            blocks.extend(goal_blocks)
            results.append(result)
            await publish_progress({"step_id": goal, "step": goal, "status": "success" if result.status == "succeeded" else "error"})
        current_grants = await self.scopes.grants(context.owner_id)
        if not any(grant["customer_id"] == plan["customer_id"] for grant in current_grants):
            raise PlatformError("CUSTOMER_SCOPE_REQUIRED", "业务客户授权已变化，本轮结果未发布。", 403)
        async with self.customer_sessions() as session:
            if await CustomerRepository(session).get_order(plan["customer_id"], detail.order_id) is None:
                raise PlatformError("ORDER_NOT_FOUND", "订单访问范围已变化，本轮结果未发布。", 404)
        unresolved = any(result.status != "succeeded" for result in results)
        if plan.get("demo"):
            blocks.insert(0, {"type": "text", "text": "当前使用显式授权的演示业务数据。"})
        return {
            "blocks": blocks, "_case_context": plan,
            "outcomes": [{"goal": result.step_id, "status": result.status, "evidence_ids": [item["evidence_id"] for item in result.evidence]} for result in results],
            "capability_results": [result.model_dump() for result in results],
            "warnings": [warning for result in results for warning in result.warnings],
            "case_status": "needs_review" if unresolved else "answered",
        }

    async def read_goal(self, goal: str, plan: dict[str, Any], detail: Any, line: Any, observed_at: str) -> tuple[CapabilityResult, list[dict[str, Any]]]:
        source = {"source_system": "ecs", "entity_type": "order_info", "source_id": detail.order_id}
        fact = {"fact_id": str(uuid.uuid4()), "kind": "order_status", "value": detail.order_status, "source_ref": source, "observed_at": observed_at}
        result = CapabilityResult(capability_id="business." + goal, step_id=goal, status="succeeded", facts=[fact])
        if goal == "order":
            result.capability_id = "business.order.get"
            result.data = {"order_id": detail.order_id, "order_status": detail.order_status, "items": detail.items}
            return result, [{"type": "table", "columns": [{"key": "sku_name", "label": "商品"}, {"key": "sku_count", "label": "数量"}], "rows": [{"sku_name": item["sku_name"], "sku_count": str(item["sku_count"])} for item in detail.items], "truncated": False, "rowCount": len(detail.items)}]
        if goal == "logistics":
            result.capability_id = "business.logistics.get"
            async with self.customer_sessions() as session:
                records = await CustomerRepository(session).get_logistics(plan["customer_id"], detail.order_id)
            result.data = {"records": [{"logistics_id": record.logistics_id, "tracking": record.tracking, "category": record.category} for record in records]}
            if not records:
                result.warnings = [{"code": "NO_LOGISTICS_RECORD", "message": "当前没有物流记录，不能据此推断签收或发货情况。"}]
            return result, [{"type": "text", "text": "物流：\n" + ("\n".join(record.tracking or "暂无轨迹" for record in records) or "当前没有物流记录。") }]
        if goal == "eligibility":
            result.capability_id = "business.postsale.evaluate"
            evaluated = evaluate_eligibility(detail.status_code, detail.delivered_time, self.settings.customer_postsale_window_days,
                                             now=datetime.now(ZoneInfo(self.settings.service_business_timezone)).replace(tzinfo=None))
            evaluated["time_zone"] = self.settings.service_business_timezone
            result.data = evaluated
            if evaluated["eligibility"] == "undetermined":
                result.status = "insufficient_evidence"
                result.warnings = [{"code": "RULE_INPUT_INCOMPLETE", "message": "售后资格暂无法确定，需核查状态或签收日期。"}]
            text = {"eligible": "满足当前配置规则", "ineligible": "不满足当前配置规则", "undetermined": "暂无法确定"}[evaluated["eligibility"]]
            return result, [{"type": "text", "text": f"售后资格：{text}。" + "；".join(evaluated["reasons"]) + "\n仅为规则检查，未提交售后申请。"}]
        result.capability_id = "knowledge.retrieve"
        product = await self.scopes.product(line["sku_id"])
        plan["product_id"] = product["product_id"] if product else None
        revisions = await self.scopes.revisions(product["product_id"], self.settings.knowledge_ingest_collection, self.settings.knowledge_embedding_model) if product else []
        if not revisions:
            result.status = "insufficient_evidence"
            result.warnings = [{"code": "PRODUCT_SCOPE_REQUIRED", "message": "该商品尚未确认型号或适用的已发布资料，未进行全库猜测检索。"}]
            return result, [{"type": "text", "text": result.warnings[0]["message"]}]
        requested_scope = resolve_scope(plan["query"], await self.knowledge.catalog())
        if requested_scope.status == "missing" or (
            requested_scope.status in {"specific", "ambiguous"} and not set(requested_scope.revision_ids).intersection(revisions)
        ):
            result.status = "insufficient_evidence"
            result.warnings = [{"code": "KNOWLEDGE_SCOPE_CONFLICT", "message": "问题指定的资料不属于当前商品适用范围，请核对型号或手册。"}]
            return result, [{"type": "text", "text": result.warnings[0]["message"]}]
        question = technical_question(plan["query"], product.get("model_code", ""))
        if not question:
            result.status = "insufficient_evidence"
            result.warnings = [{"code": "TECHNICAL_QUESTION_REQUIRED", "message": "请单独说明设备问题，订单、物流与售后资格由业务查询提供。"}]
            return result, [{"type": "text", "text": result.warnings[0]["message"]}]
        chunks = await self.knowledge.retrieve(question, revision_ids=revisions)
        current = await self.scopes.revisions(product["product_id"], self.settings.knowledge_ingest_collection, self.settings.knowledge_embedding_model)
        chunks = [chunk for chunk in chunks if chunk.revision_id in current]
        if not chunks:
            result.status = "insufficient_evidence"
            result.warnings = [{"code": "KNOWLEDGE_NO_EVIDENCE", "message": "适用资料中未找到足够依据，未生成排查结论。"}]
            return result, [{"type": "text", "text": result.warnings[0]["message"]}]
        result.evidence = [{"evidence_id": chunk.chunk_id, "document_id": chunk.document_id,
                            "revision_id": chunk.revision_id, "chunk_id": chunk.chunk_id, "title": chunk.title,
                            "section": chunk.parent_title, "excerpt": chunk.evidence_excerpt or chunk.content, "page_start": chunk.page_start,
                            "page_end": chunk.page_end} for chunk in chunks]
        answer = await self.knowledge.answer(
            "仅依据以下资料回答当前技术问题，不讨论订单、物流或售后资格。"
            "手册中的示例网络名称、密码、地址和参数只用于演示，不要当作用户必须设置的值；应说明由用户自行设置。"
            "系列手册涉及可选接口或功能时，提示以设备实际配置为准。技术问题：" + question, chunks,
        )
        latest_product = await self.scopes.product(line["sku_id"])
        latest_revisions = await self.scopes.revisions(product["product_id"], self.settings.knowledge_ingest_collection, self.settings.knowledge_embedding_model)
        if latest_product is None or latest_product["product_id"] != product["product_id"] or any(chunk.revision_id not in latest_revisions for chunk in chunks):
            raise PlatformError("KNOWLEDGE_SCOPE_CHANGED", "资料关联或发布状态已变化，未发布旧资料答复。", 409)
        result.data = {"product": product, "technical_query": question}
        return result, to_blocks(answer, chunks)

    def unavailable(self, plan: dict[str, Any], code: str, message: str) -> dict[str, Any]:
        return {"blocks": [{"type": "text", "text": message}], "_case_context": plan, "case_status": "needs_review",
                "outcomes": [{"goal": goal, "status": "insufficient_evidence", "evidence_ids": []} for goal in plan["goals"]],
                "warnings": [{"code": code, "message": message}]}
