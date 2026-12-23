"""问数 capability：把图输出转换成统一结果块。"""

import logging
from collections.abc import AsyncIterator
from contextlib import aclosing, asynccontextmanager, suppress
from typing import Any

from zhanggui.analytics import prompts
from zhanggui.analytics.deterministic import compile_query, ensure_query_contract, parse_query
from zhanggui.analytics.presentation import build_presentation
from zhanggui.analytics.result_contract import RESULT_VERSION
from zhanggui.analytics.es_repository import ValueIndex
from zhanggui.analytics.graph import graph
from zhanggui.analytics.milvus_repository import MilvusVectorStore
from zhanggui.analytics.providers import SiliconFlowEmbeddings, SiliconFlowReranker
from zhanggui.analytics.repository import DataWarehouseRepository, MetaRepository, MetaCatalog
from zhanggui.analytics.state import DataAgentContext
from zhanggui.analytics.sql_guard import ensure_explainable_sql, ensure_grouping_intent
from zhanggui.core.config import Settings
from zhanggui.core.errors import PlatformError
from zhanggui.core.async_io import blocking_io
from zhanggui.mcp.policy import ensure_non_monetary_analytics_query, ensure_non_monetary_analytics_sql
from zhanggui.orchestration.harness import invocation_config, publish_progress
from zhanggui.orchestration.models import build_llm as _build_llm, prompt_version

logger = logging.getLogger(__name__)


@asynccontextmanager
async def _query_step(step_id: str, step: str) -> AsyncIterator[None]:
    event = {"type": "progress", "step_id": step_id, "step": step}
    await publish_progress({**event, "status": "running"})
    try:
        yield
    except BaseException as error:
        if isinstance(error, Exception) and getattr(error, "code", None) != "WORKER_LEASE_LOST":
            with suppress(Exception):
                await publish_progress({**event, "status": "error"})
        raise
    await publish_progress({**event, "status": "success"})


def to_blocks(state: dict[str, Any]) -> list[dict[str, Any]]:
    """把最终状态转成前端可直接渲染的结果块。"""
    sql = (state.get("sql") or "").strip()
    rows = state.get("rows") or []
    truncated = bool(state.get("truncated"))

    blocks: list[dict[str, Any]] = []
    if sql:
        blocks.append({"type": "sql", "sql": sql})

    columns: list[str] = []
    for row in rows:
        for key in row:
            if key not in columns:
                columns.append(key)
    if columns:
        blocks.append(
            {
                "type": "table",
                "columns": [{"key": key, "label": key} for key in columns],
                "rows": [
                    {key: "" if row.get(key) is None else str(row.get(key)) for key in columns}
                    for row in rows
                ],
                "truncated": truncated,
                "rowCount": len(rows),
            }
        )
    elif sql:
        blocks.append({"type": "text", "text": "查询已执行，但没有返回数据行。"})

    presentation = build_presentation(state) if columns else None
    if presentation is not None:
        table_id, dataset, extensions = presentation
        blocks[-1].update({"id": table_id, "dataset": dataset})
        blocks.extend(extensions)

    if not blocks:
        blocks.append({"type": "text", "text": "未能生成可执行的查询。"})
    return blocks


