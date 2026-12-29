"""P36 Independent Adaptive Hybrid Retrieval Ablation & Calibration Report.

Compares fixed-weight RRF (dense=1.0, sparse=1.0, k=60) vs P36 adaptive-weight RRF
(classify_retrieval_query -> exact_spec / scenario_natural / balanced) on the exact
P32 722-label judged pool (21 comparable cases, 39 no-positive cases reported separately),
without modifying any historical P32 files.
"""
from __future__ import annotations

import json
import math
import sys
from collections import Counter, defaultdict
from datetime import datetime, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "backend" / "src"))

from zhanggui.knowledge.repository import KnowledgeChunk
from zhanggui.knowledge.retrieval import (
    classify_retrieval_query,
    fuse_candidate_union,
    lexical_rank,
)


def hit_key(row: dict) -> tuple[str, str, str]:
    return (row.get("document_id") or "", row.get("revision_id") or "", row.get("chunk_id") or "")


def chunk_from_hit(row: dict) -> KnowledgeChunk:
    return KnowledgeChunk(
        chunk_id=row.get("chunk_id") or "",
        content=row.get("excerpt") or row.get("content") or "",
        title=row.get("title") or "",
        parent_title=row.get("parent_title") or "",
        item_name=row.get("item_name") or "",
        score=float(row.get("score") or 0.0),
        document_id=row.get("document_id") or "",
        page_start=row.get("page_start"),
        page_end=row.get("page_end"),
        revision_id=row.get("revision_id") or "",
    )


def measure(chunks: list[KnowledgeChunk], labels: dict[tuple[str, str, str], int], cutoff: int) -> dict[str, float]:
    ranks = [labels.get((c.document_id, c.revision_id, c.chunk_id), 0) for c in chunks[:cutoff]]
    positive = sum(grade > 0 for grade in labels.values())

    def dcg(values: list[int]) -> float:
        return sum((2 ** grade - 1) / math.log2(rank + 2) for rank, grade in enumerate(values))

    ideal = dcg(sorted(labels.values(), reverse=True)[:cutoff])
    relevant = sum(grade > 0 for grade in ranks)
    return {
        "mrr": next((1.0 / rank for rank, grade in enumerate(ranks, 1) if grade > 0), 0.0),
        "ndcg": (dcg(ranks) / ideal) if ideal > 0 else 0.0,
        "precision": relevant / cutoff,
        "pooled_recall": (relevant / positive) if positive > 0 else 0.0,
    }


