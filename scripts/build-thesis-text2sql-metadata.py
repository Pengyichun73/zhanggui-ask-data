"""Build a non-secret Text2SQL reproducibility manifest from existing evidence."""

from __future__ import annotations

import argparse
import hashlib
import json
from datetime import datetime, timezone
from pathlib import Path
from typing import Any


ROOT = Path(__file__).resolve().parents[1]


def read_json(path: Path) -> Any:
    return json.loads(path.read_text(encoding="utf-8"))


def digest(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def resolve(value: str) -> Path:
    path = (ROOT / value).resolve()
    if ROOT not in path.parents and path != ROOT:
        raise ValueError(f"路径超出项目根目录：{value}")
    return path


def relative(path: Path) -> str:
    return path.relative_to(ROOT).as_posix()


def source_record(path_value: str) -> dict[str, str]:
    path = resolve(path_value)
    return {"path": relative(path), "sha256": digest(path)}


def build_manifest(
    scope: dict[str, Any],
    l1: dict[str, Any],
    l2: dict[str, Any],
    runtime: dict[str, Any] | None,
    paths: dict[str, Path],
) -> dict[str, Any]:
    supported = []
    for case in l1.get("supported", []):
        supported.append({
            "case_id": case.get("case_id"),
            "metrics": case.get("metrics", []),
            "result_match": case.get("result_match"),
            "response_table_match": case.get("response_table_match"),
            "row_count": case.get("row_count"),
            "resolved_year": case.get("resolved_year"),
            "actual_sql": case.get("actual_sql"),
            "reference_sql": case.get("reference_sql"),
            "actual_result_snapshot": case.get("actual_rows", []),
            "reference_result_snapshot": case.get("reference_rows", []),
            "reference_snapshot_basis": "l1_report_executes_and_compares_both_queries",
            "reference_sql_source": {
                "path": relative(paths["l1_source"]),
                "symbol": "golden_sql",
                "recorded_in_l1_report": True,
            },
        })

    unsupported = []
    for case in l1.get("unsupported", []):
        unsupported.append({
            "case_id": case.get("case_id"),
            "falls_back": case.get("falls_back"),
            "fallback_reason_code": case.get("fallback_reason_code"),
            "reason_evidence": "The current L1 report records the fixed case fallback category.",
        })

    model = (runtime or {}).get("model", {})
    return {
        "schema_version": "thesis-text2sql-reproducibility.v1",
        "status": "captured",
        "generated_at": datetime.now(timezone.utc).isoformat(),
        "evaluation_mode": l1.get("mode"),
        "model_identity": {
            "llm_alias": model.get("analytics_llm_model") or model.get("llm_alias"),
            "model_calls_in_l1": 0,
            "source": "runtime_context_and_l1_report",
        },
        "schema": {
            "manifest": source_record("evaluation/analytics/approved-business-scope-v1.json"),
            "schema_version": scope.get("schema_version"),
            "approved_metrics": scope.get("scope", {}).get("approved_metrics", []),
            "approved_dimensions": scope.get("scope", {}).get("approved_dimensions_observed", []),
        },
        "l1": {
            "report": source_record(".deploy/analytics-l1-enable-20261219/report.json"),
            "source_suite": source_record("scripts/evaluate-analytics-l1.py"),
            "supported_case_count": len(supported),
            "unsupported_case_count": len(unsupported),
            "supported_cases": supported,
            "unsupported_cases": unsupported,
            "all_passed": l1.get("all_passed"),
            "registered_metrics": l1.get("registered_metrics", []),
            "production_enablement": l1.get("production_enablement"),
            "ready_to_enable": l1.get("ready_to_enable"),
        },
        "l2": {
            "paired_latency_report": source_record(".deploy/analytics-l2-20261218/paired-latency-summary-20.json"),
            "pair_count": l2.get("pair_count"),
            "all_pairs_correct": l2.get("all_pairs_correct"),
            "compact_faster_pairs": l2.get("compact_faster_pairs"),
            "legacy_faster_pairs": l2.get("legacy_faster_pairs"),
            "mean_diff_compact_minus_legacy_ms": l2.get("mean_diff_compact_minus_legacy_ms"),
            "confidence_interval_95_ms": l2.get("confidence_interval_95_ms"),
            "stable_compact_latency_benefit_proven": l2.get("stable_compact_latency_benefit_proven"),
            "model_calls_added": l2.get("model_calls_added"),
            "business_writes": l2.get("business_writes"),
            "note": l2.get("note"),
        },
        "supplemental_evidence": [
            source_record(".deploy/analytics-l2-20261217/deterministic-boundary-extension.json"),
            source_record(".deploy/analytics-l2-20261217/approved-dimensions-all-metrics.json"),
            source_record(".deploy/analytics-l2-20261217/business-matrix-gap-project-ai.json"),
        ],
        "limitations": [
            "L1 参考 SQL、实际 SQL、两组结果快照和解析年份来自 2026-12-19 的只读报告。",
            "回退原因是固定评测案例的结构化类别，不等同于模型链路的完整错误堆栈。",
            "L2 延迟报告只代表已保存的 20 组配对，不能证明稳定提速或全部业务问题覆盖。",
            "此 manifest 记录只读运行证据，不代表生产开关已开启。",
        ],
    }


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output", type=Path, default=Path("evaluation/thesis/text2sql-reproducibility-v1.json"))
    parser.add_argument("--runtime-context", type=Path, default=Path(".deploy/thesis-evaluation/runtime-context-v1.json"))
    parser.add_argument("--overwrite", action="store_true")
    args = parser.parse_args()
    output = (ROOT / args.output).resolve() if not args.output.is_absolute() else args.output.resolve()
    if ROOT not in output.parents:
        parser.error("输出必须位于项目根目录内")
    if output.exists() and not args.overwrite:
        parser.error(f"输出已存在：{output}；如需覆盖请传入 --overwrite")

    paths = {
        "scope": resolve("evaluation/analytics/approved-business-scope-v1.json"),
        "l1": resolve(".deploy/analytics-l1-enable-20261219/report.json"),
        "l1_source": resolve("scripts/evaluate-analytics-l1.py"),
        "l2": resolve(".deploy/analytics-l2-20261218/paired-latency-summary-20.json"),
        "runtime": resolve(str(args.runtime_context)),
    }
    for key, path in paths.items():
        if not path.is_file():
            parser.error(f"缺少输入证据 {key}: {relative(path)}")
    manifest = build_manifest(
        read_json(paths["scope"]),
        read_json(paths["l1"]),
        read_json(paths["l2"]),
        read_json(paths["runtime"]),
        paths,
    )
    output.parent.mkdir(parents=True, exist_ok=True)
    output.write_text(json.dumps(manifest, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    print(json.dumps({"output": relative(output), "supported": len(manifest["l1"]["supported_cases"]), "unsupported": len(manifest["l1"]["unsupported_cases"]), "l2_pairs": manifest["l2"]["pair_count"]}, ensure_ascii=False))


if __name__ == "__main__":
    main()
