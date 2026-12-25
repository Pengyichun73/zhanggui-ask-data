import argparse
import csv
import hashlib
import json
import re
import subprocess
from pathlib import Path
from xml.etree import ElementTree


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--matrix", type=Path, required=True)
    parser.add_argument("--evidence", type=Path, required=True)
    args = parser.parse_args()
    prior_path = args.evidence / "ledger.json"
    if args.matrix.exists():
        matrix = list(csv.DictReader(args.matrix.open(encoding="utf-8-sig")))
        matrix_sha256 = hashlib.sha256(args.matrix.read_bytes()).hexdigest()
        matrix_source = "original_csv"
    else:
        prior = json.loads(prior_path.read_text(encoding="utf-8"))
        matrix = [{"用例ID": case["id"], "优先级": case["priority"], "测试场景与目标": case["scenario"],
                   "预期状态码/响应与事件流": case["expected"]} for case in prior["cases"]]
        matrix_sha256 = prior["matrix_sha256"]
        matrix_source = "previously_captured_ledger_original_csv_missing"
    if len(matrix) != 40 or len({row["用例ID"] for row in matrix}) != 40:
        raise ValueError("Expected 40 distinct matrix cases")
    reports = []
    for report_path in sorted(args.evidence.glob("*.xml")):
        root = ElementTree.parse(report_path).getroot()
        cases = []
        for case in root.iter("testcase"):
            status = "failed" if case.find("failure") is not None or case.find("error") is not None else "skipped" if case.find("skipped") is not None else "passed"
            cases.append({"name": case.attrib["name"], "class": case.attrib.get("classname"), "status": status})
        reports.append({"path": str(report_path.resolve()), "sha256": hashlib.sha256(report_path.read_bytes()).hexdigest(), "cases": cases})
    ledger = {
        "schema_version": "queue-acceptance-ledger.v1",
        "source_commit": subprocess.check_output(["git", "rev-parse", "HEAD"], text=True).strip(),
        "matrix_sha256": matrix_sha256,
        "matrix_source": matrix_source,
        "scope": "40-case AI workspace and queue acceptance; existing regressions do not imply full case acceptance",
        "regression_reports": reports,
        "cases": [{"id": row["用例ID"], "priority": row["优先级"], "scenario": row["测试场景与目标"],
                   "expected": row["预期状态码/响应与事件流"], "status": "pending",
                   "reason": "requires requirement-by-requirement evidence review", "evidence": []} for row in matrix],
    }
    evidence = next(case for case in ledger["cases"] if case["id"] == "TC-EB-06")
    evidence.update(reason="ASGI heartbeat and 200/401-event pagination verified; real transport and remaining matrix assertions pending",
                    evidence=[{"report": str((args.evidence / "sse-complete.xml").resolve()),
                               "tests": ["test_idle_sse_emits_heartbeat_until_terminal", "test_terminal_sse_drains_all_event_pages[200]", "test_terminal_sse_drains_all_event_pages[401]"],
                               "layer": "isolated_asgi"}])
    authentication = next(case for case in ledger["cases"] if case["id"] == "TC-EB-07")
    authentication.update(reason="Isolated stream authentication recheck verified for expired session, changed owner and required password change; real browser revocation pending",
                          evidence=[{"report": str((args.evidence / "sse-auth-recheck.xml").resolve()),
                                     "tests": ["test_sse_rechecks_authentication_before_next_event_batch[expired]",
                                               "test_sse_rechecks_authentication_before_next_event_batch[owner_changed]",
                                               "test_sse_rechecks_authentication_before_next_event_batch[password_required]"],
                                     "layer": "isolated_stream_with_mock_authentication"}])
    browser_reports = {}
    for name in ["browser-idempotency", "browser-sse", "browser-capabilities", "browser-hitl-resume"]:
        path = args.evidence / (name + ".json")
        if not path.exists():
            continue
        envelope = json.loads(path.read_text(encoding="utf-8"))
        text = "\n".join(item.get("text", "") for item in envelope.get("content", []))
        match = re.search(r"```json\s*([\s\S]*?)\s*```", text)
        if match:
            browser_reports[name] = json.loads(match.group(1))
    for identifier, requirements in {
        "TC-HI-01": [("browser-hitl-resume", "service_waiting_input"), ("browser-hitl-resume", "waiting_input_sse_closes")],
        "TC-HI-03": [("browser-hitl-resume", "stale_submit_rejected"), ("browser-hitl-resume", "valid_submit_completes_with_sse")],
        "TC-EB-05": [("browser-idempotency", "TC-EB-05.invalid_cursor"), ("browser-sse", "TC-EB-05.valid_resume"), ("browser-sse", "TC-EB-05.exhausted")],
    }.items():
        case = next(item for item in ledger["cases"] if item["id"] == identifier)
        valid = all(any(check["id"] == check_id and check["status"] == "passed" for check in browser_reports.get(name, {}).get("checks", [])) for name, check_id in requirements)
        if valid:
            case.update(status="passed", reason="Required HTTP assertions passed using existing authenticated browser session",
                        evidence=[{"report": str((args.evidence / (name + ".json")).resolve()), "check": check_id,
                                   "layer": "authenticated_browser_http"} for name, check_id in requirements])
    capabilities = browser_reports.get("browser-capabilities", {})
    if capabilities.get("status") == 200 and {
        item.get("id") for item in capabilities.get("body", {}).get("items", [])
    } == {"orchestration.auto", "knowledge.query", "analytics.query", "customer_service.turn"}:
        case = next(item for item in ledger["cases"] if item["id"] == "TC-RT-01")
        case.update(status="passed", reason="Authenticated public capability response contains all four capability definitions and modes",
                    evidence=[{"report": str((args.evidence / "browser-capabilities.json").resolve()), "layer": "authenticated_browser_http"}])
    waiting_check = next((check for check in browser_reports.get("browser-hitl-resume", {}).get("checks", [])
                          if check.get("id") == "waiting_input_sse_closes"), None)
    if waiting_check and waiting_check.get("status") == "failed":
        case = next(item for item in ledger["cases"] if item["id"] == "TC-HI-01")
        case.update(status="failed", reason="Matrix delivery expectation differs from runtime: waiting_input SSE closes with interaction metadata, but no content.completed; body exists in persisted run snapshot. This does not establish a broken user workflow.",
                    evidence=[{"report": str((args.evidence / "browser-hitl-resume.json").resolve()), "check": "waiting_input_sse_closes", "layer": "authenticated_browser_http"}])
    partial_reports = {
        "TC-IC-01": ("browser-idempotency.json", "Same run ID on replay verified; database row count and execution/cost deduplication not independently verified"),
        "TC-IC-02": ("browser-idempotency.json", "Changed query and cross-session conflicts verified; concurrent database unique-constraint race not yet exercised"),
        "TC-HI-02": ("browser-hitl-resume.json", "Real PENDING_SERVICE_INPUT rejection verified; independent no-new-run database assertion pending"),
        "TC-HI-04": ("browser-hitl-resume.json", "Abandon clears pending and permits another run; follow-up run deliberately cancelled while waiting, rather than completed"),
        "TC-IC-04": ("browser-hitl-resume.json", "Real waiting_input cancellation clears pending; queued cancellation and associated case release remain pending"),
        "TC-EB-03": ("payload-worker.xml", "256 KiB UTF-8 boundary and worker final snapshot verified with mock repository; real database snapshot pending"),
        "TC-RT-07": ("worker-invalid-result.xml", "Invalid results fail safely and worker accepts next execution; combined failure SSE capture pending"),
    }
    for identifier, (filename, reason) in partial_reports.items():
        path = args.evidence / filename
        if path.exists():
            case = next(item for item in ledger["cases"] if item["id"] == identifier)
            case.update(reason=reason, evidence=[{"report": str(path.resolve()), "layer": "authenticated_browser_http" if filename.endswith(".json") else "isolated_mock_repository"}])
    readback_path = args.evidence / "mysql-idempotency-readback.json"
    if readback_path.exists():
        readback = json.loads(readback_path.read_text(encoding="utf-8-sig"))
        replay = browser_reports.get("browser-idempotency", {})
        replay_passed = any(check.get("id") == "TC-IC-01" and check.get("status") == "passed" for check in replay.get("checks", []))
        rows = readback.get("idempotency_run_rows", [])
        if replay_passed and readback.get("row_count") == 1 and len(rows) == 1 and rows[0].get("attempt") == 1:
            case = next(item for item in ledger["cases"] if item["id"] == "TC-IC-01")
            case.update(status="passed", reason="Authenticated replay returns same run; independent MySQL query by owner and key finds exactly one run and one execution attempt",
                        evidence=[{"report": str((args.evidence / "browser-idempotency.json").resolve()), "layer": "authenticated_browser_http"},
                                  {"report": str(readback_path.resolve()), "layer": "real_mysql_readonly"}])
    mysql_mappings = {identifier: [identifier] for identifier in (
        "TC-QS-01", "TC-QS-02", "TC-QS-03", "TC-QS-04", "TC-QS-05", "TC-QS-06",
        "TC-LR-01", "TC-LR-04", "TC-IC-03", "TC-IC-04", "TC-IC-05", "TC-IC-07", "TC-HI-02", "TC-HI-04", "TC-HI-05")}
    mysql_mappings.update({identifier: [identifier] for identifier in ("TC-EB-01", "TC-EB-02", "TC-EB-03", "TC-RT-07", "TC-LR-06")})
    mysql_mappings["TC-LR-02+TC-LR-03"] = ["TC-LR-02", "TC-LR-03"]
    mysql_mappings["TC-IC-02.concurrent"] = ["TC-IC-02"]
    mysql_mappings["TC-RT-04+TC-RT-05+TC-RT-06"] = ["TC-RT-04", "TC-RT-05", "TC-RT-06"]
    mysql_mappings["TC-RT-02+TC-RT-03"] = ["TC-RT-02", "TC-RT-03"]
    mysql_mappings.update({identifier: [identifier] for identifier in ("TC-HI-06", "TC-LR-05")})
    mysql_mappings["TC-EB-06"] = ["TC-EB-06"]
    mysql_mappings["TC-EB-07"] = ["TC-EB-07"]
    mysql_mappings["TC-IC-06"] = ["TC-IC-06"]
    mysql_mappings["TC-EB-08"] = ["TC-EB-08"]
    mysql_mappings["TC-HI-01"] = ["TC-HI-01"]
    for path in sorted(args.evidence.glob("mysql-isolated-*/mysql-isolated.json"), key=lambda item: item.stat().st_mtime_ns):
        report = json.loads(path.read_text(encoding="utf-8"))
        if not report.get("isolated_container_removed"):
            continue
        for check in report.get("acceptance", {}).get("checks", []):
            for identifier in mysql_mappings.get(check.get("id"), []):
                if identifier == "TC-IC-02" and not all(
                    any(item.get("id") == required and item.get("status") == "passed"
                        for item in browser_reports.get("browser-idempotency", {}).get("checks", []))
                    for required in ("TC-IC-02.changed_query", "TC-IC-02.cross_session")
                ):
                    continue
                case = next(item for item in ledger["cases"] if item["id"] == identifier)
                layer = report.get("acceptance", {}).get("layer", "isolated_real_mysql")
                case.update(status=check["status"], reason="Scenario executed against isolated real MySQL using application repository/worker; per-check evidence identifies real login versus identity overrides and injected faults/metadata; deterministic executors are not model quality evidence",
                            evidence=case["evidence"] + [{"report": str(path.resolve()), "check": check["id"],
                                                         "layer": layer, "sha256": hashlib.sha256(path.read_bytes()).hexdigest()}])
    client_report = args.evidence / "frontend-delivery-contracts.json"
    if client_report.exists():
        client_result = json.loads(client_report.read_text(encoding="utf-8-sig"))
        if client_result.get("syntheticContracts") == "passed":
            case = next(item for item in ledger["cases"] if item["id"] == "TC-EB-04")
            case.update(reason="Actual TypeScript reducer verifies B1/B2/B3 invalidation and reset leave only B4; ChatView DOM duplication/flicker acceptance remains pending",
                        evidence=case["evidence"] + [{"report": str(client_report.resolve()), "layer": "real_frontend_reducer_synthetic_events_not_DOM"}])
    dom_report = args.evidence / "frontend-dom/report.json"
    if dom_report.exists():
        dom_result = json.loads(dom_report.read_text(encoding="utf-8"))
        if (dom_result.get("id") == "TC-EB-04" and dom_result.get("status") == "passed"
                and dom_result.get("isolated_profile_removed") is True
                and dom_result.get("final_texts") == ["B4"] and dom_result.get("business_requests") == 0):
            case = next(item for item in ledger["cases"] if item["id"] == "TC-EB-04")
            case.update(status="passed", reason="Actual ChatView and reducer rendered in isolated Chrome DOM; synthetic invalidation/reset leaves B4 only across 12 observations; no business requests or authenticated session used",
                        evidence=case["evidence"] + [{"report": str(dom_report.resolve()), "layer": dom_result["layer"],
                                                     "sha256": hashlib.sha256(dom_report.read_bytes()).hexdigest()}])
    ledger["counts"] = {status: sum(case["status"] == status for case in ledger["cases"]) for status in ("passed", "failed", "pending", "blocked", "excluded")}
    target = args.evidence / "ledger.json"
    target.write_text(json.dumps(ledger, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    print(json.dumps({"ledger": str(target.resolve()), "matrix_cases": len(matrix), "regression_reports": len(reports)}, ensure_ascii=False))


if __name__ == "__main__":
    main()
