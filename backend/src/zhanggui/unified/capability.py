import uuid
import asyncio
from dataclasses import dataclass
from datetime import UTC, datetime
from typing import Any, TypedDict
from zoneinfo import ZoneInfo

from langgraph.graph import END, START, StateGraph
from langgraph.runtime import Runtime

from zhanggui.core.errors import PlatformError
from zhanggui.knowledge.capability import KnowledgeExecutor, to_blocks
from zhanggui.knowledge.sufficiency import assess
from zhanggui.knowledge.scope import evidence_targets_in_scope, model_version_matches, resolve_scope, scoped_catalog
from zhanggui.knowledge.governance import validate_relations
from zhanggui.orchestration.harness import invocation_config, publish_progress
from zhanggui.service.repository import CustomerRepository
from zhanggui.unified.contracts import CapabilityResult, demo_mapping, evaluate_eligibility, explicit_order_id, query_goals, technical_question
from zhanggui.unified.repository import CaseRepository, ScopeRepository
from zhanggui.orchestration.delivery import stable_blocks
from zhanggui.service.routing import ensure_readonly_request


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
        self.knowledge = KnowledgeExecutor(settings.model_copy(update={
            "knowledge_llm_model": None, "knowledge_llm_reasoning_effort": None,
        }), platform_sessions)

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
        query = str(payload.get("query") or "").strip()
        if query:
            ensure_readonly_request(query)
        pending = payload.get("pending_action") or {}
        if pending.get("field") == "query":
            ensure_readonly_request(str(payload.get("answer") or ""))
        case = await self.cases.get(context.owner_id, str(payload.get("case_id") or ""))
        if case["session_id"] != context.session_id:
            raise PlatformError("CASE_NOT_FOUND", "服务问题与会话不匹配。", 404)
        return await self.resolve_order(payload, context, case)

    async def execute_direct(self, payload: dict[str, Any], context: Any) -> dict[str, Any]:
        pending = payload.get("pending_action") or {}
        ensure_readonly_request(str(payload.get("query") or ""))
        ensure_readonly_request(str(payload.get("answer") or ""))
        if pending and (pending.get("thread_id") != context.session_id
                        or (pending.get("context") or {}).get("owner_id") != context.owner_id):
            raise PlatformError("STALE_ACTION", "客服挂起会话不匹配。", 409)
        state = await self.resolve_order(payload, context, {})
        result = state.get("result") or await self.read_and_respond(state, context)
        plan = result.pop("_case_context", None) or {}
        if plan.get("customer_id"):
            result["service"] = {"slots": {"user_id": plan["customer_id"]}}
        # 仅在服务端保留核对原订单型号所需的明细，不向直接查询返回内部上下文。
        snapshot = result.pop("_service_context", None)
        if snapshot and any(item.get("capability_id") == "knowledge.retrieve"
                            for item in result.get("capability_results", [])):
            result["_service_context"] = {
                "customer_id": snapshot["customer_id"], "selected_line_id": snapshot["selected_line_id"],
                "items": [{"line_id": item["line_id"], "sku_id": item["sku_id"]} for item in snapshot["items"]
                          if item["line_id"] == snapshot["selected_line_id"]],
            }
        result.pop("case_status", None)
        if result.get("pending_action"):
            action = result["pending_action"]
            action.update(kind="service_goals", thread_id=context.session_id)
            for option in action["options"]:
                option["action_id"] = "select:" + option["value"]
            result["interaction"]["source"] = "service"
        return result

    async def resolve_order(self, payload: dict[str, Any], context: Any, case: dict[str, Any]) -> ServiceState:
        query = str(payload.get("query") or "").strip()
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
            plan = {"query": query, "goals": query_goals(query)}
            for field, source in (("customer_id", "customer_ref"), ("order_id", "order_ref"), ("line_id", "order_line_ref")):
                if case.get(source):
                    plan[field] = case[source]["source_id"]
            if not plan.get("order_id"):
                selected_order = explicit_order_id(query)
                if selected_order:
                    plan["order_id"] = selected_order
        plan["owner_id"] = context.owner_id
        hint = case.get('catalog_sku_hint')
        if hint:
            plan['catalog_sku_hint'] = hint
        if not plan["goals"]:
            return {"result": self.waiting(plan, "collect_detail", "请说明需要查询订单、物流、设备资料还是售后资格。", [], "query")}
        grants = await self.scopes.grants(context.owner_id)
        if not grants:
            if hint and "troubleshooting" in plan["goals"]:
                return {"result": await self._technical_without_order(plan, context, "CUSTOMER_SCOPE_REQUIRED",
                    "业务查询需要本人已授权的客户和订单范围，未读取默认演示客户。")}
            return {"result": self.unavailable(plan, "CUSTOMER_SCOPE_REQUIRED", "尚未配置此登录用户的业务客户访问范围，未查询默认演示客户。")}
        if len(grants) > 100:
            if hint and "troubleshooting" in plan["goals"]:
                return {"result": await self._technical_without_order(plan, context, "CUSTOMER_SCOPE_TOO_LARGE",
                    "当前客户授权范围过大，业务查询已暂停；型号手册仍独立核对。")}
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
        links = await self.scopes.catalog_order_links(hint) if hint else None
        if links == {}:
            return {'result': self.unavailable(plan, 'CATALOG_ORDER_UNLINKED', '此型号尚无历史订单商品对应，可返回型号资料继续咨询。')}
        if self.customer_sessions is None:
            return {"result": self.unavailable(plan, "DEPENDENCY_UNAVAILABLE", "客服交易数据源尚未配置。")}
        async with self.customer_sessions() as session:
            repository = CustomerRepository(session, self.platform_sessions)
            if not plan.get("order_id"):
                orders = await repository.list_orders(plan["customer_id"], limit=11, **({'sku_ids': tuple(links)} if links else {}))
                if grants != await self.scopes.grants(context.owner_id):
                    raise PlatformError("CUSTOMER_SCOPE_CHANGED", "客户授权已变化，请重新选择。", 409)
                if not orders:
                    return {"result": self.unavailable(plan, "ORDER_NOT_FOUND", '当前客户没有此型号可选的订单，可返回型号资料继续咨询。' if hint else "已授权客户范围内没有可选订单。")}
                prompt = '请选择此型号对应的订单。' if hint else '请选择订单。'
                if links and any(links.values()):
                    prompt += '目录含演示映射，未核验实物型号。'
                return {"result": self.waiting(plan, "select_order", prompt + '最多展示最近 10 笔。', [
                    (order.order_id, f"{order.order_status} · {order.order_id} · {order.item_summary}") for order in orders[:10]
                ], "order_id")}
            detail = await repository.get_order(plan["customer_id"], plan["order_id"])
        if grants != await self.scopes.grants(context.owner_id):
            raise PlatformError("CUSTOMER_SCOPE_CHANGED", "客户授权已变化，请重新选择。", 409)
        if detail is None:
            return {"result": self.unavailable(plan, "ORDER_NOT_FOUND", "当前范围内无法读取所选订单，请重新开始选择。")}
        matching = [item for item in detail.items if links is None or item['sku_id'] in links]
        if hint and not matching:
            return {'result': self.unavailable(plan, 'ORDER_NOT_FOUND', '该订单与当前型号的对应无法确认，可返回型号资料继续咨询。')}
        needs_product = bool(hint) or "troubleshooting" in plan["goals"]
        if needs_product and not plan.get("line_id"):
            if len(matching) == 1:
                plan["line_id"] = matching[0]["order_detail_id"]
            elif matching:
                return {"result": self.waiting(plan, "select_order_line", "请选择本次咨询的具体商品。", [
                    (item["order_detail_id"], item["sku_name"]) for item in matching
                ], "line_id")}
        line = next((item for item in matching if item["order_detail_id"] == plan.get("line_id")), None)
        if needs_product and line is None:
            return {"result": self.unavailable(plan, "ORDER_LINE_REQUIRED", "所选订单商品不可用，请重新选择。")}
        if links and line:
            plan['catalog_demo_mapping'] = links[line['sku_id']]
        return {"plan": plan, "detail": detail, "line": line}

    async def _technical_without_order(self, plan: dict[str, Any], context: Any,
                                       scope_code: str, scope_message: str) -> dict[str, Any]:
        sku_id = plan["catalog_sku_hint"]
        result = CapabilityResult(capability_id="knowledge.retrieve", step_id="troubleshooting", status="succeeded")
        scope = await self.scopes.catalog_knowledge_scope(
            sku_id, self.settings.knowledge_ingest_collection, self.settings.knowledge_embedding_model, owner_id=context.owner_id,
        )
        product, documents = scope.get("product"), scope.get("documents", [])
        if not product or not documents:
            result, technical_blocks = self.insufficient(
                result, "PRODUCT_SCOPE_REQUIRED", "该型号尚未确认适用的已发布资料，未进行全库猜测检索。",
            )
        else:
            question = technical_question(plan["query"], product.get("model_code", ""))
            if not question:
                result, technical_blocks = self.insufficient(
                    result, "TECHNICAL_QUESTION_REQUIRED", "请单独说明设备问题，订单与物流需要另行提供授权范围。",
                )
            else:
                revisions = [document["revision_id"] for document in documents]
                catalog = scoped_catalog(await self.knowledge.catalog(plan["owner_id"]), documents, product["model_code"])
                requested_scope = resolve_scope(plan["query"], catalog)
                if requested_scope.status in {"missing", "ambiguous"}:
                    result, technical_blocks = self.insufficient(
                        result, "KNOWLEDGE_SCOPE_CONFLICT", "问题指定的资料或型号版本不属于当前适用范围，请核对型号或手册。",
                    )
                else:
                    if requested_scope.status == "specific":
                        revisions = requested_scope.revision_ids
                    allowed_documents = [document for document in documents if document["revision_id"] in revisions]
                    chunks = await self.knowledge.retrieve(question, owner_id=plan["owner_id"], revision_ids=revisions, model_code=product["model_code"], catalog=allowed_documents)
                    decision = assess(question, chunks, allowed_documents, model_code=product["model_code"])
                    if decision.status in {"insufficient", "withheld"}:
                        result, technical_blocks = self.insufficient(
                            result, "KNOWLEDGE_NO_EVIDENCE", "适用资料中未找到足够依据，未生成排查结论。",
                        )
                    else:
                        result.evidence = [{"evidence_id": chunk.chunk_id, "document_id": chunk.document_id,
                            "revision_id": chunk.revision_id, "chunk_id": chunk.chunk_id, "title": chunk.title,
                            "section": chunk.parent_title, "excerpt": chunk.evidence_excerpt or chunk.content,
                            "page_start": chunk.page_start, "page_end": chunk.page_end} for chunk in chunks]

                        async def validate_text() -> None:
                            current = await self.scopes.catalog_knowledge_scope(
                                sku_id, self.settings.knowledge_ingest_collection, self.settings.knowledge_embedding_model, owner_id=context.owner_id,
                            )
                            if current != scope:
                                raise PlatformError("KNOWLEDGE_SCOPE_CHANGED", "资料关联或发布状态已变化，未发布旧资料答复。", 409)
                            if any(chunk.relation_type for chunk in chunks):
                                await self.knowledge.check_relations(chunks, plan["owner_id"])

                        answer_query = (
                            "仅依据当前型号的适用资料回答技术问题，不讨论订单、物流或售后资格。"
                            "手册示例参数只用于演示，不要当作用户必须设置的值。技术问题：" + question
                        )
                        kwargs = dict(guard=validate_text, order=300, allow_token_delivery=False,
                                      assessment=decision, task_guidance=decision.guidance())
                        if self.settings.knowledge_governance_read_enabled:
                            answer_blocks, fallback = await self.knowledge.answer_blocks(answer_query, chunks, context, **kwargs,
                                progressive_figures=False)
                        else:
                            answer, fallback = await self.knowledge.answer_with_fallback(answer_query, chunks, **kwargs)
                            answer_blocks = to_blocks(answer, chunks)
                        await validate_text()
                        if fallback:
                            result.warnings.append({"code": "KNOWLEDGE_EXTRACTIVE_FALLBACK", "message": "仅提供适用资料摘录，未形成完整排查答复。"})
                        result.data = {"product": product, "technical_query": question, "knowledge_scope": scope,
                                       "catalog_sku_id": sku_id,
                                       "mapping_demo": demo_mapping(scope), "answer_kind": "extractive_fallback" if fallback else "model"}
                        technical_blocks = ([{"type": "text", "text": warning["message"]} for warning in result.warnings]
                                            + stable_blocks("knowledge", answer_blocks))
        results = [result if goal == "troubleshooting" else CapabilityResult(
            capability_id="business." + goal, step_id=goal, status="insufficient_evidence",
            warnings=[{"code": scope_code, "message": scope_message}],
        ) for goal in plan["goals"]]
        blocked = any(item.step_id != "troubleshooting" for item in results)
        return {"blocks": ([{"type": "text", "text": scope_message}] if blocked else []) + technical_blocks,
                "_case_context": plan, "case_status": "needs_review", "capability_results": [item.model_dump() for item in results],
                "outcomes": [{"goal": item.step_id, "status": item.status,
                              "evidence_ids": [evidence["evidence_id"] for evidence in item.evidence]} for item in results],
                "warnings": [warning for item in results for warning in item.warnings]}

    async def read_and_respond(self, state: ServiceState, context: Any) -> dict[str, Any]:
        plan, detail, line = state["plan"], state["detail"], state.get("line")
        results: list[CapabilityResult] = []
        result_blocks: list[list[dict[str, Any]]] = []
        blocks: list[dict[str, Any]] = [{"type": "text", "text": f"订单 {detail.order_id} · 当前记录状态：{detail.order_status}"}]
        if plan.get('catalog_demo_mapping'):
            blocks.append({'type': 'text', 'text': '目录型号与订单商品为演示映射，未核验实物型号。'})
        observed_at = datetime.now(UTC).isoformat()
        async def execute_goal(goal: str) -> tuple[CapabilityResult, list[dict[str, Any]]]:
            await publish_progress({"step_id": goal, "step": {"order": "查询订单", "logistics": "查询物流", "troubleshooting": "检索适用资料", "eligibility": "检查售后资格"}[goal], "status": "running"})
            try:
                result, goal_blocks = await self.read_goal(goal, plan, detail, line, observed_at, context=context)
            except PlatformError as error:
                result = CapabilityResult(capability_id=goal, step_id=goal, status="unavailable", error={
                    "code": error.code, "message": error.message, "retryable": False,
                })
                goal_blocks = [{"type": "text", "text": error.message}]
            goal_blocks = stable_blocks("service:" + goal, goal_blocks,
                                        {"order": 100, "logistics": 200, "troubleshooting": 300, "eligibility": 400}[goal])
            if self.settings.progressive_delivery_enabled:
                async def validate_branch() -> None:
                    await self.check_publication(plan, detail, line,
                        scope=(result.data or {}).get("knowledge_scope") if result.capability_id == "knowledge.retrieve" else None)
                    citations = [block['citation'] for block in goal_blocks if block.get('type') == 'citation' and block['citation'].get('relationType')]
                    if citations:
                        async with self.platform_sessions() as session:
                            await validate_relations(session, citations, owner_id=context.owner_id)

                # 客户依据与答复同事务落库后才可通过 SSE 回放，进度仍实时发送。
                await validate_branch()
            await publish_progress({"step_id": goal, "step": goal, "status": "success" if result.status == "succeeded" else "error"})
            return result, goal_blocks

        try:
            async with asyncio.TaskGroup() as group:
                tasks = [group.create_task(execute_goal(goal)) for goal in plan["goals"]]
        except* PlatformError as errors:
            raise errors.exceptions[0]
        for task in tasks:
            result, goal_blocks = task.result()
            results.append(result)
            result_blocks.append(goal_blocks)
        current_grants = await self.scopes.grants(context.owner_id)
        if not any(grant["customer_id"] == plan["customer_id"] for grant in current_grants):
            raise PlatformError("CUSTOMER_SCOPE_REQUIRED", "业务客户授权已变化，本轮结果未发布。", 403)
        plan["demo"] = next(grant["demo"] for grant in current_grants if grant["customer_id"] == plan["customer_id"])
        async with self.customer_sessions() as session:
            latest_order = await CustomerRepository(session, self.platform_sessions).get_order(plan["customer_id"], detail.order_id)
            if latest_order is None:
                raise PlatformError("ORDER_NOT_FOUND", "订单访问范围已变化，本轮结果未发布。", 404)
        await self.check_catalog_line(plan, latest_order, line)
        for index, result in enumerate(results):
            if result.capability_id == "knowledge.retrieve" and result.status == "succeeded":
                current = await self.knowledge_scope(line["sku_id"], plan["owner_id"])
                latest_line = next((item for item in latest_order.items if item["order_detail_id"] == line["order_detail_id"]), None)
                if latest_line is None or latest_line["sku_id"] != line["sku_id"] or current != (result.data or {}).get("knowledge_scope"):
                    plan["product_id"] = None
                    _, result_blocks[index] = self.insufficient(result, "KNOWLEDGE_SCOPE_CHANGED", "资料关联或发布状态已变化，本轮未发布旧资料答复。")
                    await publish_progress({"step_id": "troubleshooting", "step": "复核适用资料", "status": "error"})
            blocks.extend(result_blocks[index])
        unresolved = any(result.status != "succeeded" or any(warning["code"] == "KNOWLEDGE_EXTRACTIVE_FALLBACK"
            for warning in result.warnings) for result in results)
        if plan.get("demo"):
            blocks.insert(0, {"type": "text", "text": "当前使用显式授权的演示业务数据。"})
        return {
            "blocks": blocks, "_case_context": plan,
            "_service_context": self.context_snapshot(plan, detail, results, observed_at),
            "outcomes": [{"goal": result.step_id, "status": result.status, "evidence_ids": [item["evidence_id"] for item in result.evidence]} for result in results],
            "capability_results": [result.model_dump() for result in results],
            "warnings": [warning for result in results for warning in result.warnings],
            "case_status": "needs_review" if unresolved else "answered",
        }

    async def check_catalog_line(self, plan, order, line):
        hint = plan.get('catalog_sku_hint')
        if hint:
            links = await self.scopes.catalog_order_links(hint)
            current = next((item for item in order.items if item['order_detail_id'] == plan.get('line_id')), None)
            if not current or not line or current['sku_id'] != line['sku_id'] or links.get(current['sku_id']) != plan['catalog_demo_mapping']:
                raise PlatformError('CATALOG_ORDER_SCOPE_CHANGED', '订单商品或目录映射已变化，请重新选择。', 409)

    async def check_publication(self, plan: dict[str, Any], detail: Any, line: Any, *, scope: Any = None) -> None:
        grants = await self.scopes.grants(plan["owner_id"])
        if not any(grant["customer_id"] == plan["customer_id"] for grant in grants):
            raise PlatformError("CUSTOMER_SCOPE_REQUIRED", "业务客户授权已变化，结果未发布。", 403)
        async with self.customer_sessions() as session:
            latest = await CustomerRepository(session, self.platform_sessions).get_order(plan["customer_id"], detail.order_id)
        if latest is None:
            raise PlatformError("ORDER_NOT_FOUND", "订单归属已变化，结果未发布。", 404)
        await self.check_catalog_line(plan, latest, line)
        if scope is not None:
            selected = next((item for item in latest.items if item["order_detail_id"] == line["order_detail_id"]), None)
            if selected is None or selected["sku_id"] != line["sku_id"] or await self.knowledge_scope(line["sku_id"], plan["owner_id"]) != scope:
                raise PlatformError("KNOWLEDGE_SCOPE_CHANGED", "商品资料适用范围已变化，结果未发布。", 409)

    def context_snapshot(
        self, plan: dict[str, Any], detail: Any, results: list[CapabilityResult], observed_at: str,
    ) -> dict[str, Any]:
        knowledge = next((result for result in results if result.capability_id == "knowledge.retrieve" and result.status == "succeeded"), None)
        data = knowledge.data if knowledge and knowledge.data else {}
        product = data.get("product")
        logistics = next((result for result in results if result.step_id == "logistics" and result.status == "succeeded"), None)
        eligibility = next((result for result in results if result.step_id == "eligibility" and result.data), None)
        return {
            "observed_at": observed_at, "query": plan["query"], "customer_id": plan["customer_id"],
            "demo": plan["demo"], "order_id": detail.order_id, "order_status": detail.order_status,
            "items": [{"line_id": item["order_detail_id"], "sku_id": item["sku_id"], "name": item["sku_name"],
                       "quantity": item["sku_count"]} for item in detail.items],
            "selected_line_id": next((item["order_detail_id"] for item in detail.items
                                      if item["order_detail_id"] == plan.get("line_id")), None),
            "product": {"name": product["name"], "model_code": product["model_code"], "basis": product["basis"],
                        "demo_mapping": data["mapping_demo"]} if product else None,
            "manuals": (data.get("knowledge_scope") or {}).get("documents", []),
            "evidence": [{key: item.get(key) for key in (
                "evidence_id", "document_id", "revision_id", "title", "section", "excerpt", "page_start", "page_end",
            )} for item in knowledge.evidence] if knowledge else [],
            "logistics": [{"tracking": item["tracking"], "category": item["category"]}
                          for item in (logistics.data or {}).get("records", [])] if logistics else None,
            "eligibility": {key: eligibility.data[key] for key in (
                "eligibility", "reasons", "missing_inputs", "evaluated_at", "time_zone", "submitted",
            )} if eligibility else None,
            "warnings": [warning["message"] for result in results for warning in result.warnings]
                        + [result.error["message"] for result in results if result.error and result.error.get("message")],
        }

    async def read_goal(self, goal: str, plan: dict[str, Any], detail: Any, line: Any, observed_at: str, *, context=None) -> tuple[CapabilityResult, list[dict[str, Any]]]:
        source = {"source_system": "ecs", "entity_type": "order_info", "source_id": detail.order_id}
        fact = {"fact_id": str(uuid.uuid4()), "kind": "order_status", "value": detail.order_status, "source_ref": source, "observed_at": observed_at}
        result = CapabilityResult(capability_id="business." + goal, step_id=goal, status="succeeded", facts=[fact])
        if goal == 'troubleshooting' and plan.get('catalog_sku_hint'):
            message = '请通过「返回此型号的资料与支持」咨询目录适用手册。历史订单对应关系不能证明手册适用性。'
            result.status = 'insufficient_evidence'
            result.warnings = [{'code': 'CATALOG_MANUAL_CONTEXT_REQUIRED', 'message': message}]
            return result, [{'type': 'text', 'text': message}]
        if goal == "order":
            result.capability_id = "business.order.get"
            result.data = {"order_id": detail.order_id, "order_status": detail.order_status, "items": detail.items}
            return result, [{"type": "table", "columns": [{"key": "sku_name", "label": "商品"}, {"key": "sku_count", "label": "数量"}], "rows": [{"sku_name": item["sku_name"], "sku_count": str(item["sku_count"])} for item in detail.items], "truncated": False, "rowCount": len(detail.items)}]
        if goal == "logistics":
            result.capability_id = "business.logistics.get"
            async with self.customer_sessions() as session:
                records = await CustomerRepository(session, self.platform_sessions).get_logistics(plan["customer_id"], detail.order_id)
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
        scope = await self.knowledge_scope(line["sku_id"], plan["owner_id"])
        product, documents = scope["product"], scope["documents"]
        plan["product_id"] = product["product_id"] if product else None
        if demo_mapping(scope):
            result.warnings.append({"code": "DEMO_MODEL_MAPPING", "message": "当前商品与型号使用演示映射，并非原订单实物型号的核验结果。"})
        revisions = [document["revision_id"] for document in documents]
        if not revisions:
            return self.insufficient(result, "PRODUCT_SCOPE_REQUIRED", "该商品尚未确认型号或适用的已发布资料，未进行全库猜测检索。")
        if not model_version_matches(product["model_code"], documents):
            return self.insufficient(result, "KNOWLEDGE_SCOPE_CONFLICT", "已关联手册标注的硬件版本与商品型号不一致，请核查适用关联。")
        catalog = scoped_catalog(await self.knowledge.catalog(plan["owner_id"]), documents, product["model_code"])
        requested_scope = resolve_scope(plan["query"], catalog)
        if requested_scope.status == "missing" or (
            requested_scope.status in {"specific", "ambiguous"} and not set(requested_scope.revision_ids).issubset(revisions)
        ):
            return self.insufficient(result, "KNOWLEDGE_SCOPE_CONFLICT", "问题指定的资料或型号版本不属于当前商品适用范围，请核对型号或手册。")
        if requested_scope.status in {"specific", "ambiguous"}:
            revisions = requested_scope.revision_ids
        allowed_documents = [document for document in documents if document["revision_id"] in revisions]
        question = technical_question(plan["query"], product.get("model_code", ""))
        if not question:
            return self.insufficient(result, "TECHNICAL_QUESTION_REQUIRED", "请单独说明设备问题，订单、物流与售后资格由业务查询提供。")
        chunks = await self.knowledge.retrieve(question, owner_id=plan["owner_id"], revision_ids=revisions, model_code=product["model_code"])
        if await self.knowledge_scope(line["sku_id"], plan["owner_id"]) != scope:
            plan["product_id"] = None
            return self.insufficient(result, "KNOWLEDGE_SCOPE_CHANGED", "商品型号或资料适用关联已变化，未使用原检索结果。")
        if not chunks:
            return self.insufficient(result, "KNOWLEDGE_NO_EVIDENCE", "适用资料中未找到足够依据，未生成排查结论。")
        if not evidence_targets_in_scope(chunks, allowed_documents):
            return self.insufficient(result, "KNOWLEDGE_EVIDENCE_SCOPE_MISMATCH", "检索片段与已确认的文档及处理版本不一致，未生成排查结论。")
        result.evidence = [{"evidence_id": chunk.chunk_id, "document_id": chunk.document_id,
                            "revision_id": chunk.revision_id, "chunk_id": chunk.chunk_id, "title": chunk.title,
                            "section": chunk.parent_title, "excerpt": chunk.evidence_excerpt or chunk.content, "page_start": chunk.page_start,
                            "page_end": chunk.page_end} for chunk in chunks]
        async def validate_text() -> None:
            await self.check_publication(plan, detail, line, scope=scope)
            if any(chunk.relation_type for chunk in chunks):
                await self.knowledge.check_relations(chunks, plan["owner_id"])

        decision = assess(question, chunks, allowed_documents, model_code=product["model_code"])
        if decision.status in {"insufficient", "withheld"}:
            return self.insufficient(result, "KNOWLEDGE_NO_EVIDENCE", "当前型号资料不足以支持具体排查结论。")
        question = (
            "仅依据以下资料回答当前技术问题，不讨论订单、物流或售后资格。"
            "手册中的示例网络名称、密码、地址和参数只用于演示，不要当作用户必须设置的值；应说明由用户自行设置。"
            "系列手册涉及可选接口或功能时，提示以设备实际配置为准。技术问题：" + question)
        kwargs = dict(guard=validate_text, order=300 + len(result.warnings), allow_token_delivery=False,
                      assessment=decision, task_guidance=decision.guidance())
        if self.settings.knowledge_governance_read_enabled and context:
            answer_blocks, fallback = await self.knowledge.answer_blocks(question, chunks, context, **kwargs,
                progressive_figures=False)
        else:
            answer, fallback = await self.knowledge.answer_with_fallback(question, chunks, **kwargs)
            answer_blocks = to_blocks(answer, chunks)
        if fallback:
            result.warnings.append({"code": "KNOWLEDGE_EXTRACTIVE_FALLBACK", "message": "仅提供适用资料摘录，未形成完整排查答复。"})
        if await self.knowledge_scope(line["sku_id"], plan["owner_id"]) != scope:
            plan["product_id"] = None
            return self.insufficient(result, "KNOWLEDGE_SCOPE_CHANGED", "资料关联或发布状态已变化，未发布旧资料答复。")
        result.data = {"product": product, "technical_query": question, "knowledge_scope": scope, "mapping_demo": demo_mapping(scope),
                       "answer_kind": "extractive_fallback" if fallback else "model"}
        return result, [{"type": "text", "text": warning["message"]} for warning in result.warnings] + stable_blocks("knowledge", answer_blocks)

    async def knowledge_scope(self, sku_id: str, owner_id: str) -> dict[str, Any]:
        return await self.scopes.knowledge_scope(sku_id, self.settings.knowledge_ingest_collection, self.settings.knowledge_embedding_model, owner_id=owner_id)

    def insufficient(self, result: CapabilityResult, code: str, message: str) -> tuple[CapabilityResult, list[dict[str, Any]]]:
        result.status = "insufficient_evidence"
        result.data = None
        result.evidence = []
        result.warnings.append({"code": code, "message": message})
        return result, [{"type": "text", "text": warning["message"]} for warning in result.warnings]

    def unavailable(self, plan: dict[str, Any], code: str, message: str) -> dict[str, Any]:
        return {"blocks": [{"type": "text", "text": message}], "_case_context": plan, "case_status": "needs_review",
                "outcomes": [{"goal": goal, "status": "insufficient_evidence", "evidence_ids": []} for goal in plan["goals"]],
                "warnings": [{"code": code, "message": message}]}
