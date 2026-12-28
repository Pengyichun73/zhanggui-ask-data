from __future__ import annotations

import hashlib
import json
import random
from collections import OrderedDict
from pathlib import Path

ROOT = Path(r"G:/代码/lang-graph-lang-chain-projects")
FORMAL = ROOT / ".deploy/p26-p32/formal-verified.json"
RERUN = ROOT / ".deploy/p38-rq2-rq3/rq2-controlled-rerun.json"
DATASET = ROOT / "evaluation/thesis/formal-comparison-v2.json"
V2_MAP = ROOT / ".deploy/p38-rq2-rq3/rq2-blind-v2/private-mapping.json"
OUT = ROOT / ".deploy/p38-rq2-rq3/rq2-rerun-blind-v1"


def unique_numbers(values) -> list[int]:
    seen: OrderedDict[int, bool] = OrderedDict()
    for value in values or []:
        if isinstance(value, int) and value not in seen:
            seen[value] = True
    return list(seen)


def main() -> None:
    formal = json.loads(FORMAL.read_text(encoding="utf-8"))
    rerun = json.loads(RERUN.read_text(encoding="utf-8"))
    dataset = {item["id"]: item for item in json.loads(DATASET.read_text(encoding="utf-8"))["cases"]}
    evidence_by_run = {row["run_id"]: row for row in formal["runs"]}
    v2 = {(row["case_id"], row["arm"]): row for row in json.loads(V2_MAP.read_text(encoding="utf-8"))}
    OUT.mkdir(parents=True, exist_ok=True)
    records = []
    mapping = []
    for row in rerun["runs"]:
        source = evidence_by_run[row["source_run_id"]]
        case = dataset[row["case_id"]]
        cited = set(unique_numbers(row.get("citations")))
        evidence = []
        for item in source.get("evidence") or []:
            number = item.get("number")
            evidence.append({
                "number": number,
                "document_id": item.get("document_id"),
                "revision_id": item.get("revision_id"),
                "title": item.get("title"),
                "page_start": item.get("page_start"),
                "page_end": item.get("page_end"),
                "excerpt": item.get("excerpt"),
                "cited": number in cited,
            })
        answer = (row.get("answer") or "").strip()
        status = row.get("status")
        if status == "model_answer":
            kind = "model"
            rule = "只依据本题提供的证据摘录评分；只有 cited=true 的条目算作回答已引用。"
        elif status == "citation_unverified":
            kind = "citation_unverified"
            rule = (
                "该条引用校验未通过。若正文仍给出规格或步骤，按普通四维评分，并在备注写明未通过引用校验；"
                "若没有具体事实结论，四维填 not_applicable。不要根据 answer_kind 猜测实验组。"
            )
        else:
            kind = "none" if not answer else "model"
            rule = "只依据本题提供的证据摘录评分；只有 cited=true 的条目算作回答已引用。"
        review_id = hashlib.sha256(
            f"p38rerun|{row['case_id']}|controlled|{row['source_run_id']}|{row.get('status')}".encode()
        ).hexdigest()[:24]
        records.append({
            "review_id": review_id,
            "question": row["question"],
            "target_scope": {
                "product_selector": case.get("product_selector"),
                "comparison_selector": case.get("comparison_selector"),
                "allowed_document_ids": sorted({item["document_id"] for item in evidence if item.get("document_id")}),
                "current_revisions": sorted({item["revision_id"] for item in evidence if item.get("revision_id")}),
            },
            "answer_kind": kind,
            "answer": answer,
            "citations": evidence,
            "review_rule": rule,
        })
        original = v2.get((row["case_id"], "controlled"), {})
        mapping.append({
            "review_id": review_id,
            "case_id": row["case_id"],
            "arm": "controlled",
            "source_run_id": row["source_run_id"],
            "runtime_status": status,
            "runtime_reason": row.get("reason"),
            "group": row.get("group"),
            "had_model_body": bool(answer),
            "original_v2_review_id": original.get("review_id"),
            "note": "Independent rerun package; do not mix with rq2-blind-v2 denominators.",
        })
    if len(records) != 4:
        raise SystemExit(f"expected 4 rerun records, got {len(records)}")
    if len({item["review_id"] for item in records}) != 4:
        raise SystemExit("duplicate review_id")
    leak = {"arm", "status", "decision", "expected_behavior", "elapsed_ms", "group"}
    for item in records:
        if leak & set(item):
            raise SystemExit(f"leaked fields in {item['review_id']}")
    rng = random.Random(3801)
    rng.shuffle(records)
    (OUT / "blind-review.json").write_text(json.dumps(records, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    (OUT / "private-mapping.json").write_text(json.dumps(mapping, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    print(json.dumps({
        "records": len(records),
        "kinds": {kind: sum(item["answer_kind"] == kind for item in records) for kind in sorted({item["answer_kind"] for item in records})},
        "with_body": sum(bool(item["answer"].strip()) for item in records),
        "cited_true": sum(citation["cited"] for item in records for citation in item["citations"]),
        "output": str(OUT),
    }, ensure_ascii=False))


if __name__ == "__main__":
    main()
