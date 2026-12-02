"""问数 capability：把图输出转换成统一结果块。"""

import logging
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager
from typing import Any

from langchain.chat_models import init_chat_model

from zhanggui.analytics.es_repository import ValueIndex
from zhanggui.analytics.graph import graph
from zhanggui.analytics.milvus_repository import MilvusVectorStore
from zhanggui.analytics.providers import SiliconFlowEmbeddings, SiliconFlowReranker
from zhanggui.analytics.repository import DataWarehouseRepository, MetaRepository
from zhanggui.analytics.state import DataAgentContext
from zhanggui.core.config import Settings
from zhanggui.core.errors import PlatformError

logger = logging.getLogger(__name__)


def _build_llm(settings: Settings) -> Any:
    if not settings.llm_model:
        raise PlatformError("CONFIGURATION_REQUIRED", "缺少 LLM_MODEL 配置。", 503)
    kwargs: dict[str, Any] = {
        "model": settings.llm_model,
        "model_provider": settings.llm_provider,
        "timeout": settings.llm_timeout_seconds,
        "temperature": 0,
    }
    # 本地 Magpie 网关不校验 key，但 OpenAI SDK 要求非空值。
    api_key = settings.llm_api_key.get_secret_value().strip() if settings.llm_api_key else ""
    kwargs["api_key"] = api_key or "local-gateway"
    if settings.llm_base_url:
        kwargs["base_url"] = settings.llm_base_url
    return init_chat_model(**kwargs)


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

    if not blocks:
        blocks.append({"type": "text", "text": "未能生成可执行的查询。"})
    return blocks


class AnalyticsExecutor:
    def __init__(self, settings: Settings, session_factory: Any) -> None:
        self._settings = settings
        self._sessions = session_factory

    @asynccontextmanager
    async def _dependencies(self) -> AsyncIterator[DataAgentContext]:
        vectors = MilvusVectorStore(self._settings)
        values = ValueIndex(self._settings)
        try:
            async with self._sessions["meta"]() as meta_session:
                async with self._sessions["dw"]() as dw_session:
                    yield DataAgentContext(
                        llm=_build_llm(self._settings),
                        embeddings=SiliconFlowEmbeddings(self._settings),
                        reranker=SiliconFlowReranker(self._settings),
                        vectors=vectors,
                        values=values,
                        meta=MetaRepository(meta_session),
                        warehouse=DataWarehouseRepository(
                            dw_session,
                            max_rows=self._settings.analytics_max_result_rows,
                            timeout_seconds=self._settings.analytics_query_timeout_seconds,
                        ),
                    )
        finally:
            await values.close()
            vectors.close()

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

        try:
            async with self._dependencies() as agent_context:
                state = await graph.ainvoke({"query": query}, context=agent_context)
        except PlatformError:
            raise
        except Exception as exc:  # noqa: BLE001 - 统一转成安全错误
            logger.exception("Analytics run failed", extra={"run_id": getattr(context, "run_id", None)})
            raise PlatformError("ANALYTICS_FAILED", "问数执行失败，请稍后重试。", 500) from exc

        return {"blocks": to_blocks(state)}
