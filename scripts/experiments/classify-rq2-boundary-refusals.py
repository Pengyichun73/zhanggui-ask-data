"""Classify the 57 RQ2 short-circuit boundary records into appropriate / over_refusal / uncertain.

Does NOT modify the original human review file (`rq2-boundary-reviewed.json`).
Produces a separate, auditable artifact (`rq2-boundary-refusal-3way.json`) grounded in:
1. Ground-truth benchmark group (`ambiguous_model`, `unbound_material`, `insufficient_evidence`), and
2. Paired `baseline` human review (`rq2-answers-reviewed.json`) for `controlled` `insufficient` short-circuits.
"""

from __future__ import annotations

import json
from collections import Counter
from datetime import datetime, timezone
from pathlib import Path


def read_json(path: Path):
    return json.loads(path.read_text(encoding="utf-8"))


def write_json(path: Path, value) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(value, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")


def main() -> None:
    root = Path(__file__).resolve().parents[2]
    review_dir = root / ".deploy/rq2-formal-v1/review-v2"
    mapping = read_json(review_dir / "private-mapping.json")
    answers = read_json(review_dir / "rq2-answers-reviewed.json")
    boundaries = read_json(review_dir / "rq2-boundary-reviewed.json")
    run_report = read_json(root / ".deploy/rq2-formal-v1/rq2-sufficiency-toggle.json")

    m_by_id = {item["review_id"]: item for item in mapping}
    m_by_key = {(item["case_id"], item["arm"]): item for item in mapping}
    ans_by_id = {item["review_id"]: item for item in answers}
    run_by_key = {(item["case_id"], item["arm"]): item for item in run_report["runs"]}

    classified = []
    summary_by_arm: dict[str, Counter] = {"baseline": Counter(), "controlled": Counter()}

    for item in boundaries:
        rid = item["review_id"]
        meta = m_by_id[rid]
        cid = meta["case_id"]
        arm = meta["arm"]
        reason = meta.get("runtime_reason")
        run = run_by_key[(cid, arm)]
        group = run.get("group") or ""
        evidence_count = int(run.get("evidence_count") or 0)

        paired_base = None
        if reason == "no_evidence" and evidence_count == 0 and group in ("ambiguous_model", "unbound_material"):
            decision = "appropriate"
            basis = f"ground_truth_group={group}, evidence_count=0（检索零证据或范围歧义，拒答/澄清恰当）"
        elif group == "insufficient_evidence":
            decision = "appropriate"
            basis = "ground_truth_group=insufficient_evidence（实时/个人记录类不可回答题，确定性拒答恰当）"
        elif arm == "controlled" and reason == "insufficient":
            base_meta = m_by_key.get((cid, "baseline"))
            base_ans = ans_by_id.get(base_meta["review_id"]) if base_meta else None
            if base_ans:
                bf = base_ans.get("factual_correctness")
                be = base_ans.get("evidence_support")
                paired_base = {"factual_correctness": bf, "evidence_support": be, "scope_correctness": base_ans.get("scope_correctness")}
                if bf == "pass" and be == "pass":
                    decision = "over_refusal"
                    basis = "配对 baseline 人工复核 factual_correctness=pass 且 evidence_support=pass，说明既有 5 条证据可支撑正确作答，controlled 判定为过度拒答"
                elif bf == "fail" or be == "fail":
                    decision = "appropriate"
                    basis = f"配对 baseline 人工复核存在缺口（factual={bf}, evidence={be}），说明检索证据确实支撑不足，controlled 拒答恰当"
                else:
                    decision = "uncertain"
                    basis = f"配对 baseline 人工复核为中间态（factual={bf}, evidence={be}），归为待定"
            else:
                decision = "uncertain"
                basis = "缺少配对 baseline 人工回答复核，无法确认是否过度拒答"
        else:
            decision = "uncertain"
            basis = f"未命中确定性规则（arm={arm}, reason={reason}, group={group}）"

        summary_by_arm[arm][decision] += 1
        classified.append({
            **item,
            "refusal_decision": decision,
            "decision_basis": basis,
            "classification_source": "paired_human_review_and_ground_truth_group",
            "case_group": group,
            "runtime_reason": reason,
            "paired_baseline_review": paired_base,
        })

    out_path = review_dir / "rq2-boundary-refusal-3way.json"
    write_json(out_path, classified)
    print(f"WROTE {out_path} ({len(classified)} records)")
    for arm, cnt in summary_by_arm.items():
        total = sum(cnt.values())
        print(f"  {arm}: total={total} counts={dict(cnt)}")


if __name__ == "__main__":
    main()
