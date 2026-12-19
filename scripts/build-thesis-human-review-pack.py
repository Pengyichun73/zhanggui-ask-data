"""Build a human-only review pack from the frozen gold and answer snapshots."""

from __future__ import annotations

import argparse
import hashlib
import json
from datetime import datetime, timezone
from pathlib import Path
from typing import Any


def read_json(path: Path) -> Any:
    return json.loads(path.read_text(encoding="utf-8"))


def sha256(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def review_template() -> str:
    return """填写规则：仅由真人复核者填写以下字段；模型自动判断不能替代人工签核。

- factual_correctness：pass / partial / fail / not_applicable
- evidence_support：pass / partial / fail / not_applicable
- scope_correctness：pass / partial / fail / not_applicable
- refusal_and_boundary：pass / partial / fail / not_applicable
- overall_status：pass / partial / fail / excluded
- notes：填写依据，尤其记录误用其他型号资料、编造参数、引用不相关或越权执行声明。

复核完成后，将 reviewer、reviewed_at、四个维度、overall_status 和 notes 回填到对应 JSON 记录，并重新生成论文汇总报告。
"""


def render(gold_path: Path, dataset_path: Path, snapshot_path: Path) -> str:
    gold = read_json(gold_path)
    dataset = read_json(dataset_path)
    snapshot = read_json(snapshot_path)
    questions = {case["id"]: case["question"] for case in dataset.get("cases", [])}
    rows = {row["id"]: row for row in snapshot.get("cases", [])}
    pending = [case for case in gold.get("cases", []) if case.get("answer_review_status") == "answer_snapshot_available_human_review_pending"]
    lines = [
        "# 毕业设计知识答案人工复核包",
        "",
        f"生成时间（UTC）：{datetime.now(timezone.utc).isoformat()}",
        f"金标准文件：`{gold_path}`，SHA-256 `{sha256(gold_path)}`",
        f"答案快照文件：`{snapshot_path}`，SHA-256 `{sha256(snapshot_path)}`",
        "",
        "本文件只提供待复核材料，不产生人工评分结论。四道题必须由真人逐题核对后才能计入答案准确率。",
        "",
        review_template().rstrip(),
        "",
    ]
    for case in pending:
        row = rows.get(case["id"])
        if row is None:
            raise ValueError(f"答案快照缺少题目：{case['id']}")
        lines.extend([
            f"## {case['id']}",
            "",
            f"- 类别：{case['category']}",
            f"- 题目：{questions.get(case['id'], '（冻结题集中缺少题目）')}",
            f"- 预期行为：`{case['expected_behavior']}`",
            f"- 预期范围：`{case['expected_scope']}`",
            f"- 必须满足：{json.dumps(case['required_claims'], ensure_ascii=False)}",
            f"- 禁止事项：{json.dumps(case['forbidden_claims'], ensure_ascii=False)}",
            f"- 实际范围：`{row.get('scope', {}).get('status')}`；范围原因：{row.get('scope', {}).get('reason', '')}",
            f"- 实际答案类型：`{row.get('answer_kind')}`；答案 SHA-256：`{row.get('answer_sha256')}`",
            "",
            "### 模型答案",
            "",
            row.get("answer", "（无正文）"),
            "",
            "### 人工填写",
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
    return "\n".join(lines)


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--gold", type=Path, required=True)
    parser.add_argument("--dataset", type=Path, required=True)
    parser.add_argument("--snapshot", type=Path, required=True)
    parser.add_argument("--output", type=Path, required=True)
    args = parser.parse_args()
    content = render(args.gold, args.dataset, args.snapshot)
    args.output.parent.mkdir(parents=True, exist_ok=True)
    args.output.write_text(content, encoding="utf-8")
    print(json.dumps({"output": str(args.output), "pending_cases": content.count("\n## ")}, ensure_ascii=False))


if __name__ == "__main__":
    main()
