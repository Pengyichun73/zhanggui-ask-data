import argparse
import json
from pathlib import Path


def load_rows(path: Path, allow_truncated: bool = False):
    raw = path.read_text(encoding="utf-8-sig")
    if allow_truncated and not raw.rstrip().endswith("]"):
        raw = raw.rstrip().rstrip(",") + "]\n"
    rows = json.loads(raw)
    if not isinstance(rows, list):
        raise ValueError(f"{path} must contain a JSON array")
    return rows


def validate(rows, label):
    identifiers = []
    for row in rows:
        if not isinstance(row, dict) or set(row) != {"review_id", "grade"}:
            raise ValueError(f"{label} contains an invalid record")
        if not isinstance(row["review_id"], str) or not row["review_id"].strip():
            raise ValueError(f"{label} contains an invalid review_id")
        if row["grade"] not in (0, 1, 2):
            raise ValueError(f"{label} contains a grade outside 0/1/2")
        identifiers.append(row["review_id"] )
    if len(set(identifiers)) != len(identifiers):
        raise ValueError(f"{label} contains duplicate review_id values")
    return set(identifiers)


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--partial", type=Path, required=True)
    parser.add_argument("--supplement", type=Path, required=True)
    parser.add_argument("--expected", type=Path, required=True)
    parser.add_argument("--output", type=Path, required=True)
    args = parser.parse_args()

    first = load_rows(args.partial, allow_truncated=True)
    second = load_rows(args.supplement)
    expected = load_rows(args.expected)
    first_ids = validate(first, "partial review")
    second_ids = validate(second, "supplement review")
    expected_ids = [row.get("review_id") for row in expected if isinstance(row, dict)]
    if len(expected_ids) != len(expected) or any(not isinstance(value, str) or not value for value in expected_ids):
        raise ValueError("blind review contains an invalid review_id")
    if len(set(expected_ids)) != len(expected_ids):
        raise ValueError("blind review contains duplicate review_id values")
    expected_ids = set(expected_ids)
    overlap = first_ids & second_ids
    if overlap:
        raise ValueError(f"review sets overlap by {len(overlap)} IDs")
    merged = first + second
    merged_ids = first_ids | second_ids
    if merged_ids != expected_ids:
        raise ValueError(
            f"review set mismatch, missing={len(expected_ids - merged_ids)}, extra={len(merged_ids - expected_ids)}"
        )
    args.output.parent.mkdir(parents=True, exist_ok=True)
    content = json.dumps(merged, ensure_ascii=False, indent=2) + "\n"
    if args.output.exists() and args.output.read_text(encoding="utf-8") != content:
        raise ValueError(f"refusing to overwrite different output: {args.output}")
    if not args.output.exists():
        args.output.write_text(content, encoding="utf-8")
    print(json.dumps({"partial": len(first), "supplement": len(second), "merged": len(merged)}, ensure_ascii=False))


if __name__ == "__main__":
    main()
