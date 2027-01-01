"""客服 Flow 执行器：把编译后的 LangGraph 图接到 capability 协议。

只读范围：订单选择、订单详情、物流查询、售后资格检查。
写入动作由 NotImplementedAction 显式拒绝。
"""

from __future__ import annotations

import logging
import hashlib
import uuid
from pathlib import Path
from typing import Any

from langgraph.types import Command

from zhanggui.core.config import PROJECT_ROOT, Settings
from zhanggui.core.errors import PlatformError
from zhanggui.service.actions import build_action_registry
from zhanggui.service.flows.compiler import CompileContext, compile_flow
from zhanggui.service.flows.loader import FlowCatalog, load_catalog
from zhanggui.service.repository import CustomerRepository
from zhanggui.service.intents import ServiceIntent, detect_intent, extract_order_id
from zhanggui.service.routing import ensure_readonly_request, readonly_goals
from zhanggui.orchestration.harness import invocation_config
from zhanggui.unified.repository import ScopeRepository

logger = logging.getLogger(__name__)


class FlowCatalogCache:
    """按需加载并缓存校验后的 flow 目录。"""

    def __init__(self, settings: Settings) -> None:
        self._settings = settings
        self._catalog: FlowCatalog | None = None
        self._actions = build_action_registry()

    @property
    def actions(self):
        return self._actions

    def catalog(self) -> FlowCatalog:
        if self._catalog is None:
            flows_dir = Path(self._settings.service_flows_dir)
            domains_dir = Path(self._settings.service_domains_dir)
            if not flows_dir.is_absolute():
                flows_dir = PROJECT_ROOT / flows_dir
            if not domains_dir.is_absolute():
                domains_dir = PROJECT_ROOT / domains_dir
            self._catalog, result = load_catalog(
                flows_dir,
                domains_dir,
                self._actions.keys(),
                raise_on_error=True,
            )
            if not result.ok:
                logger.warning(
                    "Service flow validation issues: %s",
                    [issue.message for issue in result.issues],
                )
        return self._catalog


def _select_flow(catalog: FlowCatalog, action_id: str, query: str = "") -> str:
    """把 action_id 映射到 flow。

    约定：`action_id` 可以是 `flow:<flow_id>`，也可以是 `start:<flow_id>`。
    其它值按关键字匹配 flow description，匹配不到时报错，不猜测。
    """
    ensure_readonly_request(query)
    if action_id.startswith("flow:") or action_id.startswith("start:"):
        flow_id = action_id.split(":", 1)[1]
        if flow_id not in catalog.flows:
            raise PlatformError("FLOW_NOT_FOUND", f"未找到 Flow {flow_id}。", 404)
        return flow_id
    if action_id.startswith("select_order:"):
        # 订单选择是 collect 步骤的恢复值，由 pending_action 携带 flow_id
        raise PlatformError("INVALID_ACTION", "订单选择需通过 pending_action 恢复。", 400)
    content = query.strip()
    if content.startswith("flow:"):
        return _select_flow(catalog, content)
    selected = {
        ServiceIntent.ORDER_LIST: "query_order_detail",
        ServiceIntent.ORDER_DETAIL: "query_order_detail",
        ServiceIntent.LOGISTICS: "query_shipping_order_logistics",
        ServiceIntent.POSTSALE_CHECK: "check_postsale",
    }.get(detect_intent(content))
    if selected:
        return selected
    raise PlatformError(
        "FLOW_NOT_FOUND", f"无法从 action_id `{action_id}` 确定 Flow。", 404
    )


