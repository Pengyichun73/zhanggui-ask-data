from zhanggui.analytics.nodes import render_schema


def test_render_schema_includes_tables_and_metrics() -> None:
    tables = [
        {
            "name": "fact_order",
            "role": "fact",
            "description": "订单事实表",
            "columns": [
                {"name": "order_amount", "type": "float", "role": "measure", "description": "订单金额"}
            ],
        }
    ]
    metrics = [{"name": "GMV", "description": "成交总额", "relevant_columns": ["fact_order.order_amount"]}]
    rendered = render_schema(tables, metrics)
    assert "fact_order" in rendered
    assert "order_amount" in rendered
    assert "GMV" in rendered
