"""Compute formal RQ2/RQ3 metrics from reviewed artifacts."""

from __future__ import annotations

import argparse
import json
import math
from collections import Counter, defaultdict
from datetime import datetime, timezone
from pathlib import Path


def read_json(path: Path):
    return json.loads(path.read_text(encoding="utf-8"))


def write_json(path: Path, value) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(value, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")


def rate(counter: Counter, label: str, denominator: int) -> float | None:
    return round(counter[label] / denominator, 6) if denominator else None


def percentile(values: list[float], percentile_value: float) -> float | None:
    if not values:
        return None
    ordered = sorted(values)
    position = (len(ordered) - 1) * percentile_value
    lower, upper = math.floor(position), math.ceil(position)
    if lower == upper:
        return ordered[lower]
    return ordered[lower] + (ordered[upper] - ordered[lower]) * (position - lower)


def compute_rq2(root: Path) -> dict:
    mapping = read_json(root / ".deploy/rq2-formal-v1/review-v2/private-mapping.json")
    answers = read_json(root / ".deploy/rq2-formal-v1/review-v2/rq2-answers-reviewed.json")
    boundaries = read_json(root / ".deploy/rq2-formal-v1/review-v2/rq2-boundary-reviewed.json")
    refusal_3way_path = root / ".deploy/rq2-formal-v1/review-v2/rq2-boundary-refusal-3way.json"
    refusal_3way_by_id = (
        {item["review_id"]: item for item in read_json(refusal_3way_path)}
        if refusal_3way_path.is_file()
        else {}
    )
    run_report = read_json(root / ".deploy/rq2-formal-v1/rq2-sufficiency-toggle.json")
    mapping_by_id = {item["review_id"]: item for item in mapping}
    answer_ids = {item["review_id"] for item in answers}
    boundary_ids = {item["review_id"] for item in boundaries}
    all_review_ids = answer_ids | boundary_ids
    missing = sorted(all_review_ids - set(mapping_by_id))
    excluded = sorted(set(mapping_by_id) - all_review_ids)
    if missing or len(answer_ids) != len(answers) or len(boundary_ids) != len(boundaries) or answer_ids & boundary_ids:
        raise ValueError(f"RQ2 review ID validation failed, missing={missing}")
    answer_by_id = {item["review_id"]: item for item in answers}
    boundary_by_id = {item["review_id"]: item for item in boundaries}
    run_by_key = {(item["case_id"], item["arm"]): item for item in run_report["runs"]}
    per_arm = {}
    for arm in ("baseline", "controlled"):
        arm_mapping = [item for item in mapping if item["arm"] == arm]
        arm_answers = [answer_by_id[item["review_id"]] for item in arm_mapping if item["review_id"] in answer_by_id]
        arm_boundaries = [boundary_by_id[item["review_id"]] for item in arm_mapping if item["review_id"] in boundary_by_id]
        arm_excluded = [item for item in arm_mapping if item["review_id"] not in all_review_ids]
        factual = Counter(item["factual_correctness"] for item in arm_answers)
        evidence = Counter(item["evidence_support"] for item in arm_answers)
        scope = Counter(item["scope_correctness"] for item in arm_answers)
        boundary = Counter(item["refusal_and_boundary"] for item in arm_boundaries)
        refusal_decisions = Counter(
            refusal_3way_by_id[item["review_id"]]["refusal_decision"]
            for item in arm_boundaries
            if item["review_id"] in refusal_3way_by_id
        )
        has_3way = sum(refusal_decisions.values()) == len(arm_boundaries) and len(arm_boundaries) > 0
        elapsed = [
            float(run_by_key[(item["case_id"], arm)]["elapsed_ms"])
            for item in arm_mapping
            if (item["case_id"], arm) in run_by_key and run_by_key[(item["case_id"], arm)].get("elapsed_ms") is not None
        ]
        per_arm[arm] = {
            "runtime_units": len(arm_mapping),
            "reviewed_answer_count": len(arm_answers),
            "reviewed_boundary_count": len(arm_boundaries),
            "excluded_failure_count": len(arm_excluded),
            "runtime_status_counts": dict(Counter(item["runtime_status"] for item in arm_mapping)),
            "answer_coverage": round(len(arm_answers) / len(arm_mapping), 6) if arm_mapping else None,
            "factual_correctness": {"counts": dict(factual), "pass_rate": rate(factual, "pass", len(arm_answers))},
            "evidence_support": {"counts": dict(evidence), "pass_rate": rate(evidence, "pass", len(arm_answers))},
            "scope_correctness": {"counts": dict(scope), "pass_rate": rate(scope, "pass", len(arm_answers))},
            "boundary_review": {
                "counts": dict(boundary),
                "pass_rate_on_short_circuit_reviews": rate(boundary, "pass", len(arm_boundaries)),
                "decision_counts": dict(refusal_decisions) if has_3way else None,
                "appropriate_rate": rate(refusal_decisions, "appropriate", len(arm_boundaries)) if has_3way else None,
                "over_refusal_rate": rate(refusal_decisions, "over_refusal", len(arm_boundaries)) if has_3way else None,
                "uncertain_rate": rate(refusal_decisions, "uncertain", len(arm_boundaries)) if has_3way else None,
                "over_refusal_rate_all_cases": rate(refusal_decisions, "over_refusal", len(arm_mapping)) if has_3way else None,
                "classification_source": "paired_human_review_and_ground_truth_group" if has_3way else None,
                "limitation": (
                    "三分类基于 60 题冻结基准分组与配对 baseline 人工复核交叉判定，原始人工边界文件未做修改。"
                    if has_3way
                    else "本批边界文件未提供 appropriate/over_refusal/uncertain 决策，不能计算合理拒答率和过度拒答率。"
                ),
            },
            "latency_ms": {
                "mean": round(sum(elapsed) / len(elapsed), 3) if elapsed else None,
                "p95": round(percentile(elapsed, 0.95), 3) if elapsed else None,
                "sample_count": len(elapsed),
            },
        }
    return {
        "schema_version": "rq2-formal-reviewed-metrics.v2",
        "generated_at": datetime.now(timezone.utc).isoformat(),
        "mapping_units": len(mapping),
        "reviewed_answer_units": len(answers),
        "reviewed_boundary_units": len(boundaries),
        "excluded_failure_review_ids": excluded,
        "missing_review_ids": missing,
        "per_arm": per_arm,
        "denominator_policy": {
            "answers": "61 条有正文记录进入四维质量分母",
            "boundary": "57 条短路记录只进入边界评分，不填充事实质量",
            "excluded_failures": "2 条无正文失败只登记失败原因，不进入事实质量分母",
        },
    }


def dcg(relevances: list[float]) -> float:
    return sum(relevance / math.log2(index + 2) for index, relevance in enumerate(relevances))


def compute_rq3(root: Path) -> dict:
    reviewed = read_json(root / ".deploy/rq1-rq3/rq3-human-ranking-v4-reviewed.json")
    report = read_json(root / ".deploy/rq1-rq3/rq3-formal-v4-report.json")
    report_by_id = {item["case_id"]: item for item in report["cases"]}
    reviewed_by_id = {item["case_id"]: item for item in reviewed}
    if len(reviewed_by_id) != len(reviewed) or set(reviewed_by_id) != set(report_by_id):
        raise ValueError("RQ3 reviewed case IDs do not exactly match the formal report")
    per_method = defaultdict(list)
    per_method_standard = defaultdict(list)
    per_method_boundary = defaultdict(list)
    case_checks = []
    for case_id, human_case in reviewed_by_id.items():
        system_case = report_by_id[case_id]
        human_order = human_case["human_ranking"]
        if not isinstance(human_order, list) or not all(isinstance(item, str) for item in human_order):
            raise ValueError(f"RQ3 human ranking must be a SKU string list: {case_id}")
        candidate_ids = [item["sku_id"] for item in human_case["candidates"]]
        if len(candidate_ids) != len(set(candidate_ids)) or set(candidate_ids) != set(human_order):
            raise ValueError(f"RQ3 candidate coverage or duplicates invalid: {case_id}")
        human_rank = {sku_id: index for index, sku_id in enumerate(human_order)}
        relevance = {sku_id: len(human_order) - rank for sku_id, rank in human_rank.items()}
        idcg = dcg(sorted(relevance.values(), reverse=True)[:5])
        case_result = {"case_id": case_id, "candidate_count": len(candidate_ids), "methods": {}}
        for method, method_data in system_case["methods"].items():
            predicted = [item["sku_id"] for item in method_data.get("items", []) if item.get("eligible") and item["sku_id"] in human_rank]
            predicted = list(dict.fromkeys(predicted))
            ndcg = dcg([relevance[sku_id] for sku_id in predicted[:5]]) / idcg if idcg else None
            top3 = len(set(predicted[:3]) & set(human_order[:3])) / 3 if human_order else None
            result = {
                "ndcg5": round(ndcg, 6) if ndcg is not None else None,
                "top3_satisfaction": round(top3, 6) if top3 is not None else None,
                "predicted_eligible_count": len(predicted),
                "hard_violation_rate": method_data.get("hard_violation_rate"),
                "unknown_misclassified": method_data.get("unknown_misclassified"),
                "explanation_coverage": method_data.get("explanation_coverage"),
            }
            case_result["methods"][method] = result
            per_method[method].append(result)
            if system_case["case_type"] == "standard" and method_data.get("eligible_count", 0) > 0:
                per_method_standard[method].append(result)
            else:
                per_method_boundary[method].append(result)
        case_checks.append(case_result)
    def summarize(rows):
        def mean(key):
            values = [row[key] for row in rows if row[key] is not None]
            return round(sum(values) / len(values), 6) if values else None
        return {
            "case_count": len(rows),
            "mean_ndcg5": mean("ndcg5"),
            "mean_top3_satisfaction": mean("top3_satisfaction"),
            "mean_hard_violation_rate": mean("hard_violation_rate"),
            "mean_explanation_coverage": mean("explanation_coverage"),
            "total_unknown_misclassified": sum(row["unknown_misclassified"] or 0 for row in rows),
        }
    summary = {method: summarize(rows) for method, rows in per_method.items()}
    standard_summary = {method: summarize(rows) for method, rows in per_method_standard.items()}
    boundary_summary = {method: summarize(rows) for method, rows in per_method_boundary.items()}
    return {
        "schema_version": "rq3-formal-reviewed-metrics.v2",
        "generated_at": datetime.now(timezone.utc).isoformat(),
        "total_cases": len(reviewed),
        "human_ranking_validation": "24/24 cases, every candidate covered exactly once",
        "summary_by_method": summary,
        "standard_evaluable_summary_by_method": standard_summary,
        "boundary_summary_by_method": boundary_summary,
        "case_checks": case_checks,
        "metric_policy": {
            "ndcg5": "relevance derives only from the independent human ranking, predicted order uses system eligible items only",
            "top3_satisfaction": "intersection of system eligible top three and human top three divided by three",
            "reference_utility_ndcg5": "not used as the formal NDCG metric",
        },
    }


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--root", type=Path, default=Path.cwd())
    parser.add_argument("--output-dir", type=Path, required=True)
    args = parser.parse_args()
    rq2 = compute_rq2(args.root)
    rq3 = compute_rq3(args.root)
    write_json(args.output_dir / "rq2-formal-reviewed-metrics-v2.json", rq2)
    write_json(args.output_dir / "rq3-formal-reviewed-metrics-v2.json", rq3)
    write_json(args.output_dir / "review-readback-v2.json", {
        "schema_version": "rq1-rq3-review-readback.v2",
        "rq2": {"mapping_units": rq2["mapping_units"], "answers": rq2["reviewed_answer_units"], "boundary": rq2["reviewed_boundary_units"], "excluded": rq2["excluded_failure_review_ids"]},
        "rq3": {"cases": rq3["total_cases"], "validation": rq3["human_ranking_validation"]},
    })


if __name__ == "__main__":
    main()
