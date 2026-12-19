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


def build_report(root: Path) -> dict[str, Any]:
    scope = read_json(root, "evaluation/analytics/approved-business-scope-v1.json") or {}
    scope_data = scope.get("scope", {})
    l2 = read_json(root, ".deploy/analytics-l2-20261220/l2-rounds-5.json") or {}
    n2 = read_json(root, ".deploy/thesis-evaluation/n2-cross-capability-phase2.json") or {}
    runtime = read_json(root, ".deploy/thesis-evaluation/runtime-context-v1.json") or {}
    n1_pointer = read_json(root, ".deploy/thesis-evaluation/n1-published-pointer-audit-phase3.json") or {}
    gold = read_json(root, "evaluation/thesis/knowledge-answer-gold-v1.json") or {}
    preflight = read_json(root, ".deploy/thesis-evaluation/l1-http-preflight-20261220.json") or {}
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
        {"path": "live: /api/v1/auth/status", "observed": auth_status.get("status_code", "unknown")},
        {"path": "live: anonymous business request", "observed": anonymous_status.get("status_code", "unknown")},
        {"path": "live: public entry", "observed": public_observed or "unknown"},
    ]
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
            False,
            real_identity_evidence,
            "网关身份已配置，但缺少可审计的真实应用会话，公网预检还受到 TLS 证书校验失败影响",
        ),
        check(
            "l1_fault_matrix",
            False,
            [evidence(root, "deploy/l1-real-http-acceptance-20261220.md"), evidence(root, ".deploy/thesis-evaluation/l4-fault-matrix-phase1.json")],
            "现有故障证据是隔离运行，缺少真实 HTTP/WAN/owner 矩阵",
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
            [evidence(root, ".deploy/thesis-evaluation/n1-published-pointer-audit-phase3.json"), evidence(root, "deploy/knowledge-recovery-n1.md")],
            "没有合格的单份恢复候选及审批、索引一致性、回滚证据",
        ),
        check(
            "n2_quality_gate",
            n2.get("quality_gate_passed") is True,
            [evidence(root, ".deploy/thesis-evaluation/n2-cross-capability-phase2.json"), evidence(root, "evaluation/thesis/knowledge-answer-gold-v1.json")],
            "跨能力运行只有有限样本，quality_gate_passed 仍为 false",
        ),
        check(
            "n3_data_confirmation",
            False,
            [evidence(root, ".deploy/thesis-evaluation/n1-current-data-phase1.json"), evidence(root, "deploy/selection-service-loop-n3.md")],
            "SKU 手工关联和默认图片仍存在未确认缺口，不能自动补填",
        ),
        check(
            "n4_real_browser_recovery",
            False,
            [evidence(root, ".deploy/readiness-browser/review.json"), evidence(root, "deploy/service-readiness-n4.md")],
            "现有浏览器报告是隔离合成页面，缺少真人登录、真实页面恢复和 WAN 验收",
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
                {"path": "git: HEAD", "observed": current_head},
                {"path": "git: worktree_dirty", "observed": worktree_dirty},
            ],
            "工作树或预检源码 SHA 未与目标构建绑定",
        ),
    ]
    return {
        "schema_version": "thesis-release-gate-audit.v1",
        "generated_at": datetime.now(timezone.utc).isoformat(),
        "scope": "read_only_current_worktree_evidence",
        "evaluation_engine_complete": release_checks[0]["achieved"],
        "production_enablement": False,
        "ready": all(item["achieved"] for item in release_checks),
        "checks": release_checks,
        "observed_context": {
            "runtime_config_keys_present": sorted(runtime.get("config", {}).keys()) if isinstance(runtime.get("config"), dict) else [],
            "n1_pointer_conclusion": n1_pointer.get("conclusion"),
            "knowledge_gold_status": gold.get("status"),
            "compact_latency_improvement_established": l2.get("latency_improvement_established"),
        },
        "limitations": [
            "本报告不调用模型、数据库、OCR、Embedding、Reranker 或 MCP。",
            "本报告不能替代真实身份 HTTP、浏览器、WAN、回滚或部署回读。",
            "工作树 dirty 时不把本机容器状态当作当前源码部署证明。",
        ],
    }


def render_markdown(report: dict[str, Any]) -> str:
    lines = [
        "# 毕设产品发布门禁审计",
        "",
        f"生成时间（UTC）：{report['generated_at']}",
        "",
        f"- 评测复现工程：`{str(report['evaluation_engine_complete']).lower()}`",
        f"- 产品发布就绪：`{str(report['ready']).lower()}`",
        f"- 生产启用：`{str(report['production_enablement']).lower()}`",
        "",
        "本报告只读取既有证据，不能把评测完成映射为产品放行。",
        "",
        "| 检查项 | 状态 | 阻塞原因 |",
        "| --- | --- | --- |",
    ]
    for item in report["checks"]:
        status = "通过" if item["achieved"] else "未通过"
        lines.append(f"| `{item['id']}` | {status} | {item['blocker'] or ''} |")
    lines.extend(["", "## 当前门禁", "", "```text", "production_enablement=false", "ready=false", "```", ""])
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
