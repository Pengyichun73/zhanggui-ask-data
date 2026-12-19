"""Build an offline reproducibility manifest and appendix summary."""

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


def resolve(path_value: str) -> Path:
    path = (ROOT / path_value).resolve()
    if ROOT not in path.parents and path != ROOT:
        raise ValueError(f"路径超出项目根目录：{path_value}")
    return path


def relative(path: Path) -> str:
    return path.relative_to(ROOT).as_posix()


def collect_source_hashes(manifest: dict[str, Any]) -> list[dict[str, str]]:
    result: list[dict[str, str]] = []
    seen: set[str] = set()
    for suite in manifest.get("suites", []):
        for value in [suite.get("path"), suite.get("source_path")]:
            if not value:
                continue
            path = resolve(value)
            key = relative(path)
            if key not in seen:
                result.append({"path": key, "sha256": digest(path)})
                seen.add(key)
        for item in suite.get("source_files", []):
            path = resolve(item["path"])
            key = relative(path)
            if key not in seen:
                result.append({"path": key, "sha256": digest(path)})
                seen.add(key)
    return result


def collect_evidence(report: dict[str, Any]) -> list[dict[str, Any]]:
    evidence = []
    for item in report.get("private_runtime_inputs", []):
        if item.get("status") != "available":
            raise ValueError(f"运行证据不可用：{item}")
        evidence.append({
            "suite": item.get("suite"),
            "path": item.get("path"),
            "sha256": item.get("sha256"),
        })
    return evidence


def collect_human_review(gold: dict[str, Any]) -> dict[str, Any]:
    cases = gold.get("cases", [])
    reviewed = [case for case in cases if case.get("answer_review_status") == "human_fact_review_passed"]
    excluded = [case for case in cases if case.get("answer_review_status") == "excluded_unverified_transcription"]
    supplemental = [case for case in cases if case.get("reviewer")]
    missing = []
    required = ["reviewer", "reviewed_at", "factual_correctness", "evidence_support",
                "scope_correctness", "refusal_and_boundary", "overall_status", "notes"]
    for case in supplemental:
        for field in required:
            if not str(case.get(field) or "").strip():
                missing.append(f"{case.get('id')}.{field}")
    if missing:
        raise ValueError(f"人工复核字段缺失：{', '.join(missing)}")
    return {
        "gold_status": gold.get("status"),
        "total_cases": len(cases),
        "human_fact_review_passed_cases": len(reviewed),
        "excluded_cases": len(excluded),
        "supplemental_review_cases": len(supplemental),
        "supplemental_review_complete": not missing and bool(supplemental),
        "reviewers": sorted({case["reviewer"] for case in supplemental}),
        "reviewed_at": sorted({case["reviewed_at"] for case in supplemental}),
        "supplemental_case_ids": [case["id"] for case in supplemental],
    }


def collect_generalization_review(gold: dict[str, Any]) -> dict[str, Any]:
    cases = gold.get("cases", [])
    pending = [case for case in cases if case.get("answer_review_status") == "human_review_pending"]
    reviewed = [case for case in cases if case.get("answer_review_status") != "human_review_pending"]
    return {
        "gold_status": gold.get("status"),
        "total_cases": len(cases),
        "reviewed_cases": len(reviewed),
        "pending_cases": len(pending),
        "complete": bool(cases) and not pending,
        "pending_case_ids": [case.get("id") for case in pending],
    }


