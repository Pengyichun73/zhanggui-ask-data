"""知识问答 capability：检索 → 组装上下文 → 生成回答 → 输出块。"""

import logging
import asyncio
from typing import Any

from zhanggui.analytics.providers import SiliconFlowEmbeddings, SiliconFlowReranker
from zhanggui.core.config import Settings
from zhanggui.core.errors import PlatformError
from zhanggui.knowledge import prompts
from zhanggui.knowledge.repository import KnowledgeChunk, KnowledgeVectorStore
from zhanggui.orchestration.harness import invocation_config, observation_span
from zhanggui.orchestration.models import build_llm as _build_llm, prompt_version

logger = logging.getLogger(__name__)


def _truncate_context(chunks: list[KnowledgeChunk], max_chars: int) -> list[KnowledgeChunk]:
    """按顺序累加，超预算即停止，保证进入模型的上下文可预期。"""
    selected: list[KnowledgeChunk] = []
    used = 0
    for chunk in chunks:
        cost = len(chunk.content) + 2
        if selected and used + cost > max_chars:
            break
        selected.append(chunk)
        used += cost
    return selected


def build_context(chunks: list[KnowledgeChunk]) -> str:
    parts: list[str] = []
    for index, chunk in enumerate(chunks, start=1):
        title = chunk.title or chunk.item_name or "未命名片段"
        parts.append(f"[{index}] [title={title}] [chunk_id={chunk.chunk_id}]\n{chunk.content}")
    return "\n\n".join(parts) if parts else "无参考资料"


def to_blocks(answer: str, chunks: list[KnowledgeChunk]) -> list[dict[str, Any]]:
    blocks: list[dict[str, Any]] = []
    text = (answer or "").strip()
    if text:
        blocks.append({"type": "text", "text": text})
    for index, chunk in enumerate(chunks, start=1):
        blocks.append(
            {
                "type": "citation",
                "citation": {
                    "id": chunk.chunk_id or f"chunk-{index}",
                    "title": chunk.title or chunk.item_name or "知识库片段",
                    "section": chunk.parent_title or chunk.title or "",
                    "text": chunk.content[:800],
                    "documentId": chunk.document_id or chunk.item_name or chunk.title or "unknown",
                    **({"revisionId": chunk.revision_id} if chunk.revision_id else {}),
                    **({"pageStart": chunk.page_start, "pageEnd": chunk.page_end} if chunk.page_start else {}),
                },
            }
        )
    if not blocks:
        blocks.append({"type": "text", "text": "未检索到可回答该问题的资料。"})
    return blocks