class AnalyticsExecutor:
    def __init__(self, settings: Settings, session_factory: Any) -> None:
        self._settings = settings
        self._sessions = session_factory
        self._catalog = MetaCatalog(session_factory.get("meta"))

    async def _deterministic(self, query: str, *, non_monetary_mcp: bool = False) -> dict[str, Any] | None:
        if not self._settings.analytics_deterministic_enabled:
            return None
        plan = parse_query(query)
        if plan is None:
            return None
        async with self._sessions["meta"]() as meta_session:
            async with self._sessions["dw"]() as dw_session:
                warehouse = DataWarehouseRepository(
                    dw_session,
                    max_rows=self._settings.analytics_max_result_rows,
                    timeout_seconds=self._settings.analytics_query_timeout_seconds,
                )
                async with _query_step("compile_sql", "按批准口径编译查询"):
                    repository = MetaRepository(meta_session, await self._catalog.get())
                    state = await compile_query(plan, repository, warehouse)
                async with _query_step("validate_sql", "校验 SQL"):
                    if non_monetary_mcp:
                        ensure_non_monetary_analytics_sql(state["sql"])
                    ensure_explainable_sql(state["sql"])
                    ensure_grouping_intent(query, state["sql"])
                    try:
                        await warehouse.explain(state["sql"])
                    except PlatformError:
                        raise
                    except Exception as error:
                        raise PlatformError(
                            "SQL_VALIDATION_FAILED", "确定性查询未通过数据库校验，已停止执行，请维护者核对。", 422,
                        ) from error
                async with _query_step("execute_sql", "执行查询"):
                    rows, truncated = await warehouse.execute_readonly(state["sql"])
                    state.update(rows=rows, truncated=truncated, executed_sql=state["sql"])
        logger.info("analytics.query.completed", extra={
            "deterministic": True, "result_rows": len(rows), "truncated": truncated,
        })
        return {"schema_version": RESULT_VERSION, "blocks": to_blocks(state), "processing_path": "deterministic"}

    @asynccontextmanager
    async def _dependencies(self) -> AsyncIterator[DataAgentContext]:
        options: dict[str, Any] = {}
        if self._settings.analytics_llm_reasoning_effort is not None:
            options["reasoning_effort"] = self._settings.analytics_llm_reasoning_effort
        if self._settings.analytics_llm_max_output_tokens is not None:
            options["max_tokens"] = self._settings.analytics_llm_max_output_tokens
        if options and self._settings.llm_provider != "openai":
            raise PlatformError("CONFIGURATION_REQUIRED", "问数专用推理及输出参数目前仅支持 OpenAI 兼容连接，请清除这些覆盖配置。", 503)
        llm = _build_llm(self._settings)
        sql_llm = llm
        if self._settings.analytics_llm_model:
            sql_llm = _build_llm(self._settings.model_copy(update={"llm_model": self._settings.analytics_llm_model}))
        if options:
            sql_llm = sql_llm.bind(**options)
        vectors = MilvusVectorStore(self._settings)
        values = ValueIndex(self._settings)
        try:
            await blocking_io(lambda: vectors.client)
            async with self._sessions["meta"]() as meta_session:
                async with self._sessions["dw"]() as dw_session:
                    meta = MetaRepository(meta_session, await self._catalog.get())
                    yield DataAgentContext(
                        llm=llm,
                        sql_llm=sql_llm,
                        sql_context_max_chars=self._settings.analytics_context_max_chars if self._settings.analytics_compact_context_enabled else None,
                        embeddings=SiliconFlowEmbeddings(self._settings),
                        reranker=SiliconFlowReranker(self._settings),
                        vectors=vectors,
                        values=values,
                        meta=meta,
                        warehouse=DataWarehouseRepository(
                            dw_session,
                            max_rows=self._settings.analytics_max_result_rows,
                            timeout_seconds=self._settings.analytics_query_timeout_seconds,
                        ),
                        prompts={"fast_path": "enabled" if self._settings.analytics_fast_path_enabled else "disabled",
                                 "batch_retrieval": "enabled" if self._settings.analytics_batch_retrieval_enabled else "disabled"},
                    )
        finally:
            await values.close()
            await blocking_io(vectors.close)

    async def execute(self, payload: dict[str, Any], context: Any) -> dict[str, Any]:
        query = str(payload.get("query") or "").strip()
        if not query:
            raise PlatformError("QUERY_EMPTY", "查询内容不能为空。", 400)
        if self._sessions.get("meta") is None or self._sessions.get("dw") is None:
            raise PlatformError(
                "DEPENDENCY_UNAVAILABLE",
                "请配置 ANALYTICS_META_DATABASE_URL 与 ANALYTICS_DW_DATABASE_URL。",
                503,
            )
        ensure_query_contract(query)
        mcp_request = payload.get("mcp_request")
        non_monetary_mcp = isinstance(mcp_request, dict) and mcp_request.get("non_monetary_analytics") is True
        if non_monetary_mcp:
            ensure_non_monetary_analytics_query(query)

        try:
            deterministic_result = await self._deterministic(query, non_monetary_mcp=non_monetary_mcp)
            if deterministic_result is not None:
                return deterministic_result
            async with self._dependencies() as agent_context:
                version = prompt_version(
                    value for name, value in vars(prompts).items() if name.isupper() and isinstance(value, str)
                )
                state: dict[str, Any] = {}
                active_steps: dict[str, dict[str, Any]] = {}
                try:
                    stream = graph.astream(
                        {"query": query, "non_monetary_mcp": non_monetary_mcp}, context=agent_context,
                        config=invocation_config(version=version), stream_mode=["custom", "values"],
                    )
                    async with aclosing(stream):
                        async for mode, value in stream:
                            if mode == "values":
                                state = value
                            elif mode == "custom" and isinstance(value, dict) and value.get("type") == "progress":
                                step = str(value.get("step") or "执行中")
                                if value.get("status") == "running":
                                    active_steps[step] = value
                                else:
                                    active_steps.pop(step, None)
                                await publish_progress(value)
                except BaseException as error:
                    if isinstance(error, Exception) and getattr(error, "code", None) != "WORKER_LEASE_LOST":
                        for event in active_steps.values():
                            with suppress(Exception):
                                await publish_progress({**event, "status": "error"})
                    raise
        except PlatformError:
            raise
        except Exception as exc:  # noqa: BLE001 - 统一转成安全错误
            logger.warning("analytics.failed", extra={"exception_type": type(exc).__name__})
            raise PlatformError("ANALYTICS_FAILED", "问数执行失败，请稍后重试。", 500) from exc

        logger.info("analytics.query.completed", extra={
            "result_rows": len(state.get("rows") or []), "truncated": bool(state.get("truncated")),
        })
        return {"schema_version": RESULT_VERSION, "blocks": to_blocks(state), "processing_path": "model"}
