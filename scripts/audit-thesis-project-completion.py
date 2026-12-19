"""Audit the project-completion evidence without running model calls or tests."""

from __future__ import annotations

import argparse
import json
from datetime import datetime, timezone
from pathlib import Path
from typing import Any


ROOT = Path(__file__).resolve().parents[1]


def read_json(path: str) -> Any:
    return json.loads((ROOT / path).read_text(encoding="utf-8"))


def exists(path: str) -> bool:
    return (ROOT / path).is_file()


def requirement(requirement_id: str, achieved: bool, evidence: list[str], note: str) -> dict[str, Any]:
    return {
        "id": requirement_id,
        "achieved": achieved,
        "evidence": evidence,
        "note": note,
    }


def audit() -> dict[str, Any]:
    pack = read_json(".deploy/thesis-evaluation/reproducibility-v1.json")
    generalization = read_json("evaluation/knowledge/generalization-v1.json")
    corpus = read_json(".deploy/thesis-generalization/corpus-v1.json")
    retrieval = read_json(".deploy/thesis-generalization/retrieval-ablation-v2.json")
    rerank = read_json(".deploy/thesis-generalization/rerank-ablation-v2.json")
    review_validation = read_json(".deploy/thesis-generalization/review-validation-v1.json")
    baseline = read_json(".deploy/thesis-evaluation/baseline-v2.json")
    text2sql = pack.get("text2sql_reproducibility") or {}
    suite_ids = set(pack.get("validation", {}).get("suite_ids", []))
    retrieval_methods = {item.get("method") for item in retrieval.get("summaries", [])}
    rerank_profiles = {item.get("profile") for item in rerank.get("summaries", [])}
    positive_categories = {case.get("category") for case in generalization.get("cases", [])}
    boundary_categories = {"cross_model_boundary", "missing_interface_scope"}
    sql_cases = text2sql.get("l1", {}).get("supported_cases", [])
    fallback_cases = text2sql.get("l1", {}).get("unsupported_cases", [])
    scope_mismatches = sum(item.get("scope_mismatch_cases", 0) for item in rerank.get("summaries", []))

    requirements = [
        requirement(
            "p0-reproducibility-pack",
            exists(".deploy/thesis-evaluation/reproducibility-v1.json")
            and exists(".deploy/thesis-evaluation/reproducibility-v1.md")
            and bool(pack.get("model_and_configuration", {}).get("non_secret_config_sha256"))
            and bool(pack.get("containers"))
            and bool(pack.get("question_and_answer_hashes"))
            and bool(pack.get("human_review")),
            [".deploy/thesis-evaluation/reproducibility-v1.json", ".deploy/thesis-evaluation/reproducibility-v1.md"],
            "复现 JSON/Markdown、配置哈希、容器、题集/答案哈希和人工复核摘要均存在。",
        ),
        requirement(
            "p0-suite-and-runtime-evidence",
            pack.get("validation", {}).get("suite_count") == 7
            and pack.get("validation", {}).get("runtime_evidence_count") == 12
            and pack.get("validation", {}).get("all_runtime_evidence_available") is True,
            [".deploy/thesis-evaluation/reproducibility-v1.json", ".deploy/thesis-evaluation/baseline-v2.json"],
            "当前汇总为 7 个套件、12 份可用运行证据。",
        ),
        requirement(
            "p1-independent-generalization-data",
            len(corpus.get("source_documents", [])) >= 2
            and len(generalization.get("cases", [])) in range(12, 17)
            and len(corpus.get("chunks", [])) > 0
            and generalization.get("dataset_split") == "independent_evaluation"
            and bool(positive_categories & boundary_categories),
            ["evaluation/knowledge/generalization-v1.json", ".deploy/thesis-generalization/corpus-v1.json"],
            "已建立独立手册、12–16 道题和页面级语料；人工评分单独审计。",
        ),
        requirement(
            "p1-retrieval-ablation",
            retrieval_methods == {"dense", "bm25", "hybrid"}
            and all(item.get("positive_cases") == 13 for item in retrieval.get("summaries", [])),
            [".deploy/thesis-generalization/retrieval-ablation-v2.json"],
            "Dense、BM25、Hybrid 使用同一独立题集完成对比。",
        ),
        requirement(
            "p1-rerank-ablation",
            rerank_profiles == {"no_rerank", "rerank_budget_4", "rerank_budget_8", "rerank_current_20"}
            and scope_mismatches == 0,
            [".deploy/thesis-generalization/rerank-ablation-v2.json"],
            "四种固定候选/预算配置均有结果，范围错配合计为 0。",
        ),
        requirement(
            "p1-text2sql-metadata",
            text2sql.get("status") == "captured"
            and len(sql_cases) == 8
            and all(case.get("actual_sql") and case.get("reference_sql") and case.get("actual_result_snapshot") is not None and case.get("reference_result_snapshot") is not None for case in sql_cases)
            and len(fallback_cases) == 6
            and all(case.get("fallback_reason_code") for case in fallback_cases),
            ["evaluation/thesis/text2sql-reproducibility-v1.json", ".deploy/analytics-l1-enable-20261219/report.json"],
            "Text2SQL 模型身份、Schema、SQL、结果快照和回退类别均已记录。",
        ),
        requirement(
            "p1-unified-entry-and-mcp-separation",
            exists("scripts/run-thesis-evaluation-bundle.py")
            and len(baseline.get("suite_validation", [])) == 7
            and "mcp-readonly-contract-v1" in suite_ids
            and len([item for item in baseline.get("private_runtime_inputs", []) if item.get("suite") == "mcp-readonly-contract-v1"]) >= 3,
            ["scripts/run-thesis-evaluation-bundle.py", ".deploy/thesis-evaluation/baseline-v2.json"],
            "统一入口存在，MCP 契约、本机运行和公网运行仍按独立证据统计。",
        ),
        requirement(
            "human-review-gate",
            review_validation.get("complete") is True,
            [".deploy/thesis-generalization/review-validation-v1.json", "evaluation/knowledge/generalization-v1.json"],
            "独立泛化题必须完成真人评分后才能关闭最终门槛。",
        ),
    ]
    return {
        "schema_version": "thesis-project-completion-audit.v1",
        "generated_at": datetime.now(timezone.utc).isoformat(),
        "requirements": requirements,
        "complete": all(item["achieved"] for item in requirements),
        "blocking_requirements": [item["id"] for item in requirements if not item["achieved"]],
    }


