"""Build a read-only release gate report from existing project evidence."""

from __future__ import annotations

import argparse
import json
import subprocess
from datetime import datetime, timezone
from pathlib import Path
from typing import Any


def read_json(root: Path, relative: str) -> Any:
    path = root / relative
    if not path.is_file():
        return None
    return json.loads(path.read_text(encoding="utf-8"))


def evidence(root: Path, relative: str) -> dict[str, Any]:
    path = root / relative
    return {"path": relative, "present": path.is_file()}


def git_head(root: Path) -> str | None:
    try:
        result = subprocess.run(
            ["git", "rev-parse", "HEAD"],
            cwd=root,
            check=True,
            capture_output=True,
            text=True,
        )
    except (OSError, subprocess.CalledProcessError):
        return None
    return result.stdout.strip() or None


def git_worktree_dirty(root: Path) -> bool | None:
    try:
        result = subprocess.run(
            ["git", "status", "--porcelain"],
            cwd=root,
            check=True,
            capture_output=True,
            text=True,
        )
    except (OSError, subprocess.CalledProcessError):
        return None
    return bool(result.stdout.strip())


def owner_isolation_passed(root: Path) -> bool:
    live_reread = read_json(root, ".deploy/thesis-evaluation/l1-owner-isolation-live-reread-20261220-v2.json") or {}
    live_required = {
        "schema_version": "l1-owner-isolation-live-reread.v2",
        "admin_username": "admin",
        "customer_username": "customer02",
        "admin_auth_me_status": 200,
        "admin_access_status": 200,
        "admin_can_access_admin": True,
        "customer_auth_me_status": 200,
        "customer_access_status": 200,
        "customer_can_access_admin": False,
        "customer_roles": ["customer_user"],
        "customer_permissions_count": 0,
        "customer_cross_owner_reads": {
            "run_status_code": 404,
            "events_status_code": 404,
            "session_status_code": 404,
            "admin_accounts_status_code": 403,
            "run_leaked": False,
            "session_leaked": False,
        },
        "side_effect_boundary": {
            "run_created": False,
            "model_calls": 0,
            "business_writes": 0,
            "cancel_requested": False,
            "owner_id_or_trusted_header_forged": False,
        },
    }
    if (all(live_reread.get(key) == value for key, value in live_required.items())
            and live_reread.get("interpretation", {}).get("owner_isolation") is True):
        return True
    report = read_json(root, ".deploy/thesis-evaluation/l1-owner-isolation-20261220.json") or {}
    required = {
        "schema_version": "l1-owner-isolation.v1",
        "customer_username": "customer02",
        "admin_username": "admin",
        "simultaneous_sessions": True,
        "customer_cannot_read_admin_run": True,
        "customer_admin_run_status": 404,
        "customer_admin_sse_status": 404,
        "customer_admin_run_leaked": False,
        "customer_admin_sse_leaked": False,
        "customer_forged_owner_query_count": 0,
        "customer_admin_accounts_status": 403,
        "customer_cancel_admin_run_status": 404,
        "admin_run_status_after_cross_cancel": "completed",
        "admin_cannot_read_customer_session": True,
        "admin_customer_session_status": 404,
        "admin_list_contains_customer_session": False,
        "customer_can_read_own_session": True,
        "model_calls": 0,
        "run_created": False,
    }
    return all(report.get(key) == value for key, value in required.items())


def check(
    check_id: str,
    achieved: bool,
    evidence_items: list[dict[str, Any]],
    blocker: str,
) -> dict[str, Any]:
    return {
        "id": check_id,
        "achieved": achieved,
        "evidence": evidence_items,
        "blocker": None if achieved else blocker,
    }


THESIS_EXCLUSIONS = {
    "l1_fault_matrix": "毕设不要求公网链路中断恢复，故障矩阵不作为 AI 服务通过条件。",
    "compact_stability": "Compact 的负结果保留，但不作为毕设通过条件。",
    "n1_restore_and_rollback": "单份恢复与回滚属于运维能力，不在本次 AI 处理评测范围。",
    "n2_quality_gate": "商业级全量跨能力质量门禁不作为毕设通过条件；原证据不改写。",
    "n3_data_confirmation": "目录手册和默认图片补齐不作为毕设通过条件。",
    "source_persistence": "当前不做商业部署绑定，工作树与生产镜像一致性不阻断毕设验收。",
}


