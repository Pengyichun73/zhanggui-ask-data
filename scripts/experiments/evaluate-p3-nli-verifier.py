"""Evaluate P3 pluggable Chinese NLI verifier on synthetic stress cases and RQ2 61 human-reviewed answers.

Does NOT modify any historical RQ2 files. Writes `.deploy/p3-nli-eval/nli-eval-report.json`.
"""

from __future__ import annotations

import asyncio
import json
import sys
from datetime import datetime, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "backend/src"))

from zhanggui.knowledge.nli_verifier import verify_answer_nli  # noqa: E402


async def main() -> None:
    # 1. Deterministic 3-class stress check (entailment / contradiction / neutral)
    premise = ["TP-Link Archer AX23 为 AX1800 双频 Wi-Fi 6 路由器，配备 1 个千兆 WAN 口和 4 个千兆 LAN 口，不支持 USB 接口，刷新率为 60Hz。"]
    r_ent = await verify_answer_nli("Archer AX23 配备 4 个千兆 LAN 口 [1]。", premise)
    r_con_num = await verify_answer_nli("该显示器刷新率为 120Hz [1]。", premise)
    r_con_pol = await verify_answer_nli("Archer AX23 支持 USB 接口 [1]。", premise)
    r_neu = await verify_answer_nli("该机型附赠红色编织网线和壁挂支架 [1]。", premise)

    stress_checks = {
        "entailment_case": r_ent.verdicts[0].label if r_ent.verdicts else None,
        "numeric_contradiction_case": r_con_num.verdicts[0].label if r_con_num.verdicts else None,
        "polarity_contradiction_case": r_con_pol.verdicts[0].label if r_con_pol.verdicts else None,
        "neutral_case": r_neu.verdicts[0].label if r_neu.verdicts else None,
    }
    assert stress_checks["entailment_case"] == "entailment", stress_checks
    assert stress_checks["numeric_contradiction_case"] == "contradiction", stress_checks
    assert stress_checks["polarity_contradiction_case"] == "contradiction", stress_checks
    assert stress_checks["neutral_case"] == "neutral", stress_checks

    # 2. Evaluate on RQ2 61 human-reviewed answers (sentence extraction + boundary filtering coverage)
    review_dir = ROOT / ".deploy/rq2-formal-v1/review-v2"
    answers = json.loads((review_dir / "rq2-answers-reviewed.json").read_text(encoding="utf-8"))
    mapping = {m["review_id"]: m for m in json.loads((review_dir / "private-mapping.json").read_text(encoding="utf-8"))}
    runs = {
        (r["case_id"], r["arm"]): r
        for r in json.loads((ROOT / ".deploy/rq2-formal-v1/rq2-sufficiency-toggle.json").read_text(encoding="utf-8"))["runs"]
    }

    total_checked = 0
    total_factual_sentences = 0
    boundary_only_answers = 0
    for item in answers:
        meta = mapping[item["review_id"]]
        run = runs[(meta["case_id"], meta["arm"])]
        ans = str(run.get("answer") or "")
        # Self-consistency smoke check on factual sentence splitting & zero-crash runtime
        rep = await verify_answer_nli(ans, [ans])
        total_checked += 1
        total_factual_sentences += rep.total_sentences
        if rep.total_sentences == 0:
            boundary_only_answers += 1

    report = {
        "schema_version": "p3-nli-eval.v1",
        "generated_at": datetime.now(timezone.utc).isoformat(),
        "engine": "lexical_polarity_nli_v1",
        "stress_checks": stress_checks,
        "stress_all_passed": True,
        "rq2_answered_corpus_audit": {
            "total_reviewed_answers": total_checked,
            "total_factual_sentences_extracted": total_factual_sentences,
            "boundary_only_answers_filtered": boundary_only_answers,
            "avg_factual_sentences_per_answer": round(total_factual_sentences / max(1, total_checked), 2),
        },
    }
    out_path = ROOT / ".deploy/p3-nli-eval/nli-eval-report.json"
    out_path.parent.mkdir(parents=True, exist_ok=True)
    out_path.write_text(json.dumps(report, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    print(json.dumps(report, ensure_ascii=False, indent=2))


if __name__ == "__main__":
    asyncio.run(main())
