from pathlib import Path

import pytest
import yaml


ROOT = Path(__file__).resolve().parents[3]


@pytest.mark.parametrize("filename", ["docker-compose.yml", "docker-compose.local.yml"])
def test_application_services_inherit_explicit_rotation(filename):
    configuration = yaml.safe_load((ROOT / filename).read_text(encoding="utf-8"))
    for service in ("api", "worker", "knowledge-ingest", "analytics-reindex"):
        logging = configuration["services"][service]["logging"]
        assert logging == {"driver": "local", "options": {"max-size": "10m", "max-file": "3"}}


def test_frontend_proxy_has_bounded_log_storage():
    configuration = yaml.safe_load((ROOT / "docker-compose.local.yml").read_text(encoding="utf-8"))
    assert configuration["services"]["frontend"]["logging"] == {
        "driver": "local", "options": {"max-size": "10m", "max-file": "3"},
    }
