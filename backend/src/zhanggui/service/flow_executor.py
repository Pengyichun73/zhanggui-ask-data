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
from zhanggui.orchestration.harness import invocation_config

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
    if any(word in content for word in ("取消订单", "修改收货", "修改地址", "提交售后", "申请售后")):
        raise PlatformError("ACTION_NOT_IMPLEMENTED", "取消、改址及售后提交涉及业务写入，当前版本未开放。", 501)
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

        checkpointer = self._checkpointer
        if checkpointer is None:
            if self._platform_sessions is None:
                raise PlatformError("DEPENDENCY_UNAVAILABLE", "客服恢复需要平台持久化存储。", 503)
            from zhanggui.service.checkpoints import SqlCheckpointSaver

            checkpointer = SqlCheckpointSaver(self._platform_sessions, run_context=context)

        async with self._sessions() as session:
            repository = CustomerRepository(session)
            catalog = self._cache.catalog()

            if pending and pending.get("flow_id"):
                flow_id = str(pending["flow_id"])
                thread_id = session_id
                if pending.get("thread_id") != session_id:
                    raise PlatformError("STALE_ACTION", "客服挂起会话不匹配。", 409)
            else:
                flow_id = _select_flow(catalog, action_id, str(payload.get("query") or ""))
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
                if not any(task.interrupts for task in snapshot.tasks):
                    raise PlatformError("STALE_ACTION", "原办理已结束或状态不可恢复，请查看会话。", 409)
                options = pending.get("options") or []
                if options and answer not in [option.get("value") for option in options]:
                    raise PlatformError("INVALID_INPUT", "请选择当前有效选项。", 400)
                command = Command(resume={"value": answer, "action_id": action_id})
                result = await graph.ainvoke(command, config=config)
            else:
                initial_slots = {"user_id": self._settings.customer_default_user_id}
                order_id = extract_order_id(str(payload.get("query") or ""))
                if order_id:
                    initial_slots["order_id"] = order_id
                result = await graph.ainvoke(
                    {"slots": initial_slots, "blocks": []},
                    config=config,
                )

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
