"""Validate human review fields for the independent generalization set."""

from __future__ import annotations

import argparse
import json
from datetime import datetime, timezone
from pathlib import Path
from typing import Any


ROOT = Path(__file__).resolve().parents[1]
REVIEW_FIELDS = (
    "reviewer",
    "reviewed_at",
    "factual_correctness",
    "evidence_support",
    "scope_correctness",
    "refusal_and_boundary",
    "overall_status",
    "notes",
)
DIMENSION_FIELDS = REVIEW_FIELDS[2:6]
DIMENSION_VALUES = {"pass", "partial", "fail", "not_applicable"}
OVERALL_VALUES = {"pass", "partial", "fail", "excluded"}


def read_json(path: Path) -> Any:
    return json.loads(path.read_text(encoding="utf-8"))


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--dataset", type=Path, default=Path("evaluation/knowledge/generalization-v1.json"))
    parser.add_argument("--output", type=Path, required=True)
    parser.add_argument("--require-complete", action="store_true")
    args = parser.parse_args()
    dataset_path = (ROOT / args.dataset).resolve() if not args.dataset.is_absolute() else args.dataset.resolve()
    output = (ROOT / args.output).resolve() if not args.output.is_absolute() else args.output.resolve()
    if ROOT not in output.parents:
        parser.error("输出必须位于项目根目录内")
    dataset = read_json(dataset_path)
    pending: list[str] = []
    invalid: list[dict[str, Any]] = []
    for case in dataset.get("cases", []):
        case_id = case.get("id")
        status = case.get("answer_review_status")
        if status in {None, "human_review_pending"}:
            pending.append(case_id)
            continue
        missing = [field for field in REVIEW_FIELDS if not str(case.get(field) or "").strip()]
        invalid_values = {
            field: case.get(field)
            for field in DIMENSION_FIELDS
            if case.get(field) not in DIMENSION_VALUES
        }
        if case.get("overall_status") not in OVERALL_VALUES:
            invalid_values["overall_status"] = case.get("overall_status")
        if missing or invalid_values:
            invalid.append({"case_id": case_id, "missing": missing, "invalid_values": invalid_values})

    result = {
        "schema_version": "thesis-generalization-human-review-validation.v1",
        "generated_at": datetime.now(timezone.utc).isoformat(),
        "dataset": str(dataset_path.relative_to(ROOT).as_posix()),
        "total_cases": len(dataset.get("cases", [])),
        "reviewed_cases": len(dataset.get("cases", [])) - len(pending),
        "pending_cases": len(pending),
        "invalid_cases": len(invalid),
        "pending_case_ids": pending,
        "invalid_case_details": invalid,
        "complete": not pending and not invalid and bool(dataset.get("cases")),
        "status": "complete" if not pending and not invalid and dataset.get("cases") else "pending" if not invalid else "invalid",
    }
    output.parent.mkdir(parents=True, exist_ok=True)
    output.write_text(json.dumps(result, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    print(json.dumps({"output": str(output), "status": result["status"], "pending": len(pending), "invalid": len(invalid)}, ensure_ascii=False))
    if invalid or (args.require_complete and pending):
        raise SystemExit(2)


if __name__ == "__main__":
    main()