def apply_thesis_scope(checks: list[dict[str, Any]]) -> list[dict[str, Any]]:
    for item in checks:
        reason = THESIS_EXCLUSIONS.get(item["id"])
        item["required_for_thesis"] = reason is None
        item["exclusion_reason"] = reason
    return checks


def build_report(root: Path) -> dict[str, Any]:
    scope = read_json(root, "evaluation/analytics/approved-business-scope-v1.json") or {}
    scope_data = scope.get("scope", {})
    l2 = read_json(root, ".deploy/analytics-l2-20261220/l2-rounds-5.json") or {}
    n2 = read_json(root, ".deploy/thesis-evaluation/n2-cross-capability-phase2.json") or {}
    runtime = read_json(root, ".deploy/thesis-evaluation/runtime-context-v1.json") or {}
    n1_pointer = read_json(root, ".deploy/thesis-evaluation/n1-published-pointer-audit-phase3.json") or {}
    gold = read_json(root, "evaluation/thesis/knowledge-answer-gold-v1.json") or {}
    preflight = read_json(root, ".deploy/thesis-evaluation/l1-http-preflight-20261220.json") or {}
    browser_readback = read_json(root, ".deploy/thesis-evaluation/browser-readback-20261220.json") or {}
    browser_http = read_json(root, ".deploy/thesis-evaluation/l1-real-browser-http-20261220.json") or {}
    cancellation = read_json(root, ".deploy/thesis-evaluation/l1-cancellation-20261220.json") or {}
    origin_fault = read_json(root, ".deploy/thesis-evaluation/l1-origin-stop-20261220.json") or {}
    api_restart = read_json(root, ".deploy/thesis-evaluation/l1-api-restart-20261220.json") or {}
    worker_restart = read_json(root, ".deploy/thesis-evaluation/l1-worker-restart-20261220.json") or {}
    lease_takeover = read_json(root, ".deploy/thesis-evaluation/l1-lease-takeover-20261220.json") or {}
    browser_api = browser_readback.get("api_readback", {}) if isinstance(browser_readback, dict) else {}
    preflight_local = {
        item.get("url_path"): item
        for item in preflight.get("local_results", [])
        if isinstance(item, dict) and isinstance(item.get("url_path"), str)
    }
    auth_status = preflight_local.get("/api/v1/auth/status", {})
    anonymous_status = preflight_local.get("/api/v1/auth/me", {})
    public_result = preflight.get("public_result", {})
    current_head = git_head(root)
    worktree_dirty = git_worktree_dirty(root)
    public_observed = public_result.get("status_code")
    if public_observed is None and public_result.get("error_type"):
        public_observed = public_result["error_type"]
    real_identity_evidence = [
        evidence(root, "deploy/l1-real-http-acceptance-20261220.md"),
        evidence(root, ".deploy/thesis-evaluation/l1-http-preflight-20261220.json"),
        evidence(root, ".deploy/thesis-evaluation/browser-readback-20261220.json"),
        evidence(root, ".deploy/thesis-evaluation/l1-real-browser-http-20261220.json"),
        {"path": "live: /api/v1/auth/status", "observed": auth_status.get("status_code", "unknown")},
        {"path": "live: anonymous business request", "observed": anonymous_status.get("status_code", "unknown")},
        {"path": "live: public entry", "observed": public_observed or "unknown"},
        {"path": "browser: /api/v1/auth/me", "observed": browser_api.get("auth_me", "unknown")},
        {"path": "browser: /api/v1/catalog/access", "observed": browser_api.get("catalog_access", "unknown")},
        {"path": "browser: /api/v1/knowledge/access", "observed": browser_api.get("knowledge_access", "unknown")},
    ]
    browser_api_status = browser_http.get("browser_readback", {}).get("api_status", {})
    browser_identity_http = bool(
        (
            isinstance(browser_readback.get("authenticated_user_label"), str)
            and browser_readback.get("authenticated_user_label")
            and browser_readback.get("entry_url") == "https://ask.takagihub.online/#/catalog"
            and browser_api.get("auth_me") == 200
            and browser_api.get("catalog_access") == 200
            and browser_api.get("knowledge_access") == 200
        )
        or (
            browser_http.get("identity_mode") == "authenticated_application_session"
            and browser_http.get("entry_url") == "https://ask.takagihub.online/#/catalog"
            and browser_api_status.get("/auth/me") == 200
            and browser_api_status.get("/catalog/access") == 200
            and browser_api_status.get("/knowledge/access") == 200
        )
    )
    browser_routes = browser_http.get("browser_readback", {}).get("routes", [])
    browser_recovery = bool(
        set(browser_routes) >= {"/workspace", "/knowledge", "/analytics", "/service", "/tasks", "/mcp"}
        and browser_http.get("browser_readback", {}).get("restored_url") == "https://ask.takagihub.online/#/catalog"
        and browser_http.get("browser_readback", {}).get("current_error_text_on_routes") is False
        and all(value == 200 for value in browser_api_status.values())
    )
    normal_cancel = any(
        item.get("id") == "normal-cancel-protocol" and item.get("passed") is True
        for item in cancellation.get("attempts", [])
        if isinstance(item, dict)
    )
    lost_cancel_receipt = any(
        item.get("id") in {"client-response-abort", "client-response-abort-server-cancelled"}
        and item.get("final_status") == "cancelled" and item.get("passed") is True
        for item in cancellation.get("attempts", [])
        if isinstance(item, dict)
    )
    origin_authenticated = read_json(root, ".deploy/thesis-evaluation/l1-origin-authenticated-stop-20261220.json") or {}
    origin_during = origin_authenticated.get("during_fault", {})
    origin_recovery = origin_authenticated.get("recovery", {})
    l1_evidence_state = {
        "real_task": browser_http.get("task", {}).get("final_run", {}).get("run_status") == "completed",
        "sse_resume": browser_http.get("task", {}).get("last_event_id_resume", {}).get("no_duplicate_or_old_events") is True,
        "cancel_protocol": normal_cancel,
        "lost_cancel_receipt": lost_cancel_receipt,
        "origin_fault": origin_during.get("http_status") == 502 and origin_during.get("connector_remained_listening") is True and origin_during.get("reached_local_api") is False and origin_recovery.get("browser_auth_me") == 200 and origin_recovery.get("browser_catalog_access") == 200 and origin_recovery.get("local_api_logged_recovery_request") is True,
        "api_restart": api_restart.get("gate_interpretation", {}).get("api_restart_recovery") is True,
        "worker_restart": worker_restart.get("gate_interpretation", {}).get("worker_restart_recovery") is True,
        "lease_takeover": lease_takeover.get("takeover_observed") is True or lease_takeover.get("recovery_observation", {}).get("takeover_observed") is True,
        "owner_isolation": owner_isolation_passed(root),
        "wan_recovery": False,
    }
    l1_missing = [name for name, achieved in l1_evidence_state.items() if not achieved]
    release_checks = [
        check(
            "evaluation_engine_complete",
            bool(
                (root / ".deploy/thesis-evaluation/completion-audit-v1.json").is_file()
                and (root / ".deploy/thesis-evaluation/reproducibility-v1.json").is_file()
            ),
            [
                evidence(root, ".deploy/thesis-evaluation/completion-audit-v1.json"),
                evidence(root, ".deploy/thesis-evaluation/reproducibility-v1.json"),
            ],
            "论文评测复现报告不完整",
        ),
        check(
            "approved_scope_and_read_only",
            scope_data.get("read_only_only") is True and scope_data.get("production_enablement") is False,
            [evidence(root, "evaluation/analytics/approved-business-scope-v1.json")],
            "批准范围未保持只读或生产开关状态不明确",
        ),
        check(
            "real_identity_http",
            browser_identity_http,
            real_identity_evidence,
            "当前浏览器只读身份回读不完整，或尚未形成可审计的真实应用会话报告",
        ),
        check(
            "l1_fault_matrix",
            not l1_missing,
            [
                evidence(root, "deploy/l1-real-http-acceptance-20261220.md"),
                evidence(root, ".deploy/thesis-evaluation/l4-fault-matrix-phase1.json"),
                evidence(root, ".deploy/thesis-evaluation/l1-cloudflared-stop-20261220.json"),
                evidence(root, ".deploy/thesis-evaluation/l1-api-restart-20261220.json"),
                evidence(root, ".deploy/thesis-evaluation/l1-worker-restart-20261220.json"),
                evidence(root, ".deploy/thesis-evaluation/l1-real-browser-http-20261220.json"),
                evidence(root, ".deploy/thesis-evaluation/l1-sse-resume-after-refresh-20261220.json"),
                evidence(root, ".deploy/thesis-evaluation/l1-cancellation-20261220.json"),
                evidence(root, ".deploy/thesis-evaluation/l1-origin-stop-20261220.json"),
                evidence(root, ".deploy/thesis-evaluation/l1-origin-authenticated-stop-20261220.json"),
                evidence(root, ".deploy/thesis-evaluation/l1-lease-takeover-20261220.json"),
                evidence(root, ".deploy/thesis-evaluation/l1-owner-isolation-20261220.json"),
                evidence(root, ".deploy/thesis-evaluation/l1-owner-isolation-live-reread-20261220.json"),
                evidence(root, ".deploy/thesis-evaluation/l1-owner-isolation-live-reread-20261220-v2.json"),
                evidence(root, ".deploy/thesis-evaluation/l1-owner-wan-boundary-20261220.json"),
                evidence(root, ".deploy/thesis-evaluation/l1-owner-binding-boundary-20261220.json"),
                evidence(root, ".deploy/thesis-evaluation/l1-live-baseline-20261220.json"),
                evidence(root, ".deploy/thesis-evaluation/l1-owner-isolation-browser-reread-20261220.json"),
                evidence(root, ".deploy/thesis-evaluation/l1-wan-recovery-attempt-20261220-reread.json"),
                {"path": "derived: l1_evidence_state", "observed": l1_evidence_state},
            ],
            f"真实 L1/L4 矩阵仍缺少：{', '.join(l1_missing)}" if l1_missing else "",
        ),
        check(
            "compact_stability",
            bool(l2.get("latency_improvement_established") is True),
            [evidence(root, ".deploy/analytics-l2-20261220/l2-rounds-5.json"), evidence(root, ".deploy/analytics-l2-20261220/summary.md")],
            "Compact 未证明稳定提速且尾延迟未恶化",
        ),
        check(
            "n1_restore_and_rollback",
            False,
            [
                evidence(root, ".deploy/thesis-evaluation/n1-published-pointer-audit-phase3.json"),
                evidence(root, ".deploy/thesis-evaluation/n1-live-readonly-inventory-20261220.json"),
                evidence(root, "deploy/knowledge-recovery-n1.md"),
            ],
            "没有合格的单份恢复候选及审批、索引一致性、回滚证据",
        ),
        check(
            "n2_quality_gate",
            n2.get("quality_gate_passed") is True,
            [
                evidence(root, ".deploy/thesis-evaluation/n2-cross-capability-phase2.json"),
                evidence(root, ".deploy/thesis-evaluation/n2-quality-gap-20261220.json"),
                evidence(root, ".deploy/thesis-evaluation/n2-knowledge-real-browser-20261220.json"),
                evidence(root, ".deploy/thesis-evaluation/n2-analytics-readiness-phase3.json"),
                evidence(root, ".deploy/thesis-evaluation/n2-knowledge-real-browser-phase5-20261220.json"),
                evidence(root, ".deploy/thesis-evaluation/n2-catalog-safety-reject-reread-20261220.json"),
                evidence(root, ".deploy/thesis-evaluation/n2-cross-capability-real-browser-phase6-20261220.json"),
                evidence(root, "evaluation/thesis/knowledge-answer-gold-v1.json"),
            ],
            "跨能力运行只有有限样本，quality_gate_passed 仍为 false",
        ),
        check(
            "n3_data_confirmation",
            False,
            [
                evidence(root, ".deploy/thesis-evaluation/n1-current-data-phase1.json"),
                evidence(root, ".deploy/thesis-evaluation/n3-published-model-registration-20261220.json"),
                evidence(root, "backend/resources/catalog/kb-published-models-20261220.json"),
                evidence(root, "deploy/selection-service-loop-n3.md"),
            ],
            "SKU 手工关联和默认图片仍存在未确认缺口，不能自动补填",
        ),
        check(
            "n4_real_browser_recovery",
            browser_recovery,
            [
                evidence(root, ".deploy/readiness-browser/review.json"),
                evidence(root, "deploy/service-readiness-n4.md"),
                evidence(root, ".deploy/thesis-evaluation/l1-real-browser-http-20261220.json"),
        evidence(root, ".deploy/thesis-evaluation/browser-route-readback-20261220.json"),
        evidence(root, ".deploy/thesis-evaluation/browser-refresh-recovery-20261220.json"),
                {"path": "derived: browser_recovery", "observed": browser_recovery},
            ],
            "缺少真实登录页面回读、默认入口恢复或关键只读接口成功证据",
        ),
        check(
            "source_persistence",
            bool(
                preflight.get("source_sha") == current_head
                and preflight.get("worktree_dirty") is False
                and worktree_dirty is False
            ),
            [
                evidence(root, "deploy/thesis-worktree-inventory-20261220.md"),
                evidence(root, ".deploy/thesis-evaluation/l1-http-preflight-20261220.json"),
                evidence(root, ".deploy/thesis-evaluation/source-image-binding-20261220.json"),
                {"path": "git: HEAD", "observed": current_head},
                {"path": "git: worktree_dirty", "observed": worktree_dirty},
            ],
            "工作树或预检源码 SHA 未与目标构建绑定",
        ),
    ]
    apply_thesis_scope(release_checks)
    thesis_checks = [item for item in release_checks if item["required_for_thesis"]]
    return {
        "schema_version": "thesis-release-gate-audit.v2",
        "generated_at": datetime.now(timezone.utc).isoformat(),
        "scope": "thesis_ai_service_not_commercial_release",
        "acceptance_scope": "thesis_ai_service",
        "evaluation_engine_complete": release_checks[0]["achieved"],
        "production_enablement": False,
        "ready": all(item["achieved"] for item in thesis_checks),
        "checks": release_checks,
        "excluded_checks": [
            {"id": item["id"], "reason": item["exclusion_reason"]}
            for item in release_checks if not item["required_for_thesis"]
        ],
        "observed_context": {
            "runtime_config_keys_present": sorted(runtime.get("config", {}).keys()) if isinstance(runtime.get("config"), dict) else [],
            "n1_pointer_conclusion": n1_pointer.get("conclusion"),
            "knowledge_gold_status": gold.get("status"),
            "compact_latency_improvement_established": l2.get("latency_improvement_established"),
        },
        "limitations": [
            "本报告不调用模型、数据库、OCR、Embedding、Reranker 或 MCP。",
            "毕设通过只表示当前 AI 服务验收范围通过，不表示商业发布或生产启用。",
            "被排除的检查保留原证据和原结论，不改写为已实现。",
            "production_enablement 保持 false；它不是 AI 服务开关。",
        ],
    }


