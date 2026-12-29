from __future__ import annotations

import argparse
import hashlib
import json
import random
from collections import OrderedDict
from pathlib import Path


def unique_numbers(values: list[object] | None) -> list[int]:
    seen = OrderedDict()
    for value in values or []:
        if isinstance(value, int) and value not in seen:
            seen[value] = True
    return list(seen)


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--runs", type=Path, required=True)
    parser.add_argument("--source", type=Path, required=True)
    parser.add_argument("--output", type=Path, required=True)
    args = parser.parse_args()
    runs = json.loads(args.runs.read_text(encoding="utf-8"))["runs"]
    frozen = json.loads(args.source.read_text(encoding="utf-8"))
    by_run = {row["run_id"]: row for row in frozen["runs"]}
    cases = {row["id"]: row for row in json.loads(Path("evaluation/thesis/formal-comparison-v2.json").read_text(encoding="utf-8"))["cases"]}
    records = []
    mapping = []
    for row in runs:
        source = by_run.get(row.get("source_run_id"), {})
        case = cases.get(row.get("case_id"), {})
        frozen_scope = by_run.get(row.get("source_run_id"), {})
        selected_revisions = set(frozen_scope.get("selected_revision_ids") or [])
        evidence = []
        cited = set(unique_numbers(row.get("citations")))
        for item in source.get("evidence") or []:
            if selected_revisions and item.get("revision_id") not in selected_revisions:
                continue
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
        status = row.get("status")
        reason = row.get("reason") or row.get("decision")
        answer = row.get("answer") or ""
        answer_kind = row.get("answer_kind") or "none"
        if status == "short_circuit":
            answer_kind = "refusal"
            answer = {
                "insufficient": "当前商品资料不足以核实所问内容。",
                "withheld": "现有资料不在当前商品允许范围内。",
                "ambiguous": "问题未明确具体型号，无法安全给出商品结论。",
                "no_evidence": "当前没有可用于核验的商品资料。",
            }.get(reason, "当前资料不足以交付已核验结论。")
        elif status == "failed" and not answer.strip():
            answer_kind = "failure"
            answer = "系统未交付可用回答。"
        review_id = hashlib.sha256(f"rq2formal|{row['case_id']}|{row['arm']}|{row.get('source_run_id','')}".encode()).hexdigest()[:24]
        records.append({
            "review_id": review_id,
            "question": row.get("question"),
            "target_scope": {
                "product_selector": case.get("product_selector") or (source.get("selectors") or [None])[0],
                "comparison_selector": case.get("comparison_selector"),
                "allowed_document_ids": sorted({item["document_id"] for item in evidence if item.get("document_id")}),
                "current_revisions": sorted(selected_revisions or {item["revision_id"] for item in evidence if item.get("revision_id")}),
            },
            "answer_kind": answer_kind,
            "answer": answer,
            "citations": evidence,
            "review_rule": "只依据本题提供的证据摘录评分。没有回答正文的记录只进行边界评分，不计入生成回答质量分母。",
        })
        mapping.append({
            "review_id": review_id,
            "case_id": row.get("case_id"),
            "arm": row.get("arm"),
            "source_run_id": row.get("source_run_id"),
            "runtime_status": status,
            "runtime_reason": reason,
            "had_model_body": bool((row.get("answer") or "").strip()),
        })
    args.output.mkdir(parents=True, exist_ok=True)
    model_records = [item for item in records if item["answer_kind"] == "model"]
    random.Random(20261228).shuffle(model_records)
    (args.output / "blind-review.json").write_text(json.dumps(model_records, ensure_ascii=False, indent=2), encoding="utf-8")
    (args.output / "private-mapping.json").write_text(json.dumps(mapping, ensure_ascii=False, indent=2), encoding="utf-8")
    boundary = [item for item in records if item["answer_kind"] == "refusal"]
    failures = [item for item in records if item["answer_kind"] == "failure"]
    (args.output / "boundary-blind.json").write_text(json.dumps([{
        "review_id": item["review_id"],
        "question": item["question"],
        "answer": item["answer"],
        "expected_boundary_review": "请判断当前澄清、拒答或失败说明是否恰当。",
    } for item in boundary], ensure_ascii=False, indent=2), encoding="utf-8")
    (args.output / "excluded-failures.json").write_text(json.dumps([{
        "review_id": item["review_id"],
        "question": item["question"],
        "answer_kind": item["answer_kind"],
        "answer": item["answer"],
        "review_rule": "无回答失败仅统计失败原因，不进入事实或边界质量评分。",
    } for item in failures], ensure_ascii=False, indent=2), encoding="utf-8")
    print(json.dumps({"runs": len(runs), "answers": len(model_records), "boundary": len(boundary), "excluded_failures": len(failures)}, ensure_ascii=False))


if __name__ == "__main__":
    main()
