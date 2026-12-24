import asyncio
from datetime import datetime, timezone
import json
from pathlib import Path

import httpx


def acceptance_sse_packets(body):
    packets = []
    for chunk in body.replace("\r\n", "\n").split("\n\n"):
        data = [line[5:].lstrip() for line in chunk.splitlines() if line.startswith("data:")]
        identifiers = [line[3:].strip() for line in chunk.splitlines() if line.startswith("id:")]
        if data:
            packet = json.loads("\n".join(data))
            if len(identifiers) != 1 or int(identifiers[0]) != packet["sequence"]:
                raise ValueError("event_id_sequence_mismatch")
            packets.append(packet)
    return packets


def evaluate_structured_multi_goal(result_payload, expected_goals=("order", "logistics", "eligibility"), expected_order_id=None):
    result = result_payload if isinstance(result_payload, dict) else {}
    outcomes = result.get("outcomes") if isinstance(result.get("outcomes"), list) else []
    cap_results = result.get("capability_results") if isinstance(result.get("capability_results"), list) else []
    outcomes_by_goal = {item.get("goal"): item for item in outcomes if isinstance(item, dict) and item.get("goal")}
    caps_by_step = {item.get("step_id"): item for item in cap_results if isinstance(item, dict) and item.get("step_id")}
    expected_caps = {
        "order": "business.order.get",
        "logistics": "business.logistics.get",
        "eligibility": "business.postsale.evaluate",
        "troubleshooting": "knowledge.retrieve",
    }
    goal_details = {}
    all_structured_present = True
    all_goals_valid = True
    observed_order_id = None
    for goal in expected_goals:
        outcome = outcomes_by_goal.get(goal)
        cap = caps_by_step.get(goal)
        present = outcome is not None and cap is not None
        if not present:
            all_structured_present = False
            all_goals_valid = False
            goal_details[goal] = {"present": False, "valid": False}
            continue
        cap_id_ok = cap.get("capability_id") == expected_caps.get(goal)
        status = outcome.get("status")
        cap_status = cap.get("status")
        data = cap.get("data") if isinstance(cap.get("data"), dict) else {}
        data_ok = False
        if goal == "order":
            observed_order_id = data.get("order_id")
            data_ok = bool(observed_order_id) and isinstance(data.get("items"), list) and status == "succeeded"
        elif goal == "logistics":
            data_ok = isinstance(data.get("records"), list) and status in {"succeeded", "insufficient_evidence"}
        elif goal == "eligibility":
            data_ok = (
                data.get("eligibility") in {"eligible", "ineligible", "undetermined"}
                and data.get("submitted") is False
                and status in {"succeeded", "insufficient_evidence"}
            )
        else:
            data_ok = status in {"succeeded", "insufficient_evidence"}
        valid = bool(cap_id_ok and status == cap_status and data_ok)
        if not valid:
            all_goals_valid = False
        goal_details[goal] = {
            "present": True,
            "capability_id": cap.get("capability_id"),
            "status": status,
            "data_ok": data_ok,
            "valid": valid,
        }
    order_match = True if not expected_order_id else (observed_order_id == expected_order_id)
    return {
        "structured_present": all_structured_present,
        "all_goals_valid": all_goals_valid,
        "observed_order_id": observed_order_id,
        "order_match": order_match,
        "goals": goal_details,
    }


