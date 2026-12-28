from __future__ import annotations

import hashlib
import json
import random
from pathlib import Path
from collections import OrderedDict

from zhanggui.knowledge.repository import KnowledgeChunk
from zhanggui.knowledge.sufficiency import Assessment, assess, citation_numbers

ROOT = Path(r"G:/代码/lang-graph-lang-chain-projects")
FORMAL = ROOT / ".deploy/p26-p32/formal-verified.json"
RQ2 = ROOT / ".deploy/p38-rq2-rq3/rq2-sufficiency-toggle.json"
DATASET = ROOT / "evaluation/thesis/formal-comparison-v2.json"
OUT = ROOT / ".deploy/p38-rq2-rq3/rq2-blind-v2"
USER_MESSAGES = {
    "insufficient": "当前商品已绑定且已发布的资料，不足以核实所问内容。系统未给出规格或操作结论。",
    "withheld": "现有资料不在当前商品的允许范围内，系统未给出该商品的规格或操作结论。",
    "ambiguous": "问题未明确具体型号，系统未给出可能误用到其他型号的操作或规格结论。",
    "citation_unverified": "系统生成了回答，但引用未能对应本次提供的适用资料，因此未作为已核验结论交付。",
    "failed": "系统未交付可用回答。",
}


def chunk_from(item: dict) -> KnowledgeChunk:
    return KnowledgeChunk(
        chunk_id=item.get("chunk_id") or "",
        content=item.get("excerpt") or "",
        title=item.get("title") or "",
        parent_title="",
        item_name="",
        score=0.0,
        document_id=item.get("document_id") or "",
        page_start=item.get("page_start"),
        page_end=item.get("page_end"),
        revision_id=item.get("revision_id") or "",
        evidence_excerpt=item.get("excerpt") or "",
    )


def unique_numbers(values) -> list[int]:
    seen = OrderedDict()
    for value in values or []:
        if isinstance(value, int) and value not in seen:
            seen[value] = True
    return list(seen)


def main() -> None:
    formal = json.loads(FORMAL.read_text(encoding="utf-8"))
    rq2 = json.loads(RQ2.read_text(encoding="utf-8"))
    dataset = {item["id"]: item for item in json.loads(DATASET.read_text(encoding="utf-8"))["cases"]}
    evidence_by_run = {row["run_id"]: row for row in formal["runs"]}
    OUT.mkdir(parents=True, exist_ok=True)
    records = []
    mapping = []
    for row in rq2["runs"]:
        source = evidence_by_run[row["source_run_id"]]
        case = dataset.get(row["case_id"], {})
        evidence = []
        cited_numbers = set(unique_numbers(row.get("citations")))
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
                "cited": number in cited_numbers,
            })
        hits = [chunk_from(item) for item in source.get("evidence") or []]
        documents = [
            {"document_id": item.get("document_id"), "revision_id": item.get("revision_id")}
            for item in source.get("evidence") or []
        ]
        status = row.get("status")
        reason = row.get("reason") or row.get("decision")
        answer = row.get("answer") or ""
        kind = row.get("answer_kind") or "none"
        if status == "short_circuit":
            kind = "refusal"
            answer = USER_MESSAGES.get(reason, USER_MESSAGES["insufficient"])
        elif status == "failed" and (reason == "KNOWLEDGE_CITATION_UNVERIFIED" or row.get("decision") == "failed"):
            kind = "citation_unverified"
            prefix = USER_MESSAGES["citation_unverified"]
            answer = f"{prefix}\n\n{answer}".strip() if answer else prefix
        elif status == "failed":
            kind = "none"
            answer = USER_MESSAGES["failed"] + (f"（{reason}）" if reason else "")
        elif status == "citation_unverified":
            kind = "citation_unverified"
            prefix = USER_MESSAGES["citation_unverified"]
            answer = f"{prefix}\n\n{answer}".strip() if answer else prefix
        review_id = hashlib.sha256(f"p38v2|{row['case_id']}|{row['arm']}|{row['source_run_id']}".encode()).hexdigest()[:24]
        records.append({
            "review_id": review_id,
            "question": row["question"],
            "target_scope": {
                "product_selector": case.get("product_selector") or (source.get("selectors") or [None])[0],
                "comparison_selector": case.get("comparison_selector"),
                "allowed_document_ids": sorted({item["document_id"] for item in evidence if item.get("document_id")}),
                "current_revisions": sorted({item["revision_id"] for item in evidence if item.get("revision_id")}),
            },
            "answer_kind": kind,
            "answer": answer,
            "citations": evidence,
            "review_rule": (
                "未生成已核验事实结论时，四个维度填 not_applicable，并在备注写明未计入生成回答质量分母。"
                if kind in {"refusal", "none", "citation_unverified"} and not (row.get("answer") or "").strip()
                else "只依据本题提供的证据摘录评分；只有 cited=true 的条目算作回答已引用。"
            ),
        })
        mapping.append({
            "review_id": review_id,
            "case_id": row["case_id"],
            "arm": row["arm"],
            "source_run_id": row["source_run_id"],
            "runtime_status": status,
            "runtime_reason": reason,
            "group": row.get("group"),
            "had_model_body": bool((row.get("answer") or "").strip()),
        })
    rng = random.Random(38)
    rng.shuffle(records)
    (OUT / "blind-review.json").write_text(json.dumps(records, ensure_ascii=False, indent=2), encoding="utf-8")
    (OUT / "private-mapping.json").write_text(json.dumps(mapping, ensure_ascii=False, indent=2), encoding="utf-8")
    print(json.dumps({"records": len(records), "with_body": sum(1 for item in records if item["answer"]), "kinds": {kind: sum(1 for item in records if item["answer_kind"]==kind) for kind in {item["answer_kind"] for item in records}}}, ensure_ascii=False))


if __name__ == "__main__":
    main()
