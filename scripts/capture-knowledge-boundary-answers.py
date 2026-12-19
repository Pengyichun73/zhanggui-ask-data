"""Capture read-only runtime outcomes for knowledge boundary cases."""

from __future__ import annotations

import argparse
import asyncio
import hashlib
import json
import os
import socket
import time
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

os.environ["LANGSMITH_TRACING"] = "false"
os.environ["LANGCHAIN_TRACING_V2"] = "false"

from zhanggui.core.config import load_settings
from zhanggui.core.database import create_database_engine, create_session_factory
from zhanggui.core.errors import PlatformError
from zhanggui.knowledge.capability import KnowledgeExecutor
from zhanggui.knowledge.scope import resolve_scope
import zhanggui.knowledge.capability as capability_module


def sha256_bytes(value: bytes) -> str:
    return hashlib.sha256(value).hexdigest()


def sha256_json(value: Any) -> str:
    return sha256_bytes(json.dumps(value, ensure_ascii=False, sort_keys=True).encode("utf-8"))


def read_json(path: Path) -> Any:
    return json.loads(path.read_text(encoding="utf-8"))


def write_json(path: Path, value: Any) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    temporary = path.with_suffix(path.suffix + ".tmp")
    temporary.write_text(json.dumps(value, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    temporary.replace(path)


def safe_runtime_settings(settings: Any) -> dict[str, Any]:
    names = (
        "llm_provider",
        "llm_model",
        "knowledge_llm_model",
        "knowledge_embedding_model",
        "rerank_model",
        "knowledge_chunks_collection",
        "knowledge_ingest_collection",
        "knowledge_native_bm25_collection",
        "knowledge_hybrid_retrieval_enabled",
        "knowledge_native_bm25_enabled",
        "knowledge_rerank_budget_enabled",
        "knowledge_candidate_k",
        "knowledge_top_k",
        "knowledge_min_score",
        "knowledge_min_chunk_chars",
        "knowledge_max_context_chars",
        "knowledge_first_text_timeout_seconds",
        "knowledge_extractive_fallback_enabled",
        "knowledge_governance_read_enabled",
    )
    return {name: getattr(settings, name, None) for name in names}


def source_hashes() -> dict[str, str]:
    package = Path(capability_module.__file__).resolve().parent
    return {
        name: sha256_bytes((package / name).read_bytes())
        for name in ("capability.py", "scope.py", "retrieval.py", "prompts.py")
    }


def text_blocks(result: dict[str, Any]) -> list[dict[str, Any]]:
    return [block for block in result.get("blocks", []) if block.get("type") == "text"]


def citation_blocks(result: dict[str, Any]) -> list[dict[str, Any]]:
    return [block for block in result.get("blocks", []) if block.get("type") == "citation"]


class ObservedKnowledgeExecutor(KnowledgeExecutor):
    def __init__(self, settings: Any, sessions: Any) -> None:
        super().__init__(settings, sessions)
        self.generation_calls = 0
        self.embedding_calls = 0

    async def answer(self, *args: Any, **kwargs: Any) -> str:
        self.generation_calls += 1
        return await super().answer(*args, **kwargs)

    async def _embed(self, *args: Any, **kwargs: Any) -> list[float]:
        self.embedding_calls += 1
        return await super()._embed(*args, **kwargs)


async def capture(args: argparse.Namespace) -> dict[str, Any]:
    dataset_path = args.dataset.resolve()
    dataset = read_json(dataset_path)
    cases_by_id = {case["id"]: case for case in dataset.get("cases", [])}
    case_ids = args.case_ids or [
        "version-mismatch",
        "unknown-model",
        "unspecified-device",
        "synthetic-absent-token",
    ]
    missing_ids = [case_id for case_id in case_ids if case_id not in cases_by_id]
    if missing_ids:
        raise ValueError(f"题集缺少案例：{missing_ids}")
    settings = load_settings()
    engine = create_database_engine(settings)
    sessions = create_session_factory(engine)
    executor = ObservedKnowledgeExecutor(settings, sessions)
    report: dict[str, Any] = {
        "version": "knowledge-boundary-answer-snapshot.v1",
        "created_at": datetime.now(timezone.utc).isoformat(),
        "runtime_hostname": socket.gethostname(),
        "dataset_path": str(args.dataset),
        "dataset_sha256": sha256_bytes(dataset_path.read_bytes()),
        "dataset_case_ids": case_ids,
        "runtime": safe_runtime_settings(settings),
        "source_sha256": source_hashes(),
        "collection_written": False,
        "pdf_accessed": False,
        "business_data_writes_requested": 0,
        "cases": [],
        "complete": False,
    }
    try:
        catalog = await executor.catalog()
        report["catalog_case_count"] = len(catalog)
        report["catalog_sha256"] = sha256_json(catalog)
        for case_id in case_ids:
            case = cases_by_id[case_id]
            before_generation = executor.generation_calls
            before_embedding = executor.embedding_calls
            started = time.perf_counter()
            scope = resolve_scope(case["question"], catalog)
            row: dict[str, Any] = {
                "id": case_id,
                "question": case["question"],
                "expected_scope": case["expected_scope"],
                "scope": {
                    "status": scope.status,
                    "reason": scope.reason,
                    "revision_ids": scope.revision_ids,
                    "document_count": len(scope.documents),
                },
            }
            try:
                result = await executor.execute({"query": case["question"]}, None)
                texts = text_blocks(result)
                citations = citation_blocks(result)
                answer = "\n\n".join(block.get("text", "") for block in texts).strip()
                row.update({
                    "answer_kind": result.get("answer_kind") or (
                        "model" if executor.generation_calls > before_generation else
                        "scope_boundary" if scope.status == "missing" else "retrieval_empty"
                    ),
                    "answer": answer,
                    "answer_sha256": sha256_bytes(answer.encode("utf-8")),
                    "blocks": result.get("blocks", []),
                    "citation_count": len(citations),
                    "knowledge_scope": result.get("knowledge_scope"),
                    "status": result.get("status", "completed"),
                    "error": None,
                })
            except PlatformError as error:
                row.update({
                    "answer_kind": "platform_error",
                    "answer": "",
                    "answer_sha256": sha256_bytes(b""),
                    "blocks": [],
                    "citation_count": 0,
                    "status": "error",
                    "error": {"code": error.code, "message": str(error)},
                })
            except Exception as error:
                row.update({
                    "answer_kind": "runtime_error",
                    "answer": "",
                    "answer_sha256": sha256_bytes(b""),
                    "blocks": [],
                    "citation_count": 0,
                    "status": "error",
                    "error": {"type": type(error).__name__, "message": str(error)},
                })
            row["generation_calls"] = executor.generation_calls - before_generation
            row["embedding_calls"] = executor.embedding_calls - before_embedding
            row["elapsed_ms"] = round((time.perf_counter() - started) * 1000, 2)
            report["cases"].append(row)
            write_json(args.output, report)
        report["generation_calls"] = executor.generation_calls
        report["embedding_calls"] = executor.embedding_calls
        report["model_calls"] = executor.generation_calls
        report["complete"] = all(row.get("status") == "completed" for row in report["cases"])
        write_json(args.output, report)
        return report
    finally:
        await engine.dispose()


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--dataset", type=Path, required=True)
    parser.add_argument("--output", type=Path, required=True)
    parser.add_argument("--case-ids", nargs="*", default=None)
    parser.add_argument("--execute", action="store_true")
    args = parser.parse_args()
    if not args.execute:
        parser.error("真实只读检索和模型生成需要 --execute")
    report = asyncio.run(capture(args))
    print(json.dumps({
        "output": str(args.output),
        "complete": report["complete"],
        "model_calls": report.get("model_calls", 0),
        "embedding_calls": report.get("embedding_calls", 0),
        "cases": len(report.get("cases", [])),
    }, ensure_ascii=False))


if __name__ == "__main__":
    main()
