import importlib.util
import json
import copy
from pathlib import Path

import pytest


def summary_module():
    source = Path(__file__).resolve().parents[2] / "scripts/backend-acceptance-summary.py"
    specification = importlib.util.spec_from_file_location("backend_acceptance_summary", source)
    module = importlib.util.module_from_spec(specification)
    specification.loader.exec_module(module)
    return module


def test_protocol_pass_does_not_promote_business_modules_or_reuse_human_scores():
    inventory = {"http_operation_count": 1, "modules": [{"id": "M9", "name": "MCP", "http_operations": 1}],
                 "ai_cases": [{"id": "rag.linked-answer", "status": "passed", "human_review": {"factual_correctness": "pass"}}]}
    runtime = {"source_commit": "commit", "source_sha256": "digest", "check_counts": {"passed": 1},
               "runtime": {"real_identity_verified": False}}
    ai = {"passed": True, "model_review_candidates": [{"model_review_required": True, "review": {"factual_correctness": "pass"}}]}
    surface = {"status": "passed", "checks": [{"status": "passed"}], "temporary_credentials": []}
    summary, review = summary_module().build_summary(inventory, runtime, surface, ai)
    assert summary["status"] == "blocked"
    assert summary["modules"][0]["status"] == "blocked"
    assert summary["ai_cases"][0]["status"] == "pending"
    assert summary["ai_cases"][0]["human_review"]["factual_correctness"] is None
    assert review["answers"][0]["review"]["factual_correctness"] is None
    assert not summary["full_business_acceptance_completed"]


def test_junit_summary_preserves_failures_errors_and_skips(tmp_path):
    report = tmp_path / "results.xml"
    report.write_text("<testsuite><testcase/><testcase><failure/></testcase><testcase><error/></testcase>"
                      "<testcase><skipped/></testcase></testsuite>", encoding="utf-8")
    assert summary_module().junit_summary(report) == {"total": 4, "passed": 1, "failed": 1, "errors": 1, "skipped": 1}


def test_explicit_review_only_applies_to_identical_answer_and_run():
    inventory = {"http_operation_count": 0, "modules": [], "ai_cases": []}
    runtime = {"source_commit": "commit", "source_sha256": "digest", "check_counts": {"passed": 1}}
    candidate = {"case_id": "case", "run_id": "run", "question": "question", "sku_ids": ["sku"],
                 "blocks": [{"text": "answer"}], "answer_kind": "model", "model_review_required": True,
                 "review": {"factual_correctness": None}}
    ai = {"passed": True, "model_review_candidates": [candidate]}
    answer = {**copy.deepcopy(candidate), "review": {"factual_correctness": "pass"}}
    approval = {"schema_version": "backend-human-review.v1", "status": "human_review_completed", "answers": [answer]}
    summary, review = summary_module().build_summary(inventory, runtime, ai=ai, approved_review=approval)
    assert summary["human_review_pending_answers"] == 0
    assert review["status"] == "human_review_completed"
    assert candidate["review"]["factual_correctness"] is None
    assert not summary["full_business_acceptance_completed"]
    for field, value in [("run_id", "other"), ("blocks", [{"text": "changed"}]), ("sku_ids", ["other"])]:
        changed = copy.deepcopy(approval)
        changed["answers"][0][field] = value
        with pytest.raises(ValueError):
            summary_module().build_summary(inventory, runtime, ai=ai, approved_review=changed)


@pytest.mark.parametrize("clean", [True, False])
def test_m1_pass_requires_explicit_lifecycle_and_cleanup_evidence(clean):
    inventory = {"http_operation_count": 0, "modules": [{"id": "M1", "name": "账号", "http_operations": 12}], "ai_cases": []}
    runtime = {"source_commit": "commit", "source_sha256": "digest", "check_counts": {"passed": 1},
               "runtime": {"real_identity_verified": True}}
    summary, review = summary_module().build_summary(inventory, runtime)
    assert summary["modules"][0]["status"] == "pending"
    runtime["runtime"]["account_lifecycle"] = {
        "status": "passed", "checks": [{"id": "M1.lifecycle", "status": "passed"}],
        "mutations": [{"active_after_cleanup": not clean, "avatar_cleanup_required": False}]}
    summary, review = summary_module().build_summary(inventory, runtime)
    assert summary["modules"][0]["status"] == ("passed" if clean else "failed")
    assert not summary["full_business_acceptance_completed"]
    if not clean:
        assert summary["status"] == "failed"


def test_usage_excludes_other_tasks_deduplicates_events_and_never_keeps_payloads():
    source = Path(__file__).resolve().parents[2] / "scripts/backend-acceptance-usage.py"
    specification = importlib.util.spec_from_file_location("backend_acceptance_usage", source)
    module = importlib.util.module_from_spec(specification)
    specification.loader.exec_module(module)
    event = {"run_id": "owned", "span_id": "span", "event": "ai.embedding.completed", "timestamp": "time", "payload": "private"}
    usage = module.collect_usage([json.dumps(event), json.dumps(event), json.dumps({**event, "run_id": "other"}), "not-json"], {"owned"})
    assert usage["counts"]["embedding"] == {"completed": 1}
    assert len(usage["events"]) == 1
    assert "private" not in json.dumps(usage)
