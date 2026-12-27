"""Export blinded retrieval and answer reviews without changing the source reports."""
import argparse
import hashlib
import json
import random
from pathlib import Path
from uuid import uuid4


DIMENSIONS = ("factual_correctness", "evidence_support", "scope_correctness", "refusal_and_boundary")


def load_report(path):
    raw = path.read_bytes()
    report = json.loads(raw)
    if not report.get("snapshot_verified"):
        raise ValueError(f"Incomplete or changed snapshot: {path.name}")
    return report, hashlib.sha256(raw).hexdigest()


def write_json(path, value):
    with path.open("x", encoding="utf-8") as output:
        json.dump(value, output, ensure_ascii=False, indent=2)
        output.write("\n")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--retrieval", required=True, type=Path)
    parser.add_argument("--focus", type=Path, action="append", default=[])
    parser.add_argument("--output", required=True, type=Path)
    args = parser.parse_args()
    report, digest = load_report(args.retrieval)
    units = {(run["case_id"], run["arm"]) for run in report["runs"]}
    if (len(report["runs"]) != len(units) or len({case for case, _ in units}) != 60
        or units != {(case, arm) for case, _ in units for arm in "ABCDE"}):
        raise ValueError("Expected 60 complete paired retrieval cases")
    pool = report["relevance_review"]
    if not pool or len({row["review_id"] for row in pool}) != len(pool):
        raise ValueError("Missing or duplicate pool review IDs")
    relevance = [{field: row[field] for field in ("review_id", "question", "title", "page_start", "page_end", "excerpt")}
                 | {"grade": None} for row in pool]
    answers, mapping = [], []
    for path in args.focus:
        focus, focus_digest = load_report(path)
        if focus["dataset_sha256"] != report["dataset_sha256"]:
            raise ValueError("Focused run belongs to a different dataset")
        for row in focus["runs"]:
            for item in row["items"]:
                for run in item["runs"]:
                    if not run.get("answer"):
                        continue
                    review_id = uuid4().hex
                    cited = set(run["citation_numbers"])
                    answers.append({"review_id": review_id, "question": item["question"],
                                    "target_scope": {field: item[field] for field in ("sku_id", "brand", "model_code", "allowed_sources")},
                                    "expected_behavior": row["expected_behavior"], "answer_kind": run["status"], "answer": run["answer"],
                                    "citations": [dict(source, cited=source["number"] in cited) for source in item["evidence"]],
                                    "review": dict.fromkeys(DIMENSIONS), "remark": ""})
                    mapping.append({"review_id": review_id, "case_id": row["case_id"], "sku_id": item["sku_id"],
                                    "source_report_sha256": focus_digest, "repair_enabled": run["repair_enabled"],
                                    "answer_sha256": run["answer_sha256"]})
    random.SystemRandom().shuffle(relevance)
    random.SystemRandom().shuffle(answers)
    args.output.mkdir(parents=True, exist_ok=False)
    write_json(args.output / "retrieval-blind.json", relevance)
    write_json(args.output / "answers-blind.json", answers)
    write_json(args.output / "private-mapping.json", {"retrieval_report_sha256": digest, "answers": mapping})
    print(json.dumps({"retrieval_review_rows": len(relevance), "answer_review_rows": len(answers)}))


if __name__ == "__main__":
    main()
