"""问数 LangGraph 图。

拓扑：理解 → 三路召回 → 合并 → 筛表/筛指标 → 补上下文 → 生成 → 校验
→（失败则纠正一次）→ 只读执行。图本身不持有客户端，依赖全部来自 Runtime 上下文。
"""

from typing import Any

from langgraph.graph import END, START, StateGraph

from zhanggui.analytics import nodes
from zhanggui.analytics.state import DataAgentContext, DataAgentState


def build_graph() -> Any:
    builder = StateGraph(state_schema=DataAgentState, context_schema=DataAgentContext)

    builder.add_node("extract_keywords", nodes.extract_keywords)
    builder.add_node("recall_column", nodes.recall_column)
    builder.add_node("recall_value", nodes.recall_value)
    builder.add_node("recall_metric", nodes.recall_metric)
    builder.add_node("merge_retrieved_info", nodes.merge_retrieved_info)
    builder.add_node("filter_table", nodes.filter_table)
    builder.add_node("filter_metric", nodes.filter_metric)
    builder.add_node("add_extra_context", nodes.add_extra_context)
    builder.add_node("generate_sql", nodes.generate_sql)
    builder.add_node("validate_sql", nodes.validate_sql)
    builder.add_node("correct_sql", nodes.correct_sql)
    builder.add_node("execute_sql", nodes.execute_sql)

    builder.add_edge(START, "extract_keywords")
    builder.add_edge("extract_keywords", "recall_column")
    builder.add_edge("extract_keywords", "recall_value")
    builder.add_edge("extract_keywords", "recall_metric")
    builder.add_edge("recall_column", "merge_retrieved_info")
    builder.add_edge("recall_value", "merge_retrieved_info")
    builder.add_edge("recall_metric", "merge_retrieved_info")
    builder.add_edge("merge_retrieved_info", "filter_table")
    builder.add_edge("merge_retrieved_info", "filter_metric")
    builder.add_edge("filter_table", "add_extra_context")
    builder.add_edge("filter_metric", "add_extra_context")
    builder.add_edge("add_extra_context", "generate_sql")
    builder.add_edge("generate_sql", "validate_sql")
    builder.add_conditional_edges(
        "validate_sql",
        lambda state: "correct_sql" if state.get("error") is not None else "execute_sql",
        {"execute_sql": "execute_sql", "correct_sql": "correct_sql"},
    )
    # 纠正后必须重新校验；校验节点在已纠正过一次仍失败时会终止，不会无限循环。
    builder.add_edge("correct_sql", "validate_sql")
    builder.add_edge("execute_sql", END)

    return builder.compile()


graph = build_graph()