def build_pack(manifest: dict[str, Any], report: dict[str, Any], runtime: dict[str, Any],
               manifest_path: Path, report_path: Path, runtime_path: Path) -> dict[str, Any]:
    suites = report.get("suite_validation", [])
    evidence = collect_evidence(report)
    if len(suites) != 7:
        raise ValueError(f"评测套件数量不是 7：{len(suites)}")
    if len(evidence) != 12:
        raise ValueError(f"运行证据数量不是 12：{len(evidence)}")
    source_hashes = collect_source_hashes(manifest)
    gold_path = resolve("evaluation/thesis/knowledge-answer-gold-v1.json")
    gold = read_json(gold_path)
    generalization_gold_path = resolve("evaluation/knowledge/generalization-v1.json")
    generalization_gold = read_json(generalization_gold_path)
    tracked_scripts = [
        "scripts/build-thesis-evaluation-report.py",
        "scripts/build-thesis-human-review-pack.py",
        "scripts/capture-knowledge-boundary-answers.py",
        "scripts/capture-thesis-runtime-context.py",
        "scripts/build-thesis-reproducibility-pack.py",
        "scripts/build-thesis-text2sql-metadata.py",
        "scripts/validate-thesis-generalization-review.py",
        "scripts/prepare-thesis-generalization.py",
        "scripts/build-thesis-generalization-review-pack.py",
        "scripts/evaluate-thesis-generalization.py",
        "scripts/evaluate-thesis-rerank-ablation.py",
        "scripts/run-thesis-evaluation-bundle.py",
    ]
    script_hashes = [{"path": value, "sha256": digest(resolve(value))} for value in tracked_scripts]
    generalization_paths = [
        "evaluation/knowledge/generalization-v1.json",
        "evaluation/thesis/generalization-evaluation-v1.json",
        "evaluation/thesis/text2sql-reproducibility-v1.json",
    ]
    generalization_hashes = [{"path": value, "sha256": digest(resolve(value))} for value in generalization_paths]
    for value in (
        ".deploy/thesis-generalization/corpus-v1.json",
        ".deploy/thesis-generalization/retrieval-ablation-v2.json",
        ".deploy/thesis-generalization/rerank-ablation-v2.json",
        ".deploy/thesis-generalization/human-review-pack.md",
        ".deploy/thesis-generalization/review-validation-v1.json",
    ):
        path = resolve(value)
        if path.is_file():
            generalization_hashes.append({"path": value, "sha256": digest(path)})
    generalization_results: dict[str, Any] = {}
    text2sql_path = resolve("evaluation/thesis/text2sql-reproducibility-v1.json")
    text2sql = read_json(text2sql_path) if text2sql_path.is_file() else None
    generalization_validation_path = resolve(".deploy/thesis-generalization/review-validation-v1.json")
    generalization_validation = read_json(generalization_validation_path) if generalization_validation_path.is_file() else None
    retrieval_path = resolve(".deploy/thesis-generalization/retrieval-ablation-v2.json")
    rerank_path = resolve(".deploy/thesis-generalization/rerank-ablation-v2.json")
    if retrieval_path.is_file():
        generalization_results["retrieval"] = read_json(retrieval_path).get("summaries", [])
    if rerank_path.is_file():
        generalization_results["rerank"] = read_json(rerank_path).get("summaries", [])
    return {
        "schema_version": "thesis-reproducibility.v1",
        "status": "captured",
        "generated_at": datetime.now(timezone.utc).isoformat(),
        "thesis_title": manifest.get("thesis_title"),
        "manifest": {"path": relative(manifest_path), "sha256": digest(manifest_path)},
        "report": {"path": relative(report_path), "sha256": digest(report_path)},
        "runtime_context": {
            "path": relative(runtime_path),
            "sha256": digest(runtime_path),
            "secrets_included": runtime.get("secrets_included", True),
        },
        "model_and_configuration": {
            "model": runtime.get("model", {}),
            "non_secret_config_sha256": runtime.get("non_secret_config_sha256"),
            "config_keys": sorted(runtime.get("non_secret_config", {}).keys()),
        },
        "containers": [
            {
                key: container.get(key)
                for key in ("name", "image", "image_id", "status", "health", "compose_service", "compose_config_hash", "image_revision")
            }
            for container in runtime.get("containers", [])
        ],
        "source_hashes": source_hashes,
        "script_hashes": script_hashes,
        "question_and_answer_hashes": {
            "knowledge_answer_gold": {"path": relative(gold_path), "sha256": digest(gold_path)},
            "runtime_evidence": evidence,
            "generalization": generalization_hashes,
        },
        "human_review": collect_human_review(gold),
        "generalization_review": collect_generalization_review(generalization_gold),
        "generalization_review_validation": generalization_validation,
        "generalization_results": generalization_results,
        "text2sql_reproducibility": text2sql,
        "validation": {
            "suite_count": len(suites),
            "suite_ids": [suite.get("id") for suite in suites],
            "runtime_evidence_count": len(evidence),
            "all_runtime_evidence_available": True,
            "report_model_calls": report.get("execution", {}).get("model_calls"),
            "report_database_writes": report.get("execution", {}).get("database_writes"),
            "report_pdf_access": report.get("execution", {}).get("pdf_access"),
        },
        "limitations": manifest.get("known_gaps", []),
    }


