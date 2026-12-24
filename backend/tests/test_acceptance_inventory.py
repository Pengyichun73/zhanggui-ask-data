import importlib.util
from pathlib import Path


def inventory_module():
    source = Path(__file__).resolve().parents[2] / "scripts/backend-acceptance-inventory.py"
    spec = importlib.util.spec_from_file_location("backend_acceptance_inventory", source)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def test_inventory_includes_multi_method_routes_and_separates_service_cases():
    records = inventory_module().collect_routes()
    by_id = {record["id"]: record for record in records}
    assert len(by_id) == len(records)
    for method in ["GET", "HEAD"]:
        assert by_id[method + " /api/v1/knowledge/documents/{document_id}/original"]["module"] == "M3"
    assert by_id["POST /api/v1/service-cases"]["module"] == "M7"
    assert by_id["GET /api/v1/sessions"]["module"] == "M6"
    assert all(record["status"] == "pending" and not record["evidence"] for record in records)


def test_ai_scenarios_and_protocol_discovery_are_not_claimed_as_passed():
    module = inventory_module()
    assert {name: len(cases) for name, cases in module.AI_CASES.items()} == {
        "rag": 6, "catalog": 4, "analytics": 6, "service": 4, "auto": 4,
    }
    catalog = module.protocol_catalog()
    assert all(item["status"] == "pending" for items in catalog.values() for item in items)
    assert all(item["scope"] for items in catalog.values() for item in items)
