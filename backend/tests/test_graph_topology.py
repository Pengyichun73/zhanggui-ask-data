from zhanggui.analytics.graph import graph


def test_graph_has_expected_nodes() -> None:
    nodes = set(graph.get_graph().nodes)
    expected = {
        "extract_keywords",
        "recall_column",
        "recall_value",
        "recall_metric",
        "merge_retrieved_info",
        "filter_table",
        "filter_metric",
        "add_extra_context",
        "generate_sql",
        "validate_sql",
        "correct_sql",
        "execute_sql",
    }
    assert expected <= nodes


def test_graph_edges_route_validate_to_correct() -> None:
    edges = graph.get_graph().edges
    pairs = {(edge.source, edge.target) for edge in edges}
    assert ("validate_sql", "execute_sql") in pairs
    assert ("validate_sql", "correct_sql") in pairs
    # 纠正结果必须回到校验，不能直接执行。
    assert ("correct_sql", "validate_sql") in pairs
