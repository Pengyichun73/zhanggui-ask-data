"""Evaluate P1-A `partial_with_gap` sufficiency optimization on the 60 frozen RQ2 cases.

Does NOT overwrite `.deploy/rq2-formal-v1/` or any historical human-review files.
Writes independent comparison metrics to `.deploy/rq2-partial-gap-v2/ablation-summary.json`.
"""

from __future__ import annotations

import json
import sys
from collections import Counter
from dataclasses import dataclass
from datetime import datetime, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "backend/src"))

from zhanggui.knowledge.sufficiency import assess  # noqa: E402


@dataclass
class _Chunk:
    content: str
    chunk_id: str = "chk-1"
    document_id: str = "doc-1"
    revision_id: str = "rev-1"
    relation_type: str | None = None


def main() -> None:
    review_dir = ROOT / ".deploy/rq2-formal-v1/review-v2"
    mapping = json.loads((review_dir / "private-mapping.json").read_text(encoding="utf-8"))
    refusal_3way = json.loads((review_dir / "rq2-boundary-refusal-3way.json").read_text(encoding="utf-8"))
    run_report = json.loads((ROOT / ".deploy/rq2-formal-v1/rq2-sufficiency-toggle.json").read_text(encoding="utf-8"))

    m_by_id = {m["review_id"]: m for m in mapping}
    run_by_key = {(r["case_id"], r["arm"]): r for r in run_report["runs"]}
    refusal_by_cid = {
        m_by_id[item["review_id"]]["case_id"]: item
        for item in refusal_3way
        if m_by_id[item["review_id"]]["arm"] == "controlled"
    }

    old_counts = Counter()
    new_counts = Counter()
    case_transitions = []

    for cid, old_item in sorted(refusal_by_cid.items()):
        ctrl_run = run_by_key[(cid, "controlled")]
        base_run = run_by_key[(cid, "baseline")]
        old_decision = old_item["refusal_decision"]
        old_counts[old_decision] += 1

        ev_count = int(ctrl_run.get("evidence_count") or 0)
        q = ctrl_run.get("question") or ""
        # Reconstruct synthetic chunk proxy from baseline answer/citations only for cases with evidence_count > 0
        if ev_count == 0:
            chunks = []
            docs = []
        else:
            # Use baseline cited text as content proxy when testing rate/comparison regexes
            chunks = [_Chunk(content=str(base_run.get("answer") or ""))]
            docs = [{"document_id": "doc-1", "revision_id": "rev-1", "title": "manual"}]

        a_new = assess(q, chunks, docs, allow_partial_comparison=True)
        still_short_circuit = a_new.status in {"insufficient", "withheld", "conflict"}

        if not still_short_circuit:
            new_outcome = f"released:{a_new.status}"
        else:
            new_outcome = old_decision
            new_counts[old_decision] += 1

        case_transitions.append({
            "case_id": cid,
            "group": ctrl_run.get("group"),
            "old_status": ctrl_run.get("status"),
            "old_refusal_decision": old_decision,
            "new_assessment_status": a_new.status,
            "new_outcome": new_outcome,
        })

    old_sc_total = sum(old_counts.values())
    new_sc_total = sum(new_counts.values())
    summary = {
        "schema_version": "rq2-partial-gap-ablation.v1",
        "generated_at": datetime.now(timezone.utc).isoformat(),
        "before_p1a_controlled": {
            "short_circuit_total": old_sc_total,
            "appropriate": old_counts["appropriate"],
            "over_refusal": old_counts["over_refusal"],
            "appropriate_rate": round(old_counts["appropriate"] / max(1, old_sc_total), 6),
            "over_refusal_rate_on_short_circuit": round(old_counts["over_refusal"] / max(1, old_sc_total), 6),
            "over_refusal_rate_all_60": round(old_counts["over_refusal"] / 60.0, 6),
        },
        "after_p1a_controlled": {
            "short_circuit_total": new_sc_total,
            "appropriate": new_counts["appropriate"],
            "over_refusal": new_counts["over_refusal"],
            "released_to_partial_with_gap": sum(1 for c in case_transitions if c["new_outcome"].startswith("released:")),
            "appropriate_rate": round(new_counts["appropriate"] / max(1, new_sc_total), 6),
            "over_refusal_rate_on_short_circuit": round(new_counts["over_refusal"] / max(1, new_sc_total), 6),
            "over_refusal_rate_all_60": round(new_counts["over_refusal"] / 60.0, 6),
        },
        "dynamic_unanswerable_still_refused": sum(
            1 for c in case_transitions
            if c["group"] == "insufficient_evidence" and c["new_assessment_status"] == "insufficient"
        ),
        "transitions": [c for c in case_transitions if c["new_outcome"].startswith("released:")],
    }

    out_path = ROOT / ".deploy/rq2-partial-gap-v2/ablation-summary.json"
    out_path.parent.mkdir(parents=True, exist_ok=True)
    out_path.write_text(json.dumps(summary, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    print(json.dumps(summary, ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()
