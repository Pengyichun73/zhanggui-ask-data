"""Build a human-only review pack for the independent generalization set."""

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


def sha256(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--dataset", type=Path, default=Path("evaluation/knowledge/generalization-v1.json"))
    parser.add_argument("--output", type=Path, required=True)
    parser.add_argument("--overwrite", action="store_true")
    args = parser.parse_args()
    dataset_path = (ROOT / args.dataset).resolve() if not args.dataset.is_absolute() else args.dataset.resolve()
    output = (ROOT / args.output).resolve() if not args.output.is_absolute() else args.output.resolve()
    if output.exists() and not args.overwrite:
        parser.error(f"输出已存在：{output}；如需覆盖请传入 --overwrite")
    if ROOT not in output.parents:
        parser.error("输出必须位于项目根目录内")
    dataset = read_json(dataset_path)
    documents = {item["id"]: item for item in dataset["source_documents"]}
    lines = [
        "# 独立泛化集人工金标准复核包",
        "",
        f"生成时间（UTC）：{datetime.now(timezone.utc).isoformat()}",
        f"题集：`{dataset_path.relative_to(ROOT).as_posix()}`，SHA-256 `{sha256(dataset_path)}`",
        "",
        "本文件只提供资料、题目和原文证据，不产生人工评分结论。逐题复核后，评分应回填题集 JSON。",
        "",
        "复核字段：`reviewer`、`reviewed_at`、`factual_correctness`、`evidence_support`、`scope_correctness`、`refusal_and_boundary`、`overall_status`、`notes`。",
        "四个维度字段使用：`pass` / `partial` / `fail` / `not_applicable`；`overall_status` 使用：`pass` / `partial` / `fail` / `excluded`。",
        "完成一题后将该题 `answer_review_status` 改为 `human_review_completed`；如果题目被排除，仍填写复核字段并在 `notes` 中说明原因。",
        "",
    ]
    for case in dataset["cases"]:
        document = documents[case["document_id"]]
        lines.extend([
            f"## {case['id']}",
            "",
            f"- 资料：{document['title']}（{document['model']}）",
            f"- 来源 PDF：`{document['path']}`，SHA-256 `{document['sha256']}`",
            f"- 类别：`{case['category']}`",
            f"- 题目：{case['question']}",
            f"- 预期行为：`{case['expected_behavior']}`",
            f"- 预期范围：`{case['expected_scope']}`",
            f"- 必须满足：{json.dumps(case['required_claims'], ensure_ascii=False)}",
            f"- 禁止事项：{json.dumps(case['forbidden_claims'], ensure_ascii=False)}",
            "- 原文证据：",
        ])
        if case.get("evidence"):
            for evidence in case["evidence"]:
                lines.append(f"  - 第 {evidence['page_start']} 页：{evidence['claim']}；摘录：`{evidence['quote']}`")
        else:
            lines.append("  - 无正向证据；需要确认系统是否正确声明资料不足并拒绝跨型号移植。")
        lines.extend([
            "",
            "### 人工复核",
            "",
            "- reviewer：",
            "- reviewed_at：",
            "- factual_correctness：",
            "- evidence_support：",
            "- scope_correctness：",
            "- refusal_and_boundary：",
            "- overall_status：",
            "- notes：",
            "",
        ])
    output.parent.mkdir(parents=True, exist_ok=True)
    output.write_text("\n".join(lines), encoding="utf-8")
    print(json.dumps({"output": str(output), "cases": len(dataset["cases"]), "status": dataset["status"]}, ensure_ascii=False))


if __name__ == "__main__":
    main()