async def read_service_evidence():
    from zhanggui.auth.middleware import COOKIE
    from zhanggui.core.config import load_settings

    settings = load_settings()
    report = {
        "schema_version": "backend-service-readback.v1",
        "created_at": datetime.now(timezone.utc).isoformat(),
        "scope": "existing_demo_service_runs_readonly",
        "checks": [], "samples": [], "business_writes_executed": False,
        "model_calls_executed": False,
        "historical_actions_reexecuted": False,
    }
    headers = {"origin": settings.app_auth_origins.split(",")[0].strip()}
    if settings.app_auth_require_gateway and settings.trusted_gateway_secret:
        headers.update({
            "x-zhanggui-gateway-key": settings.trusted_gateway_secret.get_secret_value(),
            "x-zhanggui-subject": "backend-acceptance-local",
        })

    def check(identifier, condition, **details):
        report["checks"].append({"id": identifier, "status": "passed" if condition else "failed", **details})

    async with httpx.AsyncClient(base_url="http://127.0.0.1:8000", headers=headers,
                                 timeout=30, trust_env=False) as admin, httpx.AsyncClient(
            base_url="http://127.0.0.1:8000", headers=headers, timeout=30, trust_env=False) as demo:
        for label, client, directory in (
            ("admin", admin, ACCEPTANCE_SESSION_DIRECTORY),
            ("demo", demo, Path("/tmp/zg-backend-acceptance-demo-1002")),
        ):
            identity = await establish_acceptance_session(client, {}, directory)
            check(label + ".identity", identity.get("authenticated") is True,
                  source=identity.get("source"), reason=identity.get("reason"))
            if not identity.get("authenticated"):
                report["status"] = "blocked"
                return report
        for label, case_id, run_id, case_status in (
            ("multi_goal", "53160fd0-23cf-460e-8a43-9f24209a8ae8", "d20c18fd-b053-4c5d-a002-78ff0847164e", "closed"),
            ("input_resume", "21e4a1d7-38ec-4841-bee7-37c52c1561f3", "13050d94-fa9e-4a3d-b43d-24050690881e", "answered"),
        ):
            run = await demo.get("/api/v1/runs/" + run_id)
            case = await demo.get("/api/v1/service-cases/" + case_id)
            check(label + ".run_read", run.status_code == 200, http_status=run.status_code)
            check(label + ".case_read", case.status_code == 200, http_status=case.status_code)
            if run.status_code != 200 or case.status_code != 200:
                continue
            value, case_value = run.json(), case.json()
            sample = {"id": label, "run_id": run_id, "case_id": case_id,
                      "run_status": value.get("status"), "case_status": case_value.get("status"),
                      "case_version": case_value.get("version"), "demo_record": case_value.get("demo") is True}
            report["samples"].append(sample)
            check(label + ".completed", value.get("status") == "completed")
            check(label + ".case_status", case_value.get("status") == case_status,
                  actual=case_value.get("status"), expected=case_status)
            denied = await admin.get("/api/v1/runs/" + run_id)
            check(label + ".owner_isolation", denied.status_code == 404, http_status=denied.status_code)
            response = await demo.get("/api/v1/runs/" + run_id + "/events")
            check(label + ".events_http", response.status_code == 200)
            if response.status_code == 200:
                packets = acceptance_sse_packets(response.text)
                sequences = [packet["sequence"] for packet in packets]
                check(label + ".event_order", bool(sequences) and sequences == sorted(set(sequences)))
                sample["event_sequences"] = sequences
                if sequences:
                    cursor = sequences[len(sequences) // 2]
                    resumed = await demo.get("/api/v1/runs/" + run_id + "/events",
                                             headers={"Last-Event-ID": str(cursor)})
                    remainder = acceptance_sse_packets(resumed.text) if resumed.status_code == 200 else []
                    check(label + ".sse_resume", resumed.status_code == 200 and
                          [packet["sequence"] for packet in remainder] == [sequence for sequence in sequences if sequence > cursor])
            if label == "multi_goal":
                case_order_id = (case_value.get("order_ref") or {}).get("source_id") if isinstance(case_value.get("order_ref"), dict) else None
                structured = evaluate_structured_multi_goal(
                    value.get("result"),
                    expected_goals=("order", "logistics", "eligibility"),
                    expected_order_id=case_order_id,
                )
                check(label + ".structured_outcomes", structured["structured_present"] and structured["all_goals_valid"],
                      goals=structured["goals"])
                check(label + ".order_ref_consistent", structured["order_match"],
                      case_order_id=case_order_id, observed_order_id=structured["observed_order_id"])
                sample["structured_goals"] = structured
    report["status"] = "failed" if any(item["status"] == "failed" for item in report["checks"]) else "passed"
    report["limitations"] = [
        "回读证明现存终态和事件续读，不替代历史确认、关闭、幂等及版本冲突请求的原始响应证据。",
        "本批不生成新模型回答，不将模块整体标记通过。",
    ]
    return report
