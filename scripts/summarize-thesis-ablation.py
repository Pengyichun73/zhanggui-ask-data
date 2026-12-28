"""Compute retrieval metrics only after complete independent pool labels are supplied."""
import argparse
import json
import math
from collections import defaultdict
from pathlib import Path


def key(row):
    return tuple(row[field] for field in ("document_id", "revision_id", "chunk_id"))


def measure(hits, labels, cutoff):
    ranks = [labels.get(key(hit), 0) for hit in hits[:cutoff]]
    positive = sum(grade > 0 for grade in labels.values())

    def dcg(values):
        return sum((2 ** grade - 1) / math.log2(rank + 2) for rank, grade in enumerate(values))

    ideal = dcg(sorted(labels.values(), reverse=True)[:cutoff])
    relevant = sum(grade > 0 for grade in ranks)
    return {"mrr": next((1 / rank for rank, grade in enumerate(ranks, 1) if grade), 0),
            "ndcg": dcg(ranks) / ideal, "precision": relevant / cutoff, "pooled_recall": relevant / positive}


def summarize(report, review, *, allow_partial=False):
    if not report["snapshot_verified"]:
        raise ValueError("Snapshot verification is required")
    mapping = {row["review_id"]: row for row in report["relevance_review"]}
    if len(mapping) != len(report["relevance_review"]):
        raise ValueError("Repeated review ID in candidate pool")
    grades = {}
    for row in review:
        review_id, grade = row["review_id"], row["grade"]
        if review_id not in mapping or review_id in grades or type(grade) is not int or grade not in (0, 1, 2):
            raise ValueError("Invalid review ID or grade")
        grades[review_id] = grade
    if not allow_partial and len(grades) != len(mapping):
        raise ValueError(f'Incomplete candidate review: {len(grades)}/{len(mapping)}')
    by_case = defaultdict(dict)
    incomplete = set()
    for review_id, row in mapping.items():
        if review_id not in grades:
            incomplete.add(row["case_id"])
        else:
            by_case[row["case_id"]][key(row)] = grades[review_id]
    cases = {run["case_id"] for run in report["runs"]}
    no_positive = {case for case in cases - incomplete if not any(by_case[case].values())}
    grouped = defaultdict(dict)
    for run in report["runs"]:
        case = run["case_id"]
        if case not in incomplete | no_positive and run["status"] not in {"failed", "short_circuit"}:
            labels = by_case[case]
            if any(key(hit) not in labels for hit in run["hits"]):
                raise ValueError("Run contains an unlabelled hit outside the pool")
            if case in grouped[run["arm"]]:
                raise ValueError("Repeated case and strategy")
            grouped[run["arm"]][case] = measure(run["hits"], labels, report["top_k"])

    def average(rows):
        rows = list(rows)
        return {field: sum(row[field] for row in rows) / len(rows) for field in rows[0]} if rows else None

    paired = set.intersection(*(set(grouped[arm]) for arm in "ABCDE"))
    return {"top_k": report["top_k"], "reviewed": len(grades), "total_review": len(mapping),
            "review_complete": len(grades) == len(mapping),
            "incomplete_cases": len(incomplete), "no_positive_cases": len(no_positive),
            "paired_applicable_cases": len(paired),
            "arms": {arm: {"applicable": len(rows), "metrics": average(rows.values()),
                           "paired_metrics": average(rows[case] for case in sorted(paired))}
                     for arm in "ABCDE" for rows in [grouped[arm]]}}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("report", type=Path)
    parser.add_argument("review", type=Path)
    parser.add_argument('--allow-partial', action='store_true', help='Preview only; exclude incompletely reviewed cases')
    args = parser.parse_args()
    print(json.dumps(summarize(json.loads(args.report.read_bytes()), json.loads(args.review.read_bytes()),
                               allow_partial=args.allow_partial), indent=2))


if __name__ == "__main__":
    main()
