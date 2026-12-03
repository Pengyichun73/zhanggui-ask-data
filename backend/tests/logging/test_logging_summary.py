import importlib.util
import json
from pathlib import Path
import subprocess
import sys

import pytest


ROOT = Path(__file__).resolve().parents[3]
SCRIPT = ROOT / "scripts" / "summarize-ai-logs.py"
specification = importlib.util.spec_from_file_location("logging_summary_cli", SCRIPT)
summary_module = importlib.util.module_from_spec(specification)
specification.loader.exec_module(summary_module)


def write_records(path, records):
    path.write_text("\n".join(json.dumps(record, ensure_ascii=False) for record in records), encoding="utf-8")
    return path


def observation(event="ai.execution.summary", **overrides):
    record = {"event": event, "run_id": "run-1", "execution_id": "execution-1", "model_calls": 1, "total_tokens": None, "outcome": "returned"}
    record.update(overrides)
    return record


def test_summary_is_private_groups_real_executions_and_does_not_double_count(tmp_path):
    source = write_records(tmp_path / "snapshot.jsonl", [
        observation("http.request.finished", execution_id=None),
        observation(model_calls=1), observation(model_calls=2, payload="synthetic-private-body"),
        observation("run.failed", error_code="SYNTHETIC_FAILURE"),
        observation(execution_id="execution-2", attempt=2, total_tokens=10),
    ])
    result = summary_module.summarize([source], None, 20)
    assert result["execution_count"] == 2
    assert result["executions"][0]["summary"]["model_calls"] == 2
    assert result["executions"][0]["summary"]["total_tokens"] is None
    assert result["executions"][0]["last_run_event"] == "run.failed"
    assert "synthetic-private" not in json.dumps(result)


def test_bad_lines_and_console_prefixes_do_not_break_summary(tmp_path):
    source = tmp_path / "snapshot.jsonl"
    source.write_text("\ufeffbroken line\nworker | " + json.dumps(observation()) + "\n" + json.dumps({"event": []}) + "\n", encoding="utf-8")
    result = summary_module.summarize([source], None, 20)
    assert result["matched_lines"] == 1 and result["invalid_or_unstructured_lines"] == 2


@pytest.mark.parametrize("outcome", [[], {}, None, "unexpected"])
def test_malformed_summary_outcome_is_ignored(tmp_path, outcome):
    source = write_records(tmp_path / "snapshot.jsonl", [observation(outcome=outcome)])
    result = summary_module.summarize([source], None, 20)
    assert "outcome" not in result["executions"][0]["summary"]


def test_nonfinite_numbers_and_booleans_do_not_become_token_metrics(tmp_path):
    source = write_records(tmp_path / "snapshot.jsonl", [observation(total_tokens=float("nan"), model_calls=True)])
    result = summary_module.summarize([source], None, 20)
    assert "total_tokens" not in result["executions"][0]["summary"]
    assert "model_calls" not in result["executions"][0]["summary"]
    json.dumps(result, allow_nan=False)


def test_filter_and_limit_preserve_requested_run(tmp_path):
    source = write_records(tmp_path / "snapshot.jsonl", [observation(), observation(run_id="run-2", execution_id="execution-2")])
    result = summary_module.summarize([source], "run-1", 1)
    assert result["matched_lines"] == 1 and result["execution_count"] == 1
    assert result["executions"][0]["run_id"] == "run-1"


def test_root_cause_location_omits_user_paths_and_exception_text(tmp_path):
    source = write_records(tmp_path / "snapshot.jsonl", [observation("run.execution_error", exception={
        "type": "PlatformError", "message": "synthetic-private-error", "causes": [{
            "type": "ValueError", "frames": [{"file": "G:/synthetic-private-user/backend/src/zhanggui/analytics/nodes.py", "line": 31, "function": "generate_sql"}],
        }],
    })])
    result = summary_module.summarize([source], None, 20)
    assert result["executions"][0]["last_exception"] == {"type": "ValueError", "locations": [{"file": "zhanggui/analytics/nodes.py", "line": 31, "function": "generate_sql"}]}
    assert "synthetic-private" not in json.dumps(result)


def test_worker_group_child_location_survives_summary(tmp_path):
    source = write_records(tmp_path / "snapshot.jsonl", [observation("worker.stopped_unexpectedly", exception={
        "type": "ExceptionGroup", "frames": [], "children": [{
            "type": "ValueError", "message": "synthetic-private-error", "frames": [
                {"file": "G:/synthetic-private-user/backend/src/zhanggui/workers/runner.py", "line": 51, "function": "_run_loop"},
            ],
        }],
    })])
    result = summary_module.summarize([source], None, 20)
    child = result["executions"][0]["last_exception"]["children"][0]
    assert child["type"] == "ValueError" and child["locations"][0]["function"] == "_run_loop"
    assert "synthetic-private" not in json.dumps(result)


@pytest.mark.parametrize("arguments,returncode", [([], 0), (["--limit", "0"], 2), (["--run-id", "invalid id"], 2)])
def test_cli_outputs_json_or_explicit_argument_failure(tmp_path, arguments, returncode):
    source = write_records(tmp_path / "snapshot.jsonl", [observation()])
    result = subprocess.run([sys.executable, str(SCRIPT), str(source), *arguments], capture_output=True, text=True, encoding="utf-8", timeout=15)
    assert result.returncode == returncode
    if returncode == 0:
        assert json.loads(result.stdout)["execution_count"] == 1
    else:
        assert "Traceback" not in result.stderr


def test_cli_missing_file_is_a_controlled_failure(tmp_path):
    result = subprocess.run([sys.executable, str(SCRIPT), str(tmp_path / "missing")], capture_output=True, text=True, encoding="utf-8", timeout=15)
    assert result.returncode == 1 and "Traceback" not in result.stderr
