from __future__ import annotations

import asyncio
import hashlib
import json
import time
from pathlib import Path

from zhanggui.api.app import create_app
from zhanggui.core.errors import PlatformError
from zhanggui.knowledge.capability import KnowledgeExecutor
from zhanggui.knowledge.repository import KnowledgeChunk
from zhanggui.knowledge.sufficiency import assess, citation_numbers

SOURCE = Path("/tmp/p26-p32/formal-verified.json")
OUTPUT = Path("/tmp/rq2-controlled-rerun.json")
CASES = {"FTC-01", "FTC-03", "FTC-04", "FTC-07"}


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


async def main() -> None:
    source = json.loads(SOURCE.read_text(encoding="utf-8"))
    selected = [
        row for row in source["runs"]
        if row.get("arm") == "constrained" and row.get("case_id") in CASES and row.get("evidence")
    ]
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
        started = time.perf_counter()
        record = {
            "case_id": row["case_id"],
            "source_run_id": row["run_id"],
            "question": row["question"],
            "group": row.get("group"),
            "evidence_count": len(hits),
            "coverage": assessment.summary(),
            "assessment_status": assessment.status,
        }
        try:
            answer, fallback = await executor.answer_with_fallback(
                row["question"],
                hits,
                guard=None,
                task_guidance=assessment.guidance(),
                assessment=assessment,
            )
            elapsed = int((time.perf_counter() - started) * 1000)
            error = assessment.citation_error(answer, len(hits))
            record.update(
                status="citation_unverified" if error else "model_answer",
                reason=error,
                answer=answer,
                answer_kind="extractive_fallback" if fallback else "model",
                elapsed_ms=elapsed,
                citations=citation_numbers(answer),
            )
        except PlatformError as error:
            elapsed = int((time.perf_counter() - started) * 1000)
            details = getattr(error, "details", None) or {}
            answer = details.get("answer") or ""
            record.update(
                status="citation_unverified" if error.code == "KNOWLEDGE_CITATION_UNVERIFIED" else "failed",
                reason=details.get("citation_reason") or error.code,
                answer=answer,
                answer_kind="model" if answer else "none",
                elapsed_ms=elapsed,
                citations=citation_numbers(answer),
                error_code=error.code,
            )
        except Exception as error:
            record.update(status="failed", reason=type(error).__name__, answer="", elapsed_ms=int((time.perf_counter() - started) * 1000))
        runs.append(record)
    report = {
        "schema_version": "rq2-controlled-rerun.v1",
        "source_sha256": hashlib.sha256(SOURCE.read_bytes()).hexdigest(),
        "cases": sorted(CASES),
        "run_count": len(runs),
        "runs": runs,
        "note": "Does not replace approved rq2-blind-v2. Recovers dropped controlled answers only.",
    }
    OUTPUT.write_text(json.dumps(report, ensure_ascii=False, indent=2), encoding="utf-8")
    print(json.dumps([
        {
            "case_id": item["case_id"],
            "status": item.get("status"),
            "reason": item.get("reason"),
            "elapsed_ms": item.get("elapsed_ms"),
            "answer_chars": len(item.get("answer") or ""),
            "citations": item.get("citations"),
        }
        for item in runs
    ], ensure_ascii=False))


if __name__ == "__main__":
    asyncio.run(main())
