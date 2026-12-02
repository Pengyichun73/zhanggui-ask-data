from zhanggui.analytics.capability import to_blocks


def test_blocks_include_sql_and_table() -> None:
    blocks = to_blocks(
        {
            "sql": "SELECT region_name, SUM(order_amount) FROM fact_order",
            "rows": [{"region_name": "华南", "total": 100}, {"region_name": "华东", "total": 200}],
            "truncated": True,
        }
    )
    assert blocks[0] == {"type": "sql", "sql": "SELECT region_name, SUM(order_amount) FROM fact_order"}
    table = blocks[1]
    assert table["type"] == "table"
    assert table["truncated"] is True
    assert table["rowCount"] == 2
    assert [column["key"] for column in table["columns"]] == ["region_name", "total"]
    assert table["rows"][0]["total"] == "100"


def test_blocks_handle_empty_rows() -> None:
    blocks = to_blocks({"sql": "SELECT 1", "rows": [], "truncated": False})
    assert blocks[0]["type"] == "sql"
    assert blocks[1]["type"] == "text"


def test_blocks_handle_missing_sql() -> None:
    blocks = to_blocks({})
    assert blocks == [{"type": "text", "text": "未能生成可执行的查询。"}]
