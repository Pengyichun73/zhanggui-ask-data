import importlib.util
from pathlib import Path

import pytest


def load_script(name):
    path = Path(__file__).resolve().parents[2] / "scripts" / name
    spec = importlib.util.spec_from_file_location(name.replace("-", "_"), path)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


verification = load_script("verify-platform.py")
data_probe = load_script("verify-platform-data.py")


@pytest.mark.parametrize("actual,expected,passed", [
    ([{"地区": "华东", "金额": "12.50"}], [{"region_name": "华东", "sales_total": 12.5}], True),
    ([{"地区": "华东", "金额": "12.6"}], [{"region_name": "华东", "sales_total": 12.5}], False),
    ([{"地区": "华东", "金额": "NaN"}], [{"region_name": "华东", "sales_total": 12.5}], False),
    ([], [], False),
    ([{"地区": "华东", "金额": 12.5}], [], False),
    ([{"地区": "华东", "金额": 1}, {"地区": "华东", "金额": 2}],
     [{"region_name": "华东", "sales_total": 1}, {"region_name": "华南", "sales_total": 2}], False),
])
def test_acceptance_aggregate_does_not_accept_missing_or_wrong_results(actual, expected, passed):
    assert verification.aggregate_matches(actual, expected) is passed


def test_migration_fingerprint_preserves_sparse_keys_and_row_order_independence():
    rows = [{"id": 1, "sparse": {12: 0.25}}, {"id": 2, "name": "华东"}]
    json_rows = [{"id": 2, "name": "华东"}, {"id": 1, "sparse": {"12": 0.25}}]
    assert data_probe.fingerprint(rows) == data_probe.fingerprint(json_rows)
    assert data_probe.fingerprint(rows) != data_probe.fingerprint(rows[:1])
