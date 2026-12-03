from types import SimpleNamespace
from unittest.mock import AsyncMock

import pytest

from zhanggui.analytics.indexing import _column_points, _metric_points
from zhanggui.analytics.repository import MetaRepository, _json_array
from zhanggui.core.errors import PlatformError


@pytest.mark.parametrize("value,expected", [
    (None, []), ([], []), ('["华东", "华南"]', ["华东", "华南"]),
    (["金额"], ["金额"]), ('[1,2]', [1, 2]),
])
def test_json_array_preserves_items(value, expected):
    assert _json_array(value) == expected


@pytest.mark.parametrize("value", ['"销售额"', '{"name":"金额"}', 'invalid', 12])
def test_invalid_metadata_is_rejected(value):
    with pytest.raises(PlatformError) as caught:
        _json_array(value)
    assert caught.value.code == "METADATA_INVALID"


@pytest.mark.asyncio
async def test_column_json_produces_complete_alias_and_value_points():
    row = {"id": "dim_region.region_name", "name": "region_name", "type": "varchar",
           "role": "dimension", "description": "地区名称", "table_id": "dim_region",
           "alias": '["地区", "大区"]', "examples": '["华东", "华南"]'}
    rows = SimpleNamespace(mappings=lambda: [row])
    column = (await MetaRepository(SimpleNamespace(execute=AsyncMock(return_value=rows))).list_columns())[0]
    assert column.examples == ["华东", "华南"]
    assert [point.text for point in _column_points(column) if point.kind == "alias"] == ["地区", "大区"]


@pytest.mark.asyncio
async def test_metric_json_preserves_qualified_column_ids():
    row = {"id": "GMV", "name": "GMV", "description": "成交额",
           "relevant_columns": '["fact_order.order_amount"]', "alias": '["销售总额"]'}
    rows = SimpleNamespace(mappings=lambda: [row])
    metric = (await MetaRepository(SimpleNamespace(execute=AsyncMock(return_value=rows))).list_metrics())[0]
    assert metric.relevant_columns == ["fact_order.order_amount"]
    assert [point.text for point in _metric_points(metric) if point.kind == "alias"] == ["销售总额"]
