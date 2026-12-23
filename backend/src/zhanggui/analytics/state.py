"""问数图的状态与运行时上下文。"""

from dataclasses import dataclass, field
from typing import Any, TypedDict


class DataAgentState(TypedDict, total=False):
    query: str
    non_monetary_mcp: bool
    keywords: list[str]
    keyword_vectors: list[list[float]]
    fast_path: bool
    required_tables: list[str]
    required_metrics: list[str]
    retrieved_columns: list[dict[str, Any]]
    retrieved_values: list[dict[str, Any]]
    retrieved_metrics: list[dict[str, Any]]
    table_infos: list[dict[str, Any]]
    metric_infos: list[dict[str, Any]]
    date_info: dict[str, Any]
    db_info: dict[str, Any]
    sql: str
    executed_sql: str
    error: str | None
    correction_attempts: int
    rows: list[dict[str, Any]]
    truncated: bool


@dataclass(slots=True)
class DataAgentContext:
    """图执行期间共享的依赖。每次运行创建一份，不跨请求复用。"""

    llm: Any
    embeddings: Any
    reranker: Any
    vectors: Any
    values: Any
    meta: Any
    warehouse: Any
    prompts: dict[str, str] = field(default_factory=dict)
    sql_llm: Any = None
    sql_context_max_chars: int | None = None