class KnowledgeExecutor:
    def __init__(self, settings: Settings, platform_sessions: Any = None) -> None:
        self._settings = settings
        self._platform_sessions = platform_sessions

    async def execute(self, payload: dict[str, Any], context: Any) -> dict[str, Any]:
        query = str(payload.get("query") or "").strip()
        selected = await self.retrieve(query)
        if not selected:
            return {"blocks": to_blocks("", [])}
        answer = await self.answer(query, selected)
        return {"blocks": to_blocks(answer, selected)}

    async def answer(self, query: str, selected: list[KnowledgeChunk]) -> str:
        llm = _build_llm(self._settings)
        prompt = prompts.ANSWER.format(context=build_context(selected), question=query)
        try:
            message = await llm.ainvoke(prompt, config=invocation_config(version=prompt_version([prompts.ANSWER])))
        except PlatformError:
            raise
        except Exception as exc:
            raise PlatformError("KNOWLEDGE_GENERATION_FAILED", "回答生成失败，请稍后重试。", 502) from exc
        content = getattr(message, "content", message)
        if isinstance(content, list):
            content = "".join(part.get("text", "") if isinstance(part, dict) else str(part) for part in content)
        return str(content)

    async def retrieve(self, query: str, *, revision_ids: list[str] | None = None) -> list[KnowledgeChunk]:
        if not query:
            raise PlatformError("QUERY_EMPTY", "查询内容不能为空。", 400)
        if revision_ids == []:
            return []
        if not self._settings.siliconflow_key:
            raise PlatformError("CONFIGURATION_REQUIRED", "缺少 SILICONFLOW_API_KEY 配置。", 503)

        store = KnowledgeVectorStore(self._settings)
        ingested = KnowledgeVectorStore(self._settings, ingestion=True)
        try:
            revisions: list[str] = []
            if self._platform_sessions is not None:
                from zhanggui.knowledge.ingestion.repository import IngestionRepository

                revisions = await IngestionRepository(self._platform_sessions).published_revision_ids(
                    collection_name=self._settings.knowledge_ingest_collection,
                    embedding_model=self._settings.knowledge_embedding_model,
                )
            if revision_ids is not None:
                revisions = [revision for revision in revisions if revision in revision_ids]
                if not revisions:
                    return []
            has_legacy = revision_ids is None and await asyncio.to_thread(store.has_collection)
            has_ingested = bool(revisions) and await asyncio.to_thread(ingested.has_collection)
            if not has_legacy and not has_ingested:
                raise PlatformError(
                    "KNOWLEDGE_UNAVAILABLE", "知识库集合尚未建立，请先完成文档导入。", 503
                )
            vectors = await self._embed(query)
            candidates: list[KnowledgeChunk] = []
            if has_legacy:
                with observation_span("knowledge.retrieve", step_id="legacy", item_count=self._settings.knowledge_candidate_k):
                    candidates.extend(await asyncio.to_thread(store.search, vectors, limit=self._settings.knowledge_candidate_k))
            if has_ingested:
                with observation_span("knowledge.retrieve", step_id="published", item_count=self._settings.knowledge_candidate_k):
                    candidates.extend(await asyncio.to_thread(ingested.search, vectors,
                        limit=self._settings.knowledge_candidate_k, revision_ids=revisions))
            candidates.sort(key=lambda chunk: chunk.score, reverse=True)
            candidates = candidates[:self._settings.knowledge_candidate_k]
            # 只有标题、正文近乎为空的切片没有回答价值，先剔除再重排，避免占用预算。
            candidates = [
                chunk
                for chunk in candidates
                if len(chunk.content) >= self._settings.knowledge_min_chunk_chars
                and chunk.score >= self._settings.knowledge_min_score
            ]
            filtered = await self._rerank(query, candidates)
            if not filtered:
                logger.info("knowledge.no_evidence", extra={"candidate_count": len(candidates), "selected_count": 0})
                return []

            selected = _truncate_context(filtered, self._settings.knowledge_max_context_chars)
            logger.info("knowledge.context.selected", extra={
                "candidate_count": len(candidates), "selected_count": len(selected),
                "context_chars": len(build_context(selected)),
            })
            return selected
        finally:
            await asyncio.to_thread(store.close)
            await asyncio.to_thread(ingested.close)

    async def _embed(self, query: str) -> list[float]:
        # 知识库集合由 BGE-M3 建库，查询必须使用同一模型，否则向量空间不兼容。
        provider = SiliconFlowEmbeddings(
            self._settings.model_copy(
                update={"embedding_model": self._settings.knowledge_embedding_model}
            )
        )
        return (await provider.embed([query]))[0]

    async def _rerank(
        self, query: str, chunks: list[KnowledgeChunk]
    ) -> list[KnowledgeChunk]:
        """用交叉编码器精排；重排不可用时退回向量分数，不静默丢弃结果。"""
        if not chunks:
            return []
        top_k = self._settings.knowledge_top_k
        if len(chunks) == 1:
            return chunks
        reranker = SiliconFlowReranker(self._settings)
        try:
            scored = await reranker.rerank(
                query, [chunk.content for chunk in chunks], min(top_k, len(chunks))
            )
        except PlatformError as error:
            logger.warning("knowledge.rerank.fallback", extra={
                "error_code": error.code, "fallback": "vector_order", "candidate_count": len(chunks),
            })
            return chunks[:top_k]
        return [chunks[index] for index, _ in scored]