def render_markdown(pack: dict[str, Any]) -> str:
    review = pack["human_review"]
    validation = pack["validation"]
    model = pack["model_and_configuration"]["model"]
    text2sql = pack.get("text2sql_reproducibility") or {}
    l1 = text2sql.get("l1") or {}
    l2 = text2sql.get("l2") or {}
    supported_cases = l1.get("supported_cases") or []
    unsupported_cases = l1.get("unsupported_cases") or []
    sql_recorded_cases = sum(bool(case.get("actual_sql") and case.get("reference_sql")) for case in supported_cases)
    fallback_reason_codes = sorted({case.get("fallback_reason_code") for case in unsupported_cases if case.get("fallback_reason_code")})
    lines = [
        f"# {pack['thesis_title']}：复现证据包",
        "",
        f"生成时间（UTC）：{pack['generated_at']}",
        "",
        "## 运行身份与配置",
        "",
        f"- LLM provider：`{model.get('provider') or '未记录'}`",
        f"- LLM alias：`{model.get('llm_alias') or '未记录'}`",
        f"- Embedding：`{model.get('embedding_model') or '未记录'}`",
        f"- Reranker：`{model.get('rerank_model') or '未记录'}`",
        f"- 非敏感配置哈希：`{pack['model_and_configuration'].get('non_secret_config_sha256')}`",
        f"- 密钥是否包含：`{pack['runtime_context']['secrets_included']}`",
        "",
        "## 容器",
        "",
        "| 服务 | 镜像 | Image ID | 状态 | 健康状态 |",
        "| --- | --- | --- | --- | --- |",
    ]
    for container in pack["containers"]:
        lines.append(f"| {container.get('compose_service') or container.get('name')} | {container.get('image')} | `{container.get('image_id')}` | {container.get('status')} | {container.get('health') or '—'} |")
    lines.extend([
        "",
        "## 校验结果",
        "",
        f"- 评测套件：`{validation['suite_count']}/7`",
        f"- 运行证据：`{validation['runtime_evidence_count']}/12`，全部可用：`{validation['all_runtime_evidence_available']}`",
        f"- 汇总脚本模型调用：`{validation['report_model_calls']}`",
        f"- 汇总脚本数据库写入：`{validation['report_database_writes']}`",
        f"- 汇总脚本 PDF 访问：`{validation['report_pdf_access']}`",
        "",
        "## 人工金标准",
        "",
        f"- 总题数：`{review['total_cases']}`",
        f"- 人工事实通过：`{review['human_fact_review_passed_cases']}`",
        f"- 排除题：`{review['excluded_cases']}`",
        f"- 补充边界题复核：`{review['supplemental_review_cases']}`，完成：`{review['supplemental_review_complete']}`",
        f"- 复核人：{', '.join(review['reviewers'])}",
        f"- 复核日期：{', '.join(review['reviewed_at'])}",
        "",
        "## 独立泛化集人工金标",
        "",
        f"- 总题数：`{pack['generalization_review']['total_cases']}`",
        f"- 已复核：`{pack['generalization_review']['reviewed_cases']}`",
        f"- 待复核：`{pack['generalization_review']['pending_cases']}`",
        f"- 人工金标完成：`{pack['generalization_review']['complete']}`",
        f"- 字段校验状态：`{(pack.get('generalization_review_validation') or {}).get('status', '未生成')}`",
        "",
        "## 独立泛化集",
        "",
        "| 检索方法 | 正向题数 | 完整证据题数 | 完整证据率 |",
        "| --- | ---: | ---: | ---: |",
    ])
    for item in pack.get("generalization_results", {}).get("retrieval", []):
        lines.append(f"| {item.get('method')} | {item.get('positive_cases')} | {item.get('all_evidence_cases')} | {item.get('all_evidence_rate')} |")
    lines.extend([
        "",
        "| 重排配置 | 正向题数 | 完整证据题数 | API 时延 p50/p95（ms） |",
        "| --- | ---: | ---: | ---: |",
    ])
    for item in pack.get("generalization_results", {}).get("rerank", []):
        latency = item.get("api_latency_ms", {})
        lines.append(f"| {item.get('profile')} | {item.get('positive_cases')} | {item.get('all_evidence_cases')} | {latency.get('p50')}/{latency.get('p95')} |")
    lines.extend([
        "",
        "## Text2SQL 复现元数据",
        "",
        f"- L1：支持题 `{l1.get('supported_case_count', '—')}`，不支持题 `{l1.get('unsupported_case_count', '—')}`，结果全部通过：`{l1.get('all_passed', '—')}`。",
        f"- L1：逐题保存实际/参考 SQL 和结果快照的支持题：`{sql_recorded_cases}/{len(supported_cases) or '—'}`；不支持题回退原因代码：`{', '.join(fallback_reason_codes) or '未记录'}`。",
        f"- L2：配对 `{l2.get('pair_count', '—')}` 组，结果均正确：`{l2.get('all_pairs_correct', '—')}`；稳定提速证明：`{l2.get('stable_compact_latency_benefit_proven', '—')}`。",
        "",
        "## 证据哈希",
        "",
        f"- 评测 manifest：`{pack['manifest']['path']}` / `{pack['manifest']['sha256']}`",
        f"- 基线报告：`{pack['report']['path']}` / `{pack['report']['sha256']}`",
        f"- 运行上下文：`{pack['runtime_context']['path']}` / `{pack['runtime_context']['sha256']}`",
        "",
        "## 限制",
        "",
    ])
    lines.extend(f"- {item}" for item in pack.get("limitations", []))
    return "\n".join(lines) + "\n"


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--manifest", type=Path, default=Path("evaluation/thesis/thesis-evaluation-v1.json"))
    parser.add_argument("--report", type=Path, default=Path(".deploy/thesis-evaluation/baseline-v2.json"))
    parser.add_argument("--runtime-context", type=Path, required=True)
    parser.add_argument("--json-out", type=Path, required=True)
    parser.add_argument("--markdown-out", type=Path, required=True)
    parser.add_argument("--overwrite", action="store_true")
    args = parser.parse_args()
    paths = [args.manifest, args.report, args.runtime_context, args.json_out, args.markdown_out]
    resolved = [(ROOT / path).resolve() if not path.is_absolute() else path.resolve() for path in paths]
    manifest_path, report_path, runtime_path, json_path, markdown_path = resolved
    for output in (json_path, markdown_path):
        if output.exists() and not args.overwrite:
            parser.error(f"输出已存在：{output}；如需覆盖请传入 --overwrite")
        if ROOT not in output.parents:
            parser.error("输出必须位于项目根目录内")
    manifest = read_json(manifest_path)
    report = read_json(report_path)
    runtime = read_json(runtime_path)
    pack = build_pack(manifest, report, runtime, manifest_path, report_path, runtime_path)
    json_path.parent.mkdir(parents=True, exist_ok=True)
    markdown_path.parent.mkdir(parents=True, exist_ok=True)
    json_path.write_text(json.dumps(pack, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    markdown_path.write_text(render_markdown(pack), encoding="utf-8")
    print(json.dumps({"json": str(json_path), "markdown": str(markdown_path), "suites": 7, "runtime_evidence": 12}, ensure_ascii=False))


if __name__ == "__main__":
    main()