def main() -> None:
    ablation = json.loads((ROOT / ".deploy/p26-p32/ablation.json").read_text(encoding="utf-8"))
    review = json.loads((ROOT / ".deploy/p26-p32/retrieval-reviewed-complete.json").read_text(encoding="utf-8"))
    formal = json.loads((ROOT / ".deploy/p26-p32/formal-verified.json").read_text(encoding="utf-8"))

    # Map case_id -> question text
    questions = {r["case_id"]: r["question"] for r in formal.get("runs", []) if r.get("question")}
    mapping = {row["review_id"]: row for row in ablation["relevance_review"]}
    grades = {row["review_id"]: row["grade"] for row in review}

    by_case_labels: dict[str, dict[tuple[str, str, str], int]] = defaultdict(dict)
    for rid, row in mapping.items():
        if rid in grades:
            by_case_labels[row["case_id"]][hit_key(row)] = grades[rid]

    all_cases = sorted({r["case_id"] for r in ablation["runs"]})
    no_positive = {c for c in all_cases if not any(by_case_labels[c].values())}

    # Gather Arm C (scoped dense) and Arm D (scoped hybrid) hits per case
    runs_by_arm: dict[str, dict[str, dict]] = defaultdict(dict)
    for run in ablation["runs"]:
        runs_by_arm[run["arm"]][run["case_id"]] = run

    cutoff = int(ablation.get("top_k") or 5)
    strategy_counts: Counter[str] = Counter()
    metrics_fixed: dict[str, dict[str, float]] = {}
    metrics_adaptive: dict[str, dict[str, float]] = {}
    metrics_dense_c: dict[str, dict[str, float]] = {}
    metrics_arm_e: dict[str, dict[str, float]] = {}
    by_strategy_adaptive: dict[str, list[dict[str, float]]] = defaultdict(list)
    by_strategy_fixed: dict[str, list[dict[str, float]]] = defaultdict(list)
    per_case_details: list[dict] = []

    for cid in all_cases:
        q = questions.get(cid, "")
        profile = classify_retrieval_query(q, base_rrf_k=60, base_sparse_weight=1.0)
        strategy_counts[profile.strategy] += 1
        if cid in no_positive:
            continue
        run_c = runs_by_arm["C"].get(cid)
        run_d = runs_by_arm["D"].get(cid)
        run_e = runs_by_arm["E"].get(cid)
        if not run_c or not run_d or run_c["status"] in {"failed", "short_circuit"} or run_d["status"] in {"failed", "short_circuit"}:
            continue

        labels = by_case_labels[cid]
        # Build dense + candidate pool from scoped runs C & D (strictly within published scope!)
        dense_chunks = [chunk_from_hit(h) for h in run_c.get("hits", [])]
        pool_chunks_map = {}
        for h in (*run_c.get("hits", []), *run_d.get("hits", [])):
            k = hit_key(h)
            if k not in pool_chunks_map:
                pool_chunks_map[k] = chunk_from_hit(h)
        pool_chunks = list(pool_chunks_map.values())
        sparse_chunks = lexical_rank(q, pool_chunks)

        fixed_fused = fuse_candidate_union(
            dense_chunks,
            sparse_chunks,
            limit=max(cutoff, len(pool_chunks)),
            max_sparse_additions=8,
            rrf_k=60,
            sparse_weight=1.0,
            dense_weight=1.0,
        )
        adaptive_fused = fuse_candidate_union(
            dense_chunks,
            sparse_chunks,
            limit=max(cutoff, len(pool_chunks)),
            max_sparse_additions=8,
            rrf_k=profile.rrf_k,
            sparse_weight=profile.sparse_weight,
            dense_weight=profile.dense_weight,
        )

        m_c = measure(dense_chunks, labels, cutoff)
        m_fix = measure(fixed_fused, labels, cutoff)
        m_adp = measure(adaptive_fused, labels, cutoff)
        metrics_dense_c[cid] = m_c
        metrics_fixed[cid] = m_fix
        metrics_adaptive[cid] = m_adp
        by_strategy_fixed[profile.strategy].append(m_fix)
        by_strategy_adaptive[profile.strategy].append(m_adp)
        if run_e and run_e["status"] not in {"failed", "short_circuit"}:
            metrics_arm_e[cid] = measure([chunk_from_hit(h) for h in run_e.get("hits", [])], labels, cutoff)

        per_case_details.append({
            "case_id": cid,
            "strategy": profile.strategy,
            "weights": {"dense": profile.dense_weight, "sparse": profile.sparse_weight, "rrf_k": profile.rrf_k},
            "fixed_ndcg": round(m_fix["ndcg"], 4),
            "adaptive_ndcg": round(m_adp["ndcg"], 4),
            "delta_ndcg": round(m_adp["ndcg"] - m_fix["ndcg"], 4),
        })

    def avg(rows: list[dict[str, float]]) -> dict[str, float] | None:
        if not rows:
            return None
        keys = rows[0].keys()
        return {k: round(sum(r[k] for r in rows) / len(rows), 4) for k in keys}

    out_dir = ROOT / ".deploy/p36-adaptive-hybrid"
    out_dir.mkdir(parents=True, exist_ok=True)
    report = {
        "schema_version": "p36-adaptive-ablation.v1",
        "generated_at": datetime.now(timezone.utc).isoformat(),
        "total_cases": len(all_cases),
        "no_positive_cases_excluded_from_denominator": len(no_positive),
        "comparable_cases": len(metrics_adaptive),
        "cutoff": cutoff,
        "strategy_distribution_all_60": dict(strategy_counts),
        "overall_metrics": {
            "scoped_dense_baseline_C": avg(list(metrics_dense_c.values())),
            "fixed_weight_hybrid_rrf": avg(list(metrics_fixed.values())),
            "p36_adaptive_hybrid_rrf": avg(list(metrics_adaptive.values())),
            "reference_arm_E_with_reranker": avg(list(metrics_arm_e.values())),
        },
        "by_strategy": {
            strat: {
                "n": len(by_strategy_adaptive[strat]),
                "fixed": avg(by_strategy_fixed[strat]),
                "adaptive": avg(by_strategy_adaptive[strat]),
            }
            for strat in sorted(by_strategy_adaptive)
        },
        "per_case": per_case_details,
    }
    out_path = out_dir / "adaptive-ablation-report.json"
    out_path.write_text(json.dumps(report, ensure_ascii=False, indent=2), encoding="utf-8")
    print(json.dumps({
        "comparable_cases": report["comparable_cases"],
        "strategy_distribution_all_60": report["strategy_distribution_all_60"],
        "overall_metrics": report["overall_metrics"],
        "by_strategy": report["by_strategy"],
    }, ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()
