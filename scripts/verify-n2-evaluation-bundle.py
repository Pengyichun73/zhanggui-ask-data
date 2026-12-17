"""校验 N2 题集、既有人工审核链和冻结范围，仅读取 JSON 与源码。"""

import argparse
import ast
import hashlib
import importlib.util
import json
from pathlib import Path


ROOT = Path(__file__).resolve().parents[1]


def read_json(path):
    return json.loads(path.read_text(encoding="utf-8"))


def verified_file(path, expected):
    actual = hashlib.sha256(path.read_bytes()).hexdigest()
    if actual != expected:
        raise ValueError(f"题源文件已变化：{path.name}")


def verify(manifest):
    suites = manifest["source_suites"]
    if len({suite["id"] for suite in suites}) != len(suites):
        raise ValueError("题源 ID 重复")
    for suite in suites:
        verified_file(ROOT / suite["path"], suite["sha256"])

    knowledge = next(suite for suite in suites if suite["id"] == "knowledge-calibration-v1")
    dataset_path = ROOT / knowledge["approved_snapshot_path"]
    reviews_path = ROOT / knowledge["approved_reviews_path"]
    verified_file(dataset_path, knowledge["approved_snapshot_sha256"])
    verified_file(reviews_path, knowledge["review_records_sha256"])
    dataset, reviews = read_json(dataset_path), read_json(reviews_path)
    spec = importlib.util.spec_from_file_location("calibration_tools", ROOT / "scripts/prepare-knowledge-calibration.py")
    calibration = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(calibration)
    summary = calibration.review_summary(dataset, reviews)
    if not summary["human_gold_ready"] or dataset["dataset_hash"] != knowledge["reported_reviewed_dataset_sha256"]:
        raise ValueError("人工审核链不属于冻结题集")
    scope = calibration.check_scope(dataset, read_json(ROOT / knowledge["scope_corpus_path"]))
    if not scope["all_passed"]:
        raise ValueError("冻结型号范围检查未全部通过")

    service = next(suite for suite in suites if suite["id"] == "service-readonly-routing-v3")
    routing_cases = read_json(ROOT / service["path"])["cases"]
    if len(routing_cases) != service["case_count"] or len({case["id"] for case in routing_cases}) != len(routing_cases):
        raise ValueError("客服题数或 ID 不匹配")
    analytics = next(suite for suite in suites if suite["id"] == "analytics-l1-fixed-v1")
    assignments = {}
    for node in ast.parse((ROOT / analytics["path"]).read_text(encoding="utf-8")).body:
        if isinstance(node, ast.Assign):
            for target in node.targets:
                if isinstance(target, ast.Name) and target.id in {"SUPPORTED_CASES", "UNSUPPORTED_CASES"}:
                    assignments[target.id] = ast.literal_eval(node.value)
    if (len(assignments["SUPPORTED_CASES"]) != analytics["case_groups"]["supported"]
            or len(assignments["UNSUPPORTED_CASES"]) != analytics["case_groups"]["unsupported_or_ambiguous"]):
        raise ValueError("问数题数不匹配")

    sources = {suite["path"]: suite for suite in suites}
    cases = manifest["synthetic_cross_capability_cases"]
    if len({case["id"] for case in cases}) != len(cases):
        raise ValueError("跨能力题目 ID 重复")
    owner_review = manifest.get("owner_review", {})
    approved_cases = set(owner_review.get("accepted_cases", []))
    if approved_cases and not all(owner_review.get(key) for key in ("reviewer", "source", "confirmed_at", "scope")):
        raise ValueError("负责人确认记录缺少来源、时间或范围")
    tagged_approved = {
        case["id"] for case in cases
        if case.get("label_state") == "human_gold_approved_by_product_owner"
    }
    if approved_cases != tagged_approved:
        raise ValueError("负责人确认案例与金标准标签不一致")
    for case in cases:
        if not all(case.get(key) for key in ("expected", "scope_fixture", "clarification", "evidence_requirement", "label_state")):
            raise ValueError("跨能力题目缺少评分边界")
        if case["label_state"] == "human_gold_approved_by_product_owner" and case["id"] not in approved_cases:
            raise ValueError("人工金标准标签缺少对应的负责人确认")
        reference = case.get("source_case_ref")
        if reference:
            source, case_id = reference.split("#", 1)
            if source not in sources or case_id not in {item["id"] for item in dataset["cases"]}:
                raise ValueError("跨能力题源引用无效")
    return {
        "version": "n2-evaluation-bundle-verification.v1",
        "bundle_sha256": calibration.digest(manifest),
        "human_review": summary,
        "scope_cases_matched": len(scope["cases"]),
        "service_cases": len(routing_cases),
        "analytics_supported_cases": len(assignments["SUPPORTED_CASES"]),
        "analytics_unsupported_cases": len(assignments["UNSUPPORTED_CASES"]),
        "cross_capability_cases": len(cases),
        "cross_capability_human_review_pending": [case["id"] for case in cases if case["label_state"] == "synthetic_requires_human_review"],
        "cross_capability_human_gold_approved": sorted(approved_cases),
        "model_requests": 0,
        "pdf_accessed": False,
        "runtime_quality_proven": False,
        "ready": False,
    }


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--manifest", type=Path, default=ROOT / "evaluation/service/n2-cross-capability-v2.json")
    parser.add_argument("--output", type=Path, required=True)
    args = parser.parse_args()
    if args.output.exists():
        parser.error("拒绝覆盖既有验收记录，请选择新的输出文件")
    report = verify(read_json(args.manifest))
    args.output.parent.mkdir(parents=True, exist_ok=True)
    args.output.write_text(json.dumps(report, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    print(json.dumps(report, ensure_ascii=False))