class CustomerFlowExecutor:
    def __init__(self, settings: Settings, session_factory: Any, platform_sessions: Any = None, *, checkpointer: Any = None) -> None:
        self._settings = settings
        self._sessions = session_factory
        self._cache = FlowCatalogCache(settings)
        self._platform_sessions = platform_sessions
        self._checkpointer = checkpointer
        if settings.service_flow_validate_on_startup:
            self._cache.catalog()

    def _graph(self, flow_id: str, repository: CustomerRepository, checkpointer: Any) -> Any:
        catalog = self._cache.catalog()
        flow = catalog.flows[flow_id]
        context = CompileContext(
            flow_id=flow_id,
            flow=flow,
            actions=self._cache.actions,
            settings=self._settings,
            repository=repository,
            domain=catalog.domain,
        )
        return compile_flow(context, checkpointer=checkpointer)

    async def execute(self, payload: dict[str, Any], context: Any) -> dict[str, Any]:
        if self._sessions is None:
            raise PlatformError(
                "DEPENDENCY_UNAVAILABLE", "请配置 CUSTOMER_DATABASE_URL 后再使用客服办理。", 503
            )
        session_id = getattr(context, "session_id", "")
        if not session_id:
            raise PlatformError("INVALID_CONTEXT", "客服执行缺少会话标识。", 500)
        action_id = str(payload.get("action_id") or "")
        pending = payload.get("pending_action") or {}
        answer = payload.get("answer")
        query = str(payload.get("query") or pending.get("query") or "")

        if pending.get("kind") == "service_goals" or (
            not pending and not action_id and not query.startswith("flow:") and len(readonly_goals(query)) > 1
        ):
            if not getattr(context, "owner_id", "") or self._platform_sessions is None:
                raise PlatformError("CUSTOMER_SCOPE_REQUIRED", "客服查询需要明确的业务客户授权。", 403)
            from zhanggui.unified.capability import UnifiedServiceExecutor

            executor = UnifiedServiceExecutor(self._settings, self._platform_sessions, self._sessions)
            return await executor.execute_direct(payload, context)

        if pending.get("kind") == "select_customer":
            action_id = "flow:" + str(pending.get("flow_id") or "")
        flow_id = str(pending["flow_id"]) if pending.get("flow_id") else _select_flow(self._cache.catalog(), action_id, query)
        if flow_id in {"apply_postsale", "modify_order_receive_info", "cancel_order", "switch_user_id"}:
            raise PlatformError("ACTION_NOT_IMPLEMENTED", "该办理涉及写入或身份切换，当前版本未开放。", 501)
        owner_id = getattr(context, "owner_id", "")
        if not owner_id or self._platform_sessions is None:
            raise PlatformError("CUSTOMER_SCOPE_REQUIRED", "客服查询需要明确的业务客户授权。", 403)
        scopes = ScopeRepository(self._platform_sessions)
        grants = await scopes.grants(owner_id)
        customer_ids = {grant["customer_id"] for grant in grants}
        if not customer_ids or len(customer_ids) > 100:
            raise PlatformError("CUSTOMER_SCOPE_REQUIRED", "当前身份没有可用的业务客户范围。", 403)
        customer_id = pending.get("customer_id")
        if pending.get("kind") == "select_customer":
            if answer not in customer_ids or answer not in {option.get("value") for option in pending.get("options", [])}:
                raise PlatformError("STALE_ACTION", "客户选项或授权已变化，请重新查询。", 409)
            customer_id = answer
            pending = {}
        elif pending and customer_id not in customer_ids:
            raise PlatformError("CUSTOMER_SCOPE_REQUIRED", "原办理的客户授权已变化，请重新查询。", 403)
        if customer_id is None:
            if len(customer_ids) == 1:
                customer_id = next(iter(customer_ids))
            else:
                options = [{"action_id": "select_customer:" + str(uuid.uuid4()), "label": "客户 " + value, "value": value}
                           for value in sorted(customer_ids)]
                return {"status": "awaiting_input", "blocks": [],
                        "interaction": {"interaction_id": str(uuid.uuid4()), "question": "请选择已授权的业务客户。", "options": options},
                        "pending_action": {"kind": "select_customer", "flow_id": flow_id, "query": query, "options": options}}

        checkpointer = self._checkpointer
        if checkpointer is None:
            if self._platform_sessions is None:
                raise PlatformError("DEPENDENCY_UNAVAILABLE", "客服恢复需要平台持久化存储。", 503)
            from zhanggui.service.checkpoints import SqlCheckpointSaver

            checkpointer = SqlCheckpointSaver(self._platform_sessions, run_context=context)

        async with self._sessions() as session:
            repository = CustomerRepository(session, self._platform_sessions)
            catalog = self._cache.catalog()

            if pending and pending.get("flow_id"):
                flow_id = str(pending["flow_id"])
                thread_id = session_id
                if pending.get("thread_id") != session_id:
                    raise PlatformError("STALE_ACTION", "客服挂起会话不匹配。", 409)
            else:
                thread_id = session_id

            if flow_id in {"apply_postsale", "modify_order_receive_info", "cancel_order", "switch_user_id"}:
                raise PlatformError("ACTION_NOT_IMPLEMENTED", "该办理涉及写入或身份切换，当前版本未开放。", 501)
            if flow_id not in catalog.flows:
                raise PlatformError("FLOW_NOT_FOUND", "挂起流程已不再提供。", 409)
            revision = hashlib.sha256(catalog.flows[flow_id].model_dump_json().encode()).hexdigest()
            if pending and pending.get("flow_revision") != revision:
                raise PlatformError("STALE_ACTION", "流程定义已更新，请结束旧流程后重新查询。", 409)
            graph = self._graph(flow_id, repository, checkpointer)
            namespace = ""
            config = {
                **invocation_config(version=revision[:16]),
                "configurable": {"thread_id": thread_id, "checkpoint_ns": namespace},
            }
            logger.info("service.flow.selected", extra={"step_id": flow_id, "prompt_version": revision[:16]})
            if pending.get("checkpoint_id"):
                config["configurable"]["checkpoint_id"] = pending["checkpoint_id"]

            if pending:
                snapshot = await graph.aget_state(config)
                if snapshot.values.get("slots", {}).get("user_id") != customer_id:
                    raise PlatformError("CUSTOMER_SCOPE_REQUIRED", "原办理与当前客户范围不匹配。", 403)
                original_order = snapshot.values.get("slots", {}).get("order_id")
                if original_order and original_order != "false" and not await repository.get_order(customer_id, original_order):
                    raise PlatformError("ORDER_NOT_FOUND", "记录不存在或当前账号不可访问。", 404)
                if not any(task.interrupts for task in snapshot.tasks):
                    raise PlatformError("STALE_ACTION", "原办理已结束或状态不可恢复，请查看会话。", 409)
                options = pending.get("options") or []
                if options and answer not in [option.get("value") for option in options]:
                    raise PlatformError("INVALID_INPUT", "请选择当前有效选项。", 400)
                if any(str(option.get("action_id", "")).startswith("select_order:") for option in options):
                    if not await repository.get_order(customer_id, answer):
                        raise PlatformError("ORDER_NOT_FOUND", "记录不存在或当前账号不可访问。", 404)
                command = Command(resume={"value": answer, "action_id": action_id})
                result = await graph.ainvoke(command, config=config)
            else:
                initial_slots = {"user_id": customer_id}
                order_id = extract_order_id(query)
                if order_id:
                    initial_slots["order_id"] = order_id
                result = await graph.ainvoke(
                    {"slots": initial_slots, "blocks": [], "warnings": []},
                    config=config,
                )

            if not any(grant["customer_id"] == customer_id for grant in await scopes.grants(owner_id)):
                raise PlatformError("CUSTOMER_SCOPE_REQUIRED", "业务客户授权已变化，本轮结果未发布。", 403)
            latest_config = {"configurable": {"thread_id": thread_id}}
            interrupted = await _pending_interrupt(graph, latest_config)
            if interrupted is not None:
                checkpoint = await graph.aget_state(latest_config)
                options = [
                    {**option, "value": option.get("value", str(option.get("action_id", "")).partition(":")[2])}
                    for option in interrupted.get("options") or []
                ]
                return {
                    "status": "awaiting_input",
                    "service": {"flow_id": flow_id, "step_id": interrupted.get("step_id"), "slots": result.get("slots", {})},
                    "blocks": list(interrupted.get("blocks") or []),
                    "interaction": {
                        "interaction_id": str(uuid.uuid4()),
                        "question": interrupted.get("question") or "请继续办理。",
                        "source": "service",
                        "flow_id": flow_id,
                        "step_id": interrupted.get("step_id"),
                        "slot": interrupted.get("slot"),
                        "options": options,
                    },
                    "pending_action": {
                        "flow_id": flow_id,
                        "customer_id": customer_id,
                        "thread_id": thread_id,
                        "checkpoint_ns": namespace,
                        "checkpoint_id": checkpoint.config["configurable"]["checkpoint_id"],
                        "flow_revision": revision,
                        "options": options,
                        "step_id": interrupted.get("step_id"),
                        "slot": interrupted.get("slot"),
                    },
                }

            return {
                "blocks": list(result.get("blocks") or []),
                **({"warnings": result["warnings"]} if result.get("warnings") else {}),
                "service": {
                    "flow_id": flow_id,
                    "step_id": result.get("step_id"),
                    "slots": result.get("slots") or {},
                },
            }


async def _pending_interrupt(graph: Any, config: dict[str, Any]) -> dict[str, Any] | None:
    """读取图的挂起状态；存在 interrupt 时返回其 payload。"""
    snapshot = await graph.aget_state(config)
    for task in getattr(snapshot, "tasks", ()) or ():
        interrupts = getattr(task, "interrupts", ()) or ()
        for item in interrupts:
            value = getattr(item, "value", None)
            if isinstance(value, dict):
                return value
    return None