def render_markdown(report: dict[str, Any]) -> str:
    lines = [
        "# 毕设 AI 服务验收门禁",
        "",
        f"生成时间（UTC）：{report['generated_at']}",
        "",
        f"- 评测复现工程：`{str(report['evaluation_engine_complete']).lower()}`",
        f"- 毕设验收：`{str(report['ready']).lower()}`",
        f"- 生产启用：`{str(report['production_enablement']).lower()}`",
        f"- 验收范围：`{report['acceptance_scope']}`",
        "",
        "本报告只按毕设 AI 服务范围验收。排除项保留原证据，不代表商业发布通过。",
        "",
        "| 检查项 | 状态 | 说明 |",
        "| --- | --- | --- |",
    ]
    for item in report["checks"]:
        if item.get("required_for_thesis"):
            status = "通过" if item["achieved"] else "未通过"
            detail = item["blocker"] or ""
        else:
            status = "不纳入"
            detail = item.get("exclusion_reason") or ""
        lines.append(f"| `{item['id']}` | {status} | {detail} |")
    lines.extend([
        "",
        "## 当前门禁",
        "",
        "```text",
        f"acceptance_scope={report['acceptance_scope']}",
        f"production_enablement={str(report['production_enablement']).lower()}",
        f"ready={str(report['ready']).lower()}",
        "```",
        "",
    ])
    return "\n".join(lines)


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--json-out", type=Path, required=True)
    parser.add_argument("--markdown-out", type=Path, required=True)
    args = parser.parse_args()
    root = Path(__file__).resolve().parents[1]
    report = build_report(root)
    args.json_out.parent.mkdir(parents=True, exist_ok=True)
    args.markdown_out.parent.mkdir(parents=True, exist_ok=True)
    args.json_out.write_text(json.dumps(report, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    args.markdown_out.write_text(render_markdown(report), encoding="utf-8")
    print(json.dumps({"json": str(args.json_out), "markdown": str(args.markdown_out), "ready": report["ready"], "production_enablement": False}, ensure_ascii=False))


if __name__ == "__main__":
    main()
