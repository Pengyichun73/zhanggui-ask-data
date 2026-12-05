import argparse
import asyncio
import hashlib
import json
import time
from pathlib import Path

from zhanggui.core.config import load_settings
from zhanggui.core.database import create_database_engine, create_session_factory
from zhanggui.core.errors import PlatformError
from zhanggui.analytics.providers import SiliconFlowReranker
from zhanggui.knowledge.capability import KnowledgeExecutor
from zhanggui.knowledge.scope import resolve_scope


class ObservedKnowledgeExecutor(KnowledgeExecutor):
    def __init__(self, *args):
        super().__init__(*args)
        self.candidate_ids = []

    async def _rerank(self, query, chunks):
        self.candidate_ids = [chunk.chunk_id for chunk in chunks]
        if len(chunks) <= 1:
            return chunks
        scores = await SiliconFlowReranker(self._settings).rerank(
            query, [chunk.content for chunk in chunks], min(self._settings.knowledge_top_k, len(chunks)),
        )
        return [chunks[index] for index, _ in scores]


async def check(arguments):
    settings = load_settings()
    dataset_bytes = arguments.dataset.read_bytes()
    dataset = json.loads(dataset_bytes.decode("utf-8-sig"))
    cases = [case for case in dataset["cases"] if case["kind"] == "answerable"]
    if arguments.case_id:
        cases = [case for case in cases if case["id"] in arguments.case_id]
        if len(cases) != len(set(arguments.case_id)):
            raise ValueError("所选 case_id 不在冻结题集的可回答样本中")
    if arguments.limit:
        cases = cases[:arguments.limit]
    engine = create_database_engine(settings)
    if engine is None:
        raise RuntimeError("检索回归需要平台数据库连接")
    sessions = create_session_factory(engine)
    report = {"dataset_sha256": hashlib.sha256(dataset_bytes).hexdigest(), "frozen_dataset_hash": dataset.get("dataset_hash"),
              "evaluation_type": "explicit_reference_retrieval_only", "model_generations": 0,
              "strict_rerank_no_fallback": True,
              "requested": len(cases), "rows": [], "stopped": False}
    arguments.output.mkdir(parents=True, exist_ok=True)
    try:
        catalog = await KnowledgeExecutor(settings, sessions).catalog()
        published = {document["revision_id"] for document in catalog}
        if any(case["revision_id"] not in published for case in cases):
            raise ValueError("冻结题集包含已撤回或当前环境不可见的文档版本")
        for case in cases:
            executor = ObservedKnowledgeExecutor(settings, sessions)
            started = time.monotonic()
            scope = resolve_scope(case["question"], catalog)
            try:
                chunks = await executor.retrieve(case["question"])
                report["rows"].append({"id": case["id"], "scope": scope.status,
                    "scope_revision_ids": scope.revision_ids, "candidate_count": len(executor.candidate_ids),
                    "context_count": len(chunks), "gold_candidate_hit": case["gold_chunk_id"] in executor.candidate_ids,
                    "gold_context_hit": any(chunk.chunk_id == case["gold_chunk_id"] for chunk in chunks),
                    "target_document_hit": any(chunk.document_id == case["document_id"] for chunk in chunks),
                    "only_target_document": bool(chunks) and all(chunk.document_id == case["document_id"] for chunk in chunks),
                    "context_ids": [chunk.chunk_id for chunk in chunks],
                    "seconds": round(time.monotonic() - started, 3)})
                print(f"Checked {len(report['rows'])}/{len(cases)}", flush=True)
            except Exception as error:
                report["stopped"] = True
                report["failure"] = {"case_id": case["id"], "type": type(error).__name__,
                                     "code": error.code if isinstance(error, PlatformError) else "UNEXPECTED_ERROR"}
                break
            finally:
                (arguments.output / "results.json").write_text(json.dumps(report, ensure_ascii=False, indent=2), encoding="utf-8")
        rows = report["rows"]
        report["summary"] = {"requested": len(cases), "completed": len(rows), "stopped": report["stopped"],
            **{key: sum(bool(row[key]) for row in rows) for key in ("gold_candidate_hit", "gold_context_hit", "target_document_hit", "only_target_document")},
            "needs_clarification": sum(row["scope"] == "ambiguous" for row in rows),
            "missing_scope": sum(row["scope"] == "missing" for row in rows), "model_generations": 0}
        (arguments.output / "summary.json").write_text(json.dumps(report["summary"], ensure_ascii=False, indent=2), encoding="utf-8")
        print(json.dumps(report["summary"], ensure_ascii=False), flush=True)
    finally:
        await engine.dispose()
        (arguments.output / "results.json").write_text(json.dumps(report, ensure_ascii=False, indent=2), encoding="utf-8")
    if report["stopped"]:
        raise RuntimeError("检索服务失败，回归已停止；请排查 results.json，未重复提交失败请求")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description="冻结题集只读检索回归；不生成答案、不变更索引，首次服务异常即停止")
    parser.add_argument("--dataset", type=Path, required=True)
    parser.add_argument("--output", type=Path, required=True)
    parser.add_argument("--limit", type=int, default=0)
    parser.add_argument("--case-id", action="append", default=[])
    asyncio.run(check(parser.parse_args()))
