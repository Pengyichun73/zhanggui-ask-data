import os
import subprocess
import sys
from pathlib import Path

import pytest


BACKEND = Path(__file__).resolve().parents[1]


def _run_cli(directory: Path, flows: Path | None = None) -> subprocess.CompletedProcess[str]:
    environment = dict(os.environ)
    environment.pop("SERVICE_FLOWS_DIR", None)
    environment.pop("SERVICE_DOMAINS_DIR", None)
    environment["PYTHONPATH"] = str(BACKEND / "src")
    environment["PYTHONIOENCODING"] = "utf-8"
    if flows is not None:
        environment["SERVICE_FLOWS_DIR"] = str(flows)
    environment["SERVICE_DOMAINS_DIR"] = str(BACKEND / "resources" / "service" / "domains")
    return subprocess.run(
        [sys.executable, "-m", "zhanggui.service.flows.validate"],
        cwd=directory, env=environment, capture_output=True, text=True, encoding="utf-8",
        timeout=30,
    )


@pytest.mark.parametrize("flows", [None, Path("backend/resources/service/flows")])
def test_cli_validates_packaged_resources_from_another_directory(tmp_path: Path, flows: Path | None) -> None:
    result = _run_cli(tmp_path, flows)
    assert result.returncode == 0, result.stderr
    assert "Flow 校验通过" in result.stdout
    assert "Traceback" not in result.stderr


@pytest.mark.parametrize("steps, expected_code", [
    ('  - collect: ghost\n', "UNDECLARED_SLOT"),
    ('  - collect: order_id\n    next:\n      - else:\n          - collect: order_id\n            typo: true\n', "FLOW_INVALID"),
    ('  - id: same\n    collect: order_id\n  - id: same\n    collect: order_id\n', "DUPLICATE_STEP_ID"),
])
def test_cli_reports_invalid_flows_without_a_traceback(
    tmp_path: Path, steps: str, expected_code: str
) -> None:
    flows = tmp_path / "flows"
    flows.mkdir()
    (flows / "invalid.yml").write_text("flows:\n  invalid:\n    steps:\n" + "".join(
        "    " + line for line in steps.splitlines(keepends=True)
    ), encoding="utf-8")
    result = _run_cli(tmp_path, flows)
    assert result.returncode == 1
    assert expected_code in result.stderr
    assert "Traceback" not in result.stderr
