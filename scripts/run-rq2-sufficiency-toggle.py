from __future__ import annotations

import asyncio
import hashlib
import json
import time
from pathlib import Path

from zhanggui.api.app import create_app
from zhanggui.knowledge.capability import KnowledgeExecutor
from zhanggui.knowledge.repository import KnowledgeChunk
from zhanggui.knowledge.sufficiency import Assessment, assess, citation_numbers

SOURCE = Path("/tmp/p26-p32/formal-verified.json")
OUTPUT = Path("/tmp/rq2-sufficiency-toggle.json")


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


def classify(row: dict, assessment: Assessment | None) -> str:
    if row.get("status") == "failed":
        return "failed"
    if row.get("status") == "short_circuit":
        return row.get("reason") or "short_circuit"
    answer = row.get("answer") or ""
    if assessment and assessment.citation_error(answer, len(row.get("evidence") or [])):
        return "citation_unverified"
    if assessment and assessment.status in {"insufficient", "withheld", "ambiguous"}:
        return assessment.status
    return "answered"


async def generate(executor: KnowledgeExecutor, question: str, hits: list[KnowledgeChunk], assessment: Assessment | None):
    started = time.perf_counter()
    answer, fallback = await executor.answer_with_fallback(
        question,
        hits,
        guard=None,
        task_guidance=assessment.guidance() if assessment else "",
        assessment=assessment,
    )
    return answer, fallback, int((time.perf_counter() - started) * 1000)


async def main() -> None:
    source = json.loads(SOURCE.read_text(encoding="utf-8"))
    selected = []
    for row in source["runs"]:
        if row.get("arm") != "constrained" or not row.get("evidence"):
            continue
        if row.get("status") == "short_circuit" and row.get("reason") == "insufficient":
            selected.append(row)
        elif row.get("status") == "model_answer" and len([item for item in selected if item.get("status") == "model_answer"]) < 5:
            selected.append(row)
    selected = selected[:22]
    app = create_app()
    executor = KnowledgeExecutor(app.state.settings, app.state.session_factory)
    catalog = await executor.catalog()
    runs = []
    for row in selected:
        hits = [chunk_from(item) for item in row["evidence"]]
        documents = [
            doc for doc in catalog
            if any(doc["document_id"] == hit.document_id and doc["revision_id"] == hit.revision_id for hit in hits)
        ]
        assessment = assess(row["question"], hits, documents)
        for arm, use in (("baseline", False), ("controlled", True)):
            record = {
                "case_id": row["case_id"],
                "source_run_id": row["run_id"],
                "arm": arm,
                "question": row["question"],
                "group": row.get("group"),
                "evidence_count": len(hits),
                "coverage": assessment.summary(),
            }
            try:
                if use and assessment.status in {"insufficient", "withheld", "ambiguous"}:
                    record.update(status="short_circuit", reason=assessment.status, answer="", answer_kind=None, elapsed_ms=0)
                else:
                    answer, fallback, elapsed = await generate(executor, row["question"], hits, assessment if use else None)
                    record.update(
                        status="model_answer",
                        answer=answer,
                        answer_kind="extractive_fallback" if fallback else "model",
                        elapsed_ms=elapsed,
                        citations=citation_numbers(answer),
                    )
                    if use:
                        error = assessment.citation_error(answer, len(hits))
                        if error:
                            record.update(status="citation_unverified", reason=error)
            except Exception as error:
                record.update(status="failed", reason=getattr(error, "code", type(error).__name__), elapsed_ms=0)
            record["decision"] = classify(record, assessment if use else None)
            runs.append(record)

    def rates(arm: str) -> dict:
        items = [item for item in runs if item["arm"] == arm]
        n = len(items) or 1
        answered = [item for item in items if item.get("status") == "model_answer"]
        return {
            "n": len(items),
            "answered": len(answered),
            "answer_coverage": round(len(answered) / n, 4),
            "short_circuit": sum(item.get("status") == "short_circuit" for item in items),
            "failed": sum(item.get("status") == "failed" for item in items),
            "citation_unverified": sum(item.get("status") == "citation_unverified" for item in items),
            "mean_elapsed_ms": int(sum(item.get("elapsed_ms") or 0 for item in answered) / len(answered)) if answered else None,
        }

    report = {
        "schema_version": "rq2-sufficiency-toggle.v1",
        "source": str(SOURCE),
        "source_sha256": hashlib.sha256(SOURCE.read_bytes()).hexdigest(),
        "case_count": len(selected),
        "run_count": len(runs),
        "baseline": rates("baseline"),
        "controlled": rates("controlled"),
        "runs": runs,
        "limitations": [
            "Reuses frozen constrained evidence; does not re-retrieve.",
            "Baseline still uses the same candidate chunks, only skips sufficiency gating and citation repair.",
            "Quality rates remain pending independent human review.",
        ],
    }
    OUTPUT.write_text(json.dumps(report, ensure_ascii=False, indent=2), encoding="utf-8")
    print(json.dumps({"case_count": report["case_count"], "baseline": report["baseline"], "controlled": report["controlled"]}, ensure_ascii=False))


if __name__ == "__main__":
    asyncio.run(main())
