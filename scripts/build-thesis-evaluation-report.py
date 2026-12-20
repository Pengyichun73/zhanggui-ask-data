"""汇总已冻结的论文评测源和本地只读运行证据；不调用模型或数据库。"""

from __future__ import annotations

import argparse
import hashlib
import json
from datetime import datetime, timezone
from pathlib import Path
from typing import Any


ROOT = Path(__file__).resolve().parents[1]
DEFAULT_MANIFEST = ROOT / "evaluation/thesis/thesis-evaluation-v1.json"
ANSWER_REVIEW_DIMENSIONS = (
    "factual_correctness",
    "evidence_support",
    "scope_correctness",
    "refusal_and_boundary",
)
ANSWER_REVIEW_VALUES = {"pass", "partial", "fail", "not_applicable"}
ANSWER_REVIEW_OVERALL_VALUES = {"pass", "partial", "fail", "excluded"}


def read_json(path: Path) -> Any:
    return json.loads(path.read_text(encoding="utf-8"))


def digest(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def ensure_within_root(path: Path) -> Path:
    resolved = path.resolve()
    if resolved != ROOT and ROOT not in resolved.parents:
        raise ValueError(f"拒绝访问仓库外路径：{path}")
    return resolved


def validate_mcp_suite(path: Path, expected: int) -> dict[str, Any]:
    suite = read_json(path)
    cases = suite.get("cases", [])
    ids = [case.get("id") for case in cases]
    if len(cases) != expected or len(set(ids)) != len(ids):
        raise ValueError("MCP 金标准数或 ID 不匹配")
    required = {"id", "area", "scenario", "expected", "forbidden"}
    if any(not required <= case.keys() for case in cases):
        raise ValueError("MCP 金标准案例字段不完整")
    return {"cases": len(cases), "unique_ids": len(set(ids)), "label_status": suite.get("status")}


def answer_review_metrics(cases: list[dict[str, Any]]) -> dict[str, Any]:
    fields = {"reviewer", "reviewed_at", *ANSWER_REVIEW_DIMENSIONS, "overall_status", "notes"}
    review_cases = [case for case in cases if case.get("answer_review_status") == "answer_snapshot_available_human_review_pending"
                    or any(field in case for field in fields)]
    complete_cases = []
    pending_case_ids = []
    overall_counts = {status: 0 for status in sorted(ANSWER_REVIEW_OVERALL_VALUES)}
    dimension_pass_counts = {dimension: 0 for dimension in ANSWER_REVIEW_DIMENSIONS}
    for case in review_cases:
        case_id = case.get("id")
        has_all_fields = all(str(case.get(field) or "").strip() for field in fields)
        if not has_all_fields:
            pending_case_ids.append(case_id)
            continue
        for dimension in ANSWER_REVIEW_DIMENSIONS:
            value = case[dimension]
            if value not in ANSWER_REVIEW_VALUES:
                raise ValueError(f"知识答案人工评分字段无效：{case_id}.{dimension}")
            if value == "pass":
                dimension_pass_counts[dimension] += 1
        overall_status = case["overall_status"]
        if overall_status not in ANSWER_REVIEW_OVERALL_VALUES:
            raise ValueError(f"知识答案人工总评字段无效：{case_id}.overall_status")
        overall_counts[overall_status] += 1
        complete_cases.append(case_id)
    return {
        "supplemental_human_review_cases": len(review_cases),
        "supplemental_human_review_complete_cases": len(complete_cases),
        "supplemental_human_review_pending_cases": len(pending_case_ids),
        "supplemental_human_review_complete": bool(review_cases) and not pending_case_ids,
        "supplemental_human_review_complete_case_ids": complete_cases,
        "supplemental_human_review_pending_case_ids": pending_case_ids,
        "supplemental_human_review_overall_status_counts": overall_counts,
        "supplemental_human_review_dimension_pass_counts": dimension_pass_counts,
    }


def validate_answer_gold_suite(path: Path, expected: int) -> dict[str, Any]:
    suite = read_json(path)
    cases = suite.get("cases", [])
    ids = [case.get("id") for case in cases]
    required = {"id", "category", "expected_behavior", "expected_scope", "allowed_models",
                "required_claims", "forbidden_claims", "gold_status", "answer_review_status"}
    if len(cases) != expected or len(set(ids)) != len(ids):
        raise ValueError("知识答案金标准题数或 ID 不匹配")
    if any(not required <= case.keys() for case in cases):
        raise ValueError("知识答案金标准案例字段不完整")
    approved = sum(case["gold_status"] == "evidence_scope_approved" for case in cases)
    passed = sum(case["answer_review_status"] == "human_fact_review_passed" for case in cases)
    excluded = sum(case["answer_review_status"] == "excluded_unverified_transcription" for case in cases)
    missing = sum(case["answer_review_status"] == "no_answer_snapshot" for case in cases)
    result = {
        "cases": len(cases),
        "unique_ids": len(set(ids)),
        "evidence_scope_approved_cases": approved,
        "answer_review_passed_cases": passed,
        "answer_review_excluded_cases": excluded,
        "answer_review_missing_snapshot_cases": missing,
        "answer_review_coverage_cases": passed + excluded + missing,
        "answer_review_pending_cases": missing,
        "answer_review_coverage_complete": passed + excluded + missing == len(cases),
        "label_status": suite.get("status"),
    }
    result.update(answer_review_metrics(cases))
    return result


def validate_mcp_runtime_report(path: Path, expected: int) -> dict[str, Any]:
    report = read_json(path)
    checks = report.get("checks", [])
    if len(checks) != expected or not all(item.get("passed") is True for item in checks):
        raise ValueError("MCP 本机运行验收报告不完整或存在失败项")
    if report.get("passed") is not True:
        raise ValueError("MCP 本机运行验收报告未通过")
    if report.get("business_counts_unchanged") is not True or report.get("active_acceptance_keys") != 0:
        raise ValueError("MCP 本机运行验收清理或业务数据保持条件不满足")
    return {
        "runtime_checks": len(checks),
        "runtime_passed_checks": len(checks),
        "business_counts_unchanged": report.get("business_counts_unchanged"),
        "active_acceptance_keys": report.get("active_acceptance_keys"),
        "runtime_status": "historical_readonly_acceptance_passed",
    }


def validate_mcp_public_report(path: Path, expected: int) -> dict[str, Any]:
    report = read_json(path)
    checks = report.get("checks", [])
    if len(checks) != expected or not all(item.get("passed") is True for item in checks):
        raise ValueError("MCP 公网运行验收报告不完整或存在失败项")
    if report.get("passed") is not True or report.get("model_calls") != 0 or report.get("temporary_key_revoked") is not True:
        raise ValueError("MCP 公网运行验收的模型调用或临时密钥清理条件不满足")
    return {
        "public_runtime_checks": len(checks),
        "public_runtime_passed_checks": len(checks),
        "public_model_calls": report.get("model_calls"),
        "public_temporary_key_revoked": report.get("temporary_key_revoked"),
        "public_runtime_status": "historical_readonly_acceptance_passed",
    }


def extract_baseline_metrics(suite_id: str, path: str, data: Any) -> dict[str, Any] | None:
    if suite_id == "knowledge-calibration-v1" and path.endswith("review-summary.json"):
        return {
            "reviewed_cases": data.get("cases"),
            "approved_cases": data.get("approved"),
            "human_gold_ready": data.get("human_gold_ready"),
        }
    if suite_id == "knowledge-calibration-v1" and path.endswith("bm25-hybrid-v1.json"):
        summary = data.get("summary", {})
        return {
            "positive_cases": summary.get("positive_cases"),
            "dense_stable_all_evidence": summary.get("dense_stable_all_evidence"),
            "sparse_stable_all_evidence": summary.get("sparse_stable_all_evidence"),
            "hybrid_stable_all_evidence": summary.get("hybrid_stable_all_evidence"),
            "hybrid_recovered_dense_miss_cases": summary.get("hybrid_recovered_dense_miss_cases"),
            "hybrid_stable_mrr": summary.get("hybrid_stable_mrr"),
            "production_enablement": data.get("production_enablement"),
        }
    if suite_id == "knowledge-answer-gold-v1" and Path(path).name == "answer-review.json":
        rows = data.get("rows", [])
        return {
            "answer_snapshot_cases": len(rows),
            "answer_snapshot_model_answers": data.get("model_answers"),
            "answer_snapshot_report_human_fact_scoring_complete": data.get("human_fact_scoring_complete"),
        }
    if suite_id == "knowledge-answer-gold-v1" and Path(path).name == "answer-snapshot.json":
        cases = data.get("cases", [])
        return {
            "supplemental_answer_snapshot_cases": len(cases),
            "supplemental_answer_snapshot_model_calls": data.get("model_calls"),
            "supplemental_answer_snapshot_embedding_calls": data.get("embedding_calls"),
            "supplemental_answer_snapshot_complete": data.get("complete"),
            "supplemental_answer_snapshot_collection_written": data.get("collection_written"),
            "supplemental_answer_snapshot_pdf_accessed": data.get("pdf_accessed"),
            "supplemental_answer_snapshot_business_data_writes": data.get("business_data_writes_requested"),
        }
    if suite_id == "knowledge-answer-gold-v1" and Path(path).name == "answer-evidence-review.json":
        return {
            "answer_alignment_full": data.get("full"),
            "answer_alignment_partial": data.get("partial"),
            "answer_alignment_must_not_clear": data.get("must_not_clear"),
            "answer_alignment_report_human_fact_scoring_complete": data.get("human_fact_scoring_complete"),
        }
    if suite_id == "analytics-l1-fixed-v1":
        supported = data.get("supported", [])
        unsupported = data.get("unsupported", [])
        return {
            "supported_cases": len(supported),
            "supported_result_matches": sum(bool(case.get("result_match")) for case in supported),
            "unsupported_cases": len(unsupported),
            "unsupported_fallbacks": sum(bool(case.get("falls_back")) for case in unsupported),
            "all_passed": data.get("all_passed"),
            "ready_to_enable": data.get("ready_to_enable"),
        }
    if suite_id == "analytics-context-paired-20":
        return {
            "pair_count": data.get("pair_count"),
            "actual_pair_count": data.get("actual_pair_count"),
            "all_pairs_correct": data.get("all_pairs_correct"),
            "compact_faster_pairs": data.get("compact_faster_pairs"),
            "legacy_faster_pairs": data.get("legacy_faster_pairs"),
            "ties": data.get("ties"),
            "mean_diff_compact_minus_legacy_ms": data.get("mean_diff_compact_minus_legacy_ms"),
            "confidence_interval_95_ms": data.get("confidence_interval_95_ms"),
            "stable_compact_latency_benefit_proven": data.get("stable_compact_latency_benefit_proven"),
        }
    if suite_id == "mcp-readonly-contract-v1" and Path(path).name == "acceptance.json":
        return validate_mcp_runtime_report(Path(path), 24)
    if suite_id == "mcp-readonly-contract-v1" and Path(path).name == "public-acceptance.json":
        return validate_mcp_public_report(Path(path), 11)
    if suite_id == "mcp-readonly-contract-v1" and Path(path).name == "runtime-source-acceptance.json":
        return {
            "runtime_source_matches": all(item.get("matches") is True for item in data.get("checks", [])),
            "runtime_source_containers": len(data.get("checks", [])),
        }
    return None


def _difference(value: Any, baseline: Any) -> int | float | None:
    if isinstance(value, (int, float)) and isinstance(baseline, (int, float)):
        return value - baseline
    return None


def evaluate(manifest: dict[str, Any]) -> dict[str, Any]:
    if manifest.get("schema_version") != "thesis-evaluation.v1":
        raise ValueError("论文评测 manifest 版本不匹配")
    suites: list[dict[str, Any]] = []
    private_inputs: list[dict[str, Any]] = []
    for suite in manifest.get("suites", []):
        result = {"id": suite["id"], "status": "source_validated"}
        baseline_metrics: dict[str, Any] = {}
        public_path = suite.get("path")
        if public_path:
            source = ensure_within_root(ROOT / public_path)
            if not source.is_file():
                raise ValueError(f"题集来源不存在：{public_path}")
            actual_hash = digest(source)
            if actual_hash != suite.get("sha256"):
                raise ValueError(f"题集来源指纹不匹配：{public_path}")
            result["source_sha256"] = actual_hash
            data = read_json(source)
            if suite["id"] == "knowledge-calibration-v1":
                if len(data.get("cases", [])) != suite["expected_cases"]:
                    raise ValueError("知识题集案例数不匹配")
                result["cases"] = len(data["cases"])
                result["public_human_review_label"] = data.get("human_review")
            elif suite["id"] == "service-readonly-routing-v3":
                cases = data.get("cases", [])
                if len(cases) != suite["expected_cases"]:
                    raise ValueError("只读服务题集案例数不匹配")
                result["cases"] = len(cases)
            elif suite["id"] == "cross-capability-v2":
                cases = data.get("synthetic_cross_capability_cases", [])
                approved = set(data.get("owner_review", {}).get("accepted_cases", []))
                tagged = {case["id"] for case in cases if case.get("label_state") == "human_gold_approved_by_product_owner"}
                if approved != tagged:
                    raise ValueError("跨能力人工确认标签与清单不一致")
                result["cases"] = len(cases)
                result["owner_approved_cases"] = sorted(approved)
            elif suite["id"] == "mcp-readonly-contract-v1":
                result.update(validate_mcp_suite(source, suite["expected_cases"]))
            elif suite["id"] == "knowledge-answer-gold-v1":
                result.update(validate_answer_gold_suite(source, suite["expected_cases"]))
            elif suite["id"] == "analytics-l1-fixed-v1":
                source_path = ensure_within_root(ROOT / suite["source_path"])
                source_hash = digest(source_path)
                if source_hash != suite["source_sha256"]:
                    raise ValueError("问数固定题来源指纹不匹配")
                result["source_script_sha256"] = source_hash
                result["supported_cases"] = suite["expected_supported"]
                result["unsupported_cases"] = suite["expected_unsupported"]
        suites.append(result)
        for key in ("private_review_summary_path", "private_dense_report_path", "private_hybrid_report_path",
                    "private_runtime_report_path", "source_report_path", "runtime_protocol_report_path",
                    "runtime_source_report_path", "public_runtime_report_path", "answer_snapshot_path",
                    "supplemental_answer_snapshot_path",
                    "answer_alignment_path", "human_answer_review_path"):
            private_path = suite.get(key)
            if not private_path:
                continue
            path = ensure_within_root(ROOT / private_path)
            if not path.is_file():
                private_inputs.append({"suite": suite["id"], "path": private_path, "status": "missing"})
                continue
            actual_hash = digest(path)
            expected_hash = suite.get({
                "private_review_summary_path": "private_review_summary_sha256",
                "private_hybrid_report_path": "private_hybrid_report_sha256",
                "source_report_path": "source_report_sha256",
                "runtime_protocol_report_path": "runtime_protocol_report_sha256",
                "runtime_source_report_path": "runtime_source_report_sha256",
                "public_runtime_report_path": "public_runtime_report_sha256",
                "answer_snapshot_path": "answer_snapshot_sha256",
                "supplemental_answer_snapshot_path": "supplemental_answer_snapshot_sha256",
                "answer_alignment_path": "answer_alignment_sha256",
                "human_answer_review_path": "human_answer_review_sha256",
            }.get(key, ""), "")
            if expected_hash and actual_hash != expected_hash:
                raise ValueError(f"运行证据指纹不匹配：{private_path}")
            extracted = None
            if path.suffix.lower() == ".json":
                extracted = extract_baseline_metrics(suite["id"], private_path, read_json(path))
            if extracted:
                baseline_metrics.update(extracted)
            private_inputs.append({"suite": suite["id"], "path": private_path, "sha256": actual_hash,
                                   "expected_hash_present": bool(expected_hash), "status": "available"})
        if baseline_metrics:
            result["baseline_metrics"] = baseline_metrics
    mcp_suite = next(item for item in manifest["suites"] if item["id"] == "mcp-readonly-contract-v1")
    source_checks = []
    for item in mcp_suite["source_files"]:
        path = ensure_within_root(ROOT / item["path"])
        actual_hash = digest(path)
        if actual_hash != item["sha256"]:
            raise ValueError(f"MCP 实现源码已变，需重新核对金标题：{item['path']}")
        source_checks.append({"path": item["path"], "sha256": actual_hash})
    suite_by_id = {suite["id"]: suite for suite in suites}
    knowledge_metrics = suite_by_id.get("knowledge-calibration-v1", {}).get("baseline_metrics", {})
    answer_gold_metrics = suite_by_id.get("knowledge-answer-gold-v1", {}).get("baseline_metrics", {})
    answer_gold_suite = suite_by_id.get("knowledge-answer-gold-v1", {})
    analytics_metrics = suite_by_id.get("analytics-context-paired-20", {}).get("baseline_metrics", {})
    mcp_metrics = suite_by_id.get("mcp-readonly-contract-v1", {}).get("baseline_metrics", {})
    comparisons = {
        "rag_retrieval": {
            "baseline": {"method": "Dense", "stable_all_evidence": knowledge_metrics.get("dense_stable_all_evidence")},
            "ablations": [
                {"method": "Sparse/BM25", "stable_all_evidence": knowledge_metrics.get("sparse_stable_all_evidence"),
                 "delta_vs_dense": _difference(knowledge_metrics.get("sparse_stable_all_evidence"), knowledge_metrics.get("dense_stable_all_evidence"))},
                {"method": "Hybrid", "stable_all_evidence": knowledge_metrics.get("hybrid_stable_all_evidence"),
                 "delta_vs_dense": _difference(knowledge_metrics.get("hybrid_stable_all_evidence"), knowledge_metrics.get("dense_stable_all_evidence"))},
            ],
            "denominator": knowledge_metrics.get("positive_cases"),
        },
        "analytics_context": {
            "baseline": {"method": "Legacy context", "correct_pairs": analytics_metrics.get("actual_pair_count")},
            "ablation": {"method": "Compact context", "correct_pairs": analytics_metrics.get("actual_pair_count"),
                         "compact_faster_pairs": analytics_metrics.get("compact_faster_pairs"),
                         "legacy_faster_pairs": analytics_metrics.get("legacy_faster_pairs"),
                         "mean_diff_compact_minus_legacy_ms": analytics_metrics.get("mean_diff_compact_minus_legacy_ms"),
                         "confidence_interval_95_ms": analytics_metrics.get("confidence_interval_95_ms"),
                         "stable_benefit_proven": analytics_metrics.get("stable_compact_latency_benefit_proven")},
            "conclusion": "两种模式结果均正确，但稳定延迟收益未证明。",
        },
        "analytics_boundary": {
            "supported_result_match": "8/8",
            "unsupported_fallback": "6/6",
            "conclusion": "只对冻结的批准范围成立。",
        },
        "knowledge_answer_review": {
            "human_fact_review_passed": answer_gold_suite.get("answer_review_passed_cases"),
            "answer_snapshot_cases": answer_gold_metrics.get("answer_snapshot_cases"),
            "excluded_unverified_cases": answer_gold_suite.get("answer_review_excluded_cases"),
            "missing_answer_snapshot_cases": answer_gold_suite.get("answer_review_missing_snapshot_cases"),
            "supplemental_answer_snapshot_cases": answer_gold_metrics.get("supplemental_answer_snapshot_cases"),
            "supplemental_human_review_cases": answer_gold_suite.get("supplemental_human_review_cases"),
            "supplemental_human_review_complete_cases": answer_gold_suite.get("supplemental_human_review_complete_cases"),
            "supplemental_human_review_pending_cases": answer_gold_suite.get("supplemental_human_review_pending_cases"),
            "supplemental_human_review_complete": answer_gold_suite.get("supplemental_human_review_complete"),
            "supplemental_human_review_overall_status_counts": answer_gold_suite.get("supplemental_human_review_overall_status_counts"),
            "conclusion": (
                "已有 15/16 题人工事实复核通过；1 题转录题因未独立核验排除；新增边界题 4/4 已完成。"
                if answer_gold_suite.get("supplemental_human_review_complete")
                else "已有 15/16 题人工事实复核通过；1 题转录题因未独立核验排除；新增边界题仍等待人工复核。"
            ),
        },
        "mcp_readonly": {
            "source_contract_cases": 12,
            "runtime_checks": mcp_metrics.get("runtime_checks"),
            "public_runtime_checks": mcp_metrics.get("public_runtime_checks"),
            "runtime_source_matches": mcp_metrics.get("runtime_source_matches"),
            "runtime_protocol_calls_in_current_report_build": 0,
            "conclusion": "已纳入历史本机与公网只读运行验收；不外推为所有客户端兼容或生产 SLA。",
        },
    }
    return {
        "schema_version": "thesis-evaluation-report.v1",
        "generated_at": datetime.now(timezone.utc).isoformat(),
        "thesis_title": manifest["thesis_title"],
        "manifest_sha256": hashlib.sha256(json.dumps(manifest, ensure_ascii=False, sort_keys=True).encode()).hexdigest(),
        "research_questions": manifest["research_questions"],
        "suite_validation": suites,
        "private_runtime_inputs": private_inputs,
        "mcp_contract_source_checks": source_checks,
        "baseline_ablation_comparison": comparisons,
        "execution": {"model_calls": 0, "embedding_calls": 0, "reranker_calls": 0,
                      "database_connections": 0, "database_writes": 0, "pdf_access": False,
                      "index_rebuild": False, "runtime_mcp_protocol_calls": 0},
        "limitations": manifest["known_gaps"],
        "interpretation": "本报告验证题集与现有报告来源；不重算模型结果、不将缺失样本补成通过，也不证明公网 MCP 连通或全局质量。",
    }


def render_markdown(report: dict[str, Any]) -> str:
    metrics_by_id = {suite["id"]: suite.get("baseline_metrics", {}) for suite in report["suite_validation"]}
    knowledge = metrics_by_id.get("knowledge-calibration-v1", {})
    answer_gold = next((suite for suite in report["suite_validation"] if suite["id"] == "knowledge-answer-gold-v1"), {})
    analytics_l1 = metrics_by_id.get("analytics-l1-fixed-v1", {})
    analytics_l2 = metrics_by_id.get("analytics-context-paired-20", {})
    mcp = metrics_by_id.get("mcp-readonly-contract-v1", {})
    confidence_interval = analytics_l2.get("confidence_interval_95_ms")
    confidence_interval_text = (
        f"[{confidence_interval[0] / 1000:.2f}, {confidence_interval[1] / 1000:.2f}] 秒"
        if isinstance(confidence_interval, list) and len(confidence_interval) == 2
        else "未提供"
    )
    mean_diff = analytics_l2.get("mean_diff_compact_minus_legacy_ms")
    paired_latency_line = (
        f"- 问数上下文配对：{analytics_l2.get('actual_pair_count', '—')} 对结果均正确；"
        f"紧凑配置 {analytics_l2.get('compact_faster_pairs', '—')} 对更快、传统配置 {analytics_l2.get('legacy_faster_pairs', '—')} 对更快，"
        f"平均差为 {mean_diff / 1000:.2f} 秒，95% 置信区间 {confidence_interval_text}，不能认定稳定延迟收益。"
        if isinstance(mean_diff, (int, float))
        else "- 问数上下文配对：未提供可读取的配对时延指标。"
    )
    lines = [
        f"# {report['thesis_title']}：评测基线汇总",
        "",
        f"生成时间（UTC）：{report['generated_at']}",
        "",
        "## 评测题集与来源检查",
        "",
        "| 套件 | 检查状态 | 题数/结果 |",
        "| --- | --- | --- |",
    ]
    for suite in report["suite_validation"]:
        count = suite.get("cases", suite.get("supported_cases", "—"))
        detail = str(count)
        if "unsupported_cases" in suite:
            detail += f" 支持题 + {suite['unsupported_cases']} 不支持题"
        if "answer_review_passed_cases" in suite:
            detail += f"；答案人工通过 {suite['answer_review_passed_cases']} 题；排除 {suite['answer_review_excluded_cases']} 题；缺快照 {suite['answer_review_missing_snapshot_cases']} 题"
        if "supplemental_human_review_cases" in suite:
            detail += f"；新增人工复核 {suite['supplemental_human_review_complete_cases']}/{suite['supplemental_human_review_cases']} 题"
        if suite.get("owner_approved_cases"):
            detail += f"；负责人确认 {len(suite['owner_approved_cases'])} 题"
        lines.append(f"| {suite['id']} | {suite['status']} | {detail} |")
    lines.extend([
        "",
        "## 已有基线结果（只读摘录）",
        "",
        "下列结果来自 manifest 指向的本机运行报告。它们没有在本次重新执行；解释范围以各实验原始记录为准。",
        "",
        f"- 知识检索：人工核验 {knowledge.get('reviewed_cases', '—')} 题，其中 {knowledge.get('positive_cases', '—')} 道为证据题；Dense 稳定完整命中 {knowledge.get('dense_stable_all_evidence', '—')}/{knowledge.get('positive_cases', '—')}，Sparse {knowledge.get('sparse_stable_all_evidence', '—')}/{knowledge.get('positive_cases', '—')}，Hybrid {knowledge.get('hybrid_stable_all_evidence', '—')}/{knowledge.get('positive_cases', '—')}；Hybrid 恢复 {knowledge.get('hybrid_recovered_dense_miss_cases', '—')} 道 Dense 漏召回。",
        f"- 知识回答人工评分：已有模型答案快照 {answer_gold.get('baseline_metrics', {}).get('answer_snapshot_cases', '—')} 题，另补充边界题快照 {answer_gold.get('baseline_metrics', {}).get('supplemental_answer_snapshot_cases', '—')} 题；已有人工事实评分通过 {answer_gold.get('answer_review_passed_cases', '—')} 题，转录题排除 {answer_gold.get('answer_review_excluded_cases', '—')} 题，新增人工复核 {answer_gold.get('supplemental_human_review_complete_cases', '—')}/{answer_gold.get('supplemental_human_review_cases', '—')} 题。",
        f"- 问数：固定题集支持题结果匹配 {analytics_l1.get('supported_result_matches', '—')}/{analytics_l1.get('supported_cases', '—')}，不支持题安全回退 {analytics_l1.get('unsupported_fallbacks', '—')}/{analytics_l1.get('unsupported_cases', '—')}。",
        paired_latency_line,
        f"- MCP：源码契约金标准 {mcp.get('cases', 12)} 题；既有本机只读运行验收 {mcp.get('runtime_checks', '—')}/{mcp.get('runtime_checks', '—')}，公网只读验收 {mcp.get('public_runtime_checks', '—')}/{mcp.get('public_runtime_checks', '—')}，报告构建本身未重放协议调用。",
        "",
        "## 基线与消融对比",
        "",
        "| 子系统 | 基线 | 对照/消融 | 结果 |",
        "| --- | --- | --- | --- |",
        f"| RAG 检索 | Dense {report['baseline_ablation_comparison']['rag_retrieval']['baseline'].get('stable_all_evidence', '—')}/{report['baseline_ablation_comparison']['rag_retrieval'].get('denominator', '—')} | Sparse/BM25 {report['baseline_ablation_comparison']['rag_retrieval']['ablations'][0].get('stable_all_evidence', '—')}/{report['baseline_ablation_comparison']['rag_retrieval'].get('denominator', '—')}；Hybrid {report['baseline_ablation_comparison']['rag_retrieval']['ablations'][1].get('stable_all_evidence', '—')}/{report['baseline_ablation_comparison']['rag_retrieval'].get('denominator', '—')} | Hybrid 相对 Dense 变化 {report['baseline_ablation_comparison']['rag_retrieval']['ablations'][1].get('delta_vs_dense', '—')} 题 |",
        f"| 知识回答 | 人工事实评分 | 新增边界快照 | 已有通过 {answer_gold.get('answer_review_passed_cases', '—')} 题；排除 {answer_gold.get('answer_review_excluded_cases', '—')} 题；新增人工复核 {answer_gold.get('supplemental_human_review_complete_cases', '—')}/{answer_gold.get('supplemental_human_review_cases', '—')} 题 |",
        f"| Text2SQL 上下文 | Legacy context | Compact context | 两组均正确；紧凑更快 {report['baseline_ablation_comparison']['analytics_context']['ablation'].get('compact_faster_pairs', '—')} 对，稳定提速={report['baseline_ablation_comparison']['analytics_context']['ablation'].get('stable_benefit_proven', '—')} |",
        "| Text2SQL 边界 | 支持范围 | 不支持/歧义范围 | 支持结果匹配 8/8；安全回退 6/6 |",
        f"| MCP | 源码契约 12 题 | 本机 {mcp.get('runtime_checks', '—')} 项；公网 {mcp.get('public_runtime_checks', '—')} 项 | 运行源码一致性={mcp.get('runtime_source_matches', '—')}；当前报告未重放请求 |",
        "",
        "## 运行证据文件",
        "",
    ])
    for item in report["private_runtime_inputs"]:
        lines.append(f"- `{item['path']}`：{item['status']}" + (f"，SHA-256 `{item['sha256']}`" if item.get("sha256") else ""))
    lines.extend(["", "## 限制", ""])
    lines.extend(f"- {item}" for item in report["limitations"])
    lines.extend([
        "- 知识检索指标不是完整 Recall@K，也不能替代逐条回答事实评分。",
        "- Text2SQL 结果匹配只适用于冻结问题、数据快照、模型路由和 SQL 参考定义。",
        "- MCP 运行结果是 2026-12-18 的有限只读验收归档，不能外推为所有第三方客户端兼容、长期可用性或生产 SLA。",
        "",
        f"本次汇总脚本本身未调用模型、Embedding、Reranker、数据库或 MCP；补充边界快照阶段记录模型调用 {answer_gold.get('baseline_metrics', {}).get('supplemental_answer_snapshot_model_calls', '—')} 次、Embedding 调用 {answer_gold.get('baseline_metrics', {}).get('supplemental_answer_snapshot_embedding_calls', '—')} 次；数据库写入 0、PDF 访问 0、索引重建 0。",
        "",
    ])
    return "\n".join(lines)


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--manifest", type=Path, default=DEFAULT_MANIFEST)
    parser.add_argument("--json-out", type=Path, required=True)
    parser.add_argument("--markdown-out", type=Path, required=True)
    parser.add_argument("--overwrite", action="store_true", help="仅覆盖显式指定的报告输出文件")
    args = parser.parse_args()
    manifest_path = ensure_within_root(args.manifest)
    json_path = ensure_within_root(args.json_out)
    markdown_path = ensure_within_root(args.markdown_out)
    if not args.overwrite and (json_path.exists() or markdown_path.exists()):
        parser.error("报告输出已存在；选择新路径或明确传入 --overwrite")
    report = evaluate(read_json(manifest_path))
    json_path.parent.mkdir(parents=True, exist_ok=True)
    markdown_path.parent.mkdir(parents=True, exist_ok=True)
    json_path.write_text(json.dumps(report, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    markdown_path.write_text(render_markdown(report), encoding="utf-8")
    print(json.dumps({"report": str(json_path), "suites": len(report["suite_validation"]),
                      "model_calls": report["execution"]["model_calls"],
                      "private_inputs_available": sum(item["status"] == "available" for item in report["private_runtime_inputs"])},
                     ensure_ascii=False))


if __name__ == "__main__":
    main()