def render_markdown(report: dict[str, Any]) -> str:
    lines = [
        "# 项目补全审计",
        "",
        f"生成时间（UTC）：{report['generated_at']}",
        f"完成状态：`{report['complete']}`",
        "",
        "| 要求 | 状态 | 证据 | 说明 |",
        "| --- | --- | --- | --- |",
    ]
    for item in report["requirements"]:
        lines.append(f"| {item['id']} | {'通过' if item['achieved'] else '未完成'} | {', '.join(item['evidence'])} | {item['note']} |")
    return "\n".join(lines) + "\n"


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--json-out", type=Path, required=True)
    parser.add_argument("--markdown-out", type=Path, required=True)
    args = parser.parse_args()
    json_out = (ROOT / args.json_out).resolve() if not args.json_out.is_absolute() else args.json_out.resolve()
    markdown_out = (ROOT / args.markdown_out).resolve() if not args.markdown_out.is_absolute() else args.markdown_out.resolve()
    for path in (json_out, markdown_out):
        if ROOT not in path.parents:
            parser.error("输出必须位于项目根目录内")
    report = audit()
    json_out.parent.mkdir(parents=True, exist_ok=True)
    markdown_out.parent.mkdir(parents=True, exist_ok=True)
    json_out.write_text(json.dumps(report, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    markdown_out.write_text(render_markdown(report), encoding="utf-8")
    print(json.dumps({"json": str(json_out), "markdown": str(markdown_out), "complete": report["complete"], "blocking": report["blocking_requirements"]}, ensure_ascii=False))


if __name__ == "__main__":
    main()
