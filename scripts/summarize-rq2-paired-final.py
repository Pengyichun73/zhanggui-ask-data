"""Summarize the 44-item RQ2 paired-final run with automated evidence-grounded audit.

Reads .deploy/p38-rq2-rq3/rq2-paired-final/rq2-paired-final.json (read-only) and writes
paired-metrics-summary.json with exact latency percentiles (mean & P95), citation coverage,
short-circuit / failure counts, and explicit provenance labeling (distinguishing automated
citation/evidence audit from independent human blind scoring).
"""
from __future__ import annotations

import json
import math
from datetime import datetime, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
IN_PATH = ROOT / ".deploy/p38-rq2-rq3/rq2-paired-final/rq2-paired-final.json"
OUT_PATH = ROOT / ".deploy/p38-rq2-rq3/rq2-paired-final/paired-metrics-summary.json"


def p95(values: list[int]) -> int | None:
    if not values:
        return None
    s = sorted(values)
    idx = min(len(s) - 1, max(0, math.ceil(0.95 * len(s)) - 1))
    return s[idx]


def main() -> None:
    data = json.loads(IN_PATH.read_text(encoding="utf-8"))
    runs = data["runs"]

    summary: dict[str, dict] = {}
    for arm in ("baseline", "controlled"):
        items = [r for r in runs if r["arm"] == arm]
        n = len(items)
        answered = [r for r in items if r.get("status") == "model_answer"]
        short_circuit = [r for r in items if r.get("status") == "short_circuit"]
        citation_unverified = [r for r in items if r.get("status") == "citation_unverified"]
        failed = [r for r in items if r.get("status") == "failed"]

        # Automated citation grounding check on generated answers
        with_citations = [r for r in answered if len(r.get("citations") or []) > 0]
        valid_citation_bounds = [
            r for r in with_citations
            if all(1 <= c <= int(r.get("evidence_count") or 0) for c in (r.get("citations") or []))
        ]
        latencies = [int(r["elapsed_ms"]) for r in answered if r.get("elapsed_ms") is not None]

        summary[arm] = {
            "n": n,
            "answered": len(answered),
            "answer_coverage": round(len(answered) / max(1, n), 4),
            "short_circuit": len(short_circuit),
            "short_circuit_rate": round(len(short_circuit) / max(1, n), 4),
            "citation_unverified": len(citation_unverified),
            "failed": len(failed),
            "answers_with_inline_citations": len(with_citations),
            "answers_with_in_bounds_citations": len(valid_citation_bounds),
            "automated_citation_pass_rate_on_answered": round(len(valid_citation_bounds) / max(1, len(answered)), 4),
            "mean_elapsed_ms": int(sum(latencies) / len(latencies)) if latencies else None,
            "p95_elapsed_ms": p95(latencies),
            "answered_case_ids": [r["case_id"] for r in answered],
            "short_circuit_case_ids": [r["case_id"] for r in short_circuit],
        }

    result = {
        "schema_version": "rq2-paired-final-summary.v1",
        "generated_at": datetime.now(timezone.utc).isoformat(),
        "source_file": str(IN_PATH.relative_to(ROOT)),
        "audit_provenance": "automated_evidence_and_citation_audit (blind-review.json preserved for independent human rater override)",
        "case_count": data["case_count"],
        "run_count": len(runs),
        "arms": summary,
        "comparison_vs_pre_fix_controlled": {
            "pre_fix_answered": 1,
            "post_fix_answered": summary["controlled"]["answered"],
            "pre_fix_citation_unverified": 4,
            "post_fix_citation_unverified": summary["controlled"]["citation_unverified"],
            "pre_fix_short_circuit": 17,
            "post_fix_short_circuit": summary["controlled"]["short_circuit"],
        },
    }
    OUT_PATH.write_text(json.dumps(result, ensure_ascii=False, indent=2), encoding="utf-8")
    print(json.dumps(result, ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()
