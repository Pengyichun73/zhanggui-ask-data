from __future__ import annotations

import asyncio
import argparse
import hashlib
import json
import time
from pathlib import Path

from zhanggui.api.app import create_app
from zhanggui.knowledge.capability import KnowledgeExecutor
from zhanggui.knowledge.repository import KnowledgeChunk
from zhanggui.knowledge.sufficiency import Assessment, assess, citation_numbers

ROOT = Path(__file__).resolve().parents[1]
DEFAULT_SOURCE = ROOT / ".deploy/p26-p32/formal-verified.json"
DEFAULT_OUTPUT = ROOT / ".deploy/rq2-formal-v1/rq2-sufficiency-toggle.json"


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
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--source", type=Path, default=DEFAULT_SOURCE)
    parser.add_argument("--output", type=Path, default=DEFAULT_OUTPUT)
    args = parser.parse_args()
    source = json.loads(args.source.read_text(encoding="utf-8"))
    selected = [row for row in source["runs"] if row.get("arm") == "constrained"]
    selected.sort(key=lambda row: row.get("case_id", ""))
    if len(selected) != 60:
        raise ValueError(f"expected 60 constrained cases, got {len(selected)}")
    app = create_app()
    executor = KnowledgeExecutor(app.state.settings, app.state.session_factory)
    catalog = await executor.catalog()
    existing = {}
    if args.output.exists():
        previous = json.loads(args.output.read_text(encoding="utf-8"))
        existing = {(item["case_id"], item["arm"]): item for item in previous.get("runs", [])}
        if previous.get("source_sha256") != hashlib.sha256(args.source.read_bytes()).hexdigest():
            raise RuntimeError("existing report belongs to a different frozen source")
    runs = list(existing.values())
    for row in selected:
        evidence_items = row.get("evidence") or []
        hits = [chunk_from(item) for item in evidence_items]
        documents = [
            doc for doc in catalog
            if any(doc["document_id"] == hit.document_id and doc["revision_id"] == hit.revision_id for hit in hits)
        ]
        assessment = assess(row["question"], hits, documents)
        for arm, use in (("baseline", False), ("controlled", True)):
            if (row["case_id"], arm) in existing:
                continue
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
                if not hits:
                    record.update(status="short_circuit", reason="no_evidence", answer="", answer_kind=None, elapsed_ms=0)
                elif use and assessment.status in {"insufficient", "withheld", "ambiguous"}:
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
            existing[(row["case_id"], arm)] = record
            checkpoint = {
                "schema_version": "rq2-sufficiency-toggle.v1",
                "source": str(args.source),
                "source_sha256": hashlib.sha256(args.source.read_bytes()).hexdigest(),
                "case_count": len(selected),
                "run_count": len(runs),
                "runs": runs,
                "checkpoint": True,
            }
            temporary = args.output.with_suffix(args.output.suffix + ".tmp")
            args.output.parent.mkdir(parents=True, exist_ok=True)
            temporary.write_text(json.dumps(checkpoint, ensure_ascii=False, indent=2), encoding="utf-8")
            temporary.replace(args.output)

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
        "source": str(args.source),
        "source_sha256": hashlib.sha256(args.source.read_bytes()).hexdigest(),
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
    args.output.parent.mkdir(parents=True, exist_ok=True)
    temporary = args.output.with_suffix(args.output.suffix + ".tmp")
    temporary.write_text(json.dumps(report, ensure_ascii=False, indent=2), encoding="utf-8")
    temporary.replace(args.output)
    print(json.dumps({"case_count": report["case_count"], "baseline": report["baseline"], "controlled": report["controlled"]}, ensure_ascii=False))


if __name__ == "__main__":
    asyncio.run(main())
