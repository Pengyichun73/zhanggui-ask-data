"""知识问答 capability：检索 → 组装上下文 → 生成回答 → 输出块。"""

import logging
import asyncio
import re
import uuid
import time
import hashlib
from collections import OrderedDict
from dataclasses import replace
from contextlib import aclosing, nullcontext
from typing import Any

from zhanggui.analytics.providers import SiliconFlowEmbeddings, SiliconFlowReranker
from zhanggui.core.config import Settings
from zhanggui.core.errors import PlatformError
from zhanggui.core.async_io import blocking_io
from zhanggui.core.performance import measurement, timed
from zhanggui.orchestration.citations import citation_key, rewrite_citations
from zhanggui.orchestration.delivery import Guard, TextDelivery, publish, stable_blocks
from zhanggui.knowledge import prompts
from zhanggui.knowledge.nli_verifier import verify_answer_nli
from zhanggui.knowledge.repository import KnowledgeChunk, KnowledgeVectorStore
from zhanggui.knowledge.citefix import repair_answer_citations
from zhanggui.knowledge.retrieval import bounded_candidates, budgeted_windows, chunk_key, classify_retrieval_query, entity_tokens_from_titles, expand_technical_query, fuse_candidate_union, interleave_evidence, is_low_info_label_chunk, is_toc_or_index_chunk, lexical_rank, prefer_goal_evidence, section_context, sparse_weight_multiplier, technical_query_terms
from zhanggui.knowledge.scope import ScopeResolution, evidence_in_scope, evidence_targets_in_scope, requires_item_scope_clarification, resolve_scope, retrieval_goals, scoped_catalog, semantic_query
from zhanggui.knowledge.governance import relation_fields, validate_relations
from zhanggui.knowledge.media_resolver import media_patch
from zhanggui.knowledge.ingestion.repository import IngestionRepository
from zhanggui.orchestration.harness import invocation_config, observation_span, publish_progress, record_knowledge_first_text, record_knowledge_fallback
from zhanggui.orchestration.models import build_llm as _build_llm, prompt_version
from zhanggui.knowledge.sufficiency import assess

logger = logging.getLogger(__name__)

_GATEWAY_META_PREAMBLE_RE = re.compile(
    r"^\s*(?:我来查一下|我先核对|先核对|先复读|严格按(?:本轮|所给|给定)?资料(?:逐项)?核对|按照已更新的证据作答规则)[^。\n]{0,140}(?:[。.\n]+|$)",
    re.IGNORECASE,
)


def _strip_gateway_meta_preamble(text: str) -> str:
    cleaned = (text or "").strip()
    for _ in range(3):
        m = _GATEWAY_META_PREAMBLE_RE.match(cleaned)
        if not m:
            break
        remainder = cleaned[m.end():].lstrip()
        if not remainder:
            break
        cleaned = remainder
    return cleaned


def _truncate_context(chunks: list[KnowledgeChunk], max_chars: int) -> list[KnowledgeChunk]:
    """在正文预算内预留勘误及补充说明，再按检索顺序组装，避免抢占首条。"""
    if not chunks or max_chars <= 2:
        return []
    reserved = [index for index, chunk in enumerate(chunks) if chunk.relation_type][:2]
    primary = next((i for i, chunk in enumerate(chunks) if not chunk.relation_type), None)
    if primary is not None:
        reserved.append(primary)
    remaining = max_chars
    lengths = {}
    for position, index in enumerate(sorted(reserved)):
        share = remaining // (len(reserved) - position)
        length = min(len(chunks[index].content), max(0, share - 2))
        if length:
            lengths[index] = length
            remaining -= length + 2
    # 将未使用的空间优先交给前排正文，同一片段只计算一次分隔开销。
    for index, chunk in enumerate(chunks):
        length = lengths.get(index, 0)
        capacity = remaining if length else remaining - 2
        added = min(len(chunk.content) - length, capacity)
        if added > 0:
            lengths[index] = length + added
            remaining -= added + (0 if length else 2)
        if remaining <= 0:
            break
    selected = []
    for index in sorted(lengths):
        chunk = chunks[index]
        length = lengths[index]
        if length == len(chunk.content):
            selected.append(chunk)
            continue
        # 长片段围绕精排命中窗口截取，避免前缀截断丢掉真正命中的内容。
        offset = chunk.content.find(chunk.evidence_excerpt) if chunk.evidence_excerpt else 0
        start = max(0, min(offset, len(chunk.content) - length))
        content = chunk.content[start:start + length]
        selected.append(replace(chunk, content=content,
                                evidence_excerpt=chunk.evidence_excerpt if chunk.evidence_excerpt in content else ""))
    return selected


def build_context(chunks: list[KnowledgeChunk]) -> str:
    parts: list[str] = []
    for index, chunk in enumerate(chunks, start=1):
        title = chunk.title or chunk.item_name or "未命名片段"
        section_tag = (
            f" [section={chunk.parent_title}]"
            if chunk.parent_title and chunk.parent_title != title and chunk.parent_title not in chunk.content
            else ""
        )
        page_tag = (
            f" [page={chunk.page_start}]"
            if chunk.page_start and (not chunk.page_end or chunk.page_end == chunk.page_start)
            else (f" [page={chunk.page_start}-{chunk.page_end}]" if chunk.page_start else "")
        )
        governance = (f" [TYPE={chunk.relation_type.upper()} · 目标手册={chunk.target_document_id}] [生效范围={chunk.effective_scope or '资料未限定'}]" if chunk.relation_type else '')
        directory = '\n'.join(chunk.figure_directory)
        parts.append(f"[{index}]{governance} [title={title}]{section_tag}{page_tag} [chunk_id={chunk.chunk_id}]\n{chunk.content}" + ('\n' + directory if directory else ''))
    return "\n\n".join(parts) if parts else "无参考资料"


def multi_goal_answer_guidance(
    query: str,
    scope: ScopeResolution,
    catalog: list[dict[str, str]],
    chunks: list[KnowledgeChunk],
) -> str:
    evidence_documents = {
        (chunk.document_id, chunk.revision_id)
        for chunk in chunks
        if chunk.document_id and chunk.revision_id
    }
    if scope.status == "general" and len(evidence_documents) > 1:
        return (
            "用户未指定具体商品或型号，本次引用来自多份已发布资料。不得把不同资料中的型号相关操作、参数或条件拼成一个通用产品答案；"
            "只可总结各引用明确共同支持的概念。若证据不能证明结论具有通用性，应分别说明资料来源和适用范围，或指出当前资料不足。"
        )
    goals = retrieval_goals(query, scope, catalog)
    if len(goals) < 2:
        return ""
    lines = [
        "本问题包含多个独立目标。请逐项回答，不要因一项缺少依据而跳过其他项。",
        "每项目标只能使用其下列编号的资料片段；先检查该目标关联的全部片段，再判断资料是否覆盖。",
    ]
    for index, (goal, revisions) in enumerate(goals, 1):
        allowed = set(revisions)
        references = [
            str(number)
            for number, chunk in enumerate(chunks, 1)
            if (chunk.target_revision_id if chunk.relation_type else chunk.revision_id) in allowed
        ]
        evidence = ", ".join(f"[{number}]" for number in references) if references else "未检索到对应资料片段"
        lines.append(f"目标 {index}：{goal}；可用资料编号：{evidence}。")
    return "\n".join(lines)


def rerank_windows(chunks: list[KnowledgeChunk]) -> list[tuple[int, str]]:
    windows = []
    for index, chunk in enumerate(chunks):
        start = 0
        while start < len(chunk.content):
            windows.append((index, chunk.content[start:start + 512]))
            if start + 512 >= len(chunk.content):
                break
            start += 384
    return windows


def to_blocks(
    answer: str,
    chunks: list[KnowledgeChunk],
    figures=(),
    *,
    citation_meta: dict[str, dict[str, Any]] | None = None,
    channel_map: dict[str, str] | None = None,
) -> list[dict[str, Any]]:
    blocks: list[dict[str, Any]] = []
    text, cited_order = rewrite_citations(
        (answer or "").strip(),
        {n: n for n in range(1, len(chunks) + 1)},
        drop_unmapped=True,
    )
    if text:
        blocks.append({"type": "text", "text": text})
    if figures:
        blocks.append({'type': 'figure_gallery', 'figures': list(figures)})
    references: list[dict[str, Any]] = []
    if cited_order:
        visible_chunks = [(n, chunks[n - 1]) for n in cited_order]
    elif re.search(r"现有资料未覆盖|没有(?:记载|对应(?:数值)?|足够依据)|未检索到可回答", text):
        visible_chunks = []
    else:
        visible_chunks = list(enumerate(chunks, start=1))
    meta_map = citation_meta or {}
    channels = channel_map or {}
    for source_number, chunk in visible_chunks:
        doc_key = chunk.document_id or ""
        cat_meta = meta_map.get(doc_key) or {}
        score_val = getattr(chunk, "score", None)
        rerank_extras: dict[str, Any] = {"rerankRank": source_number}
        if isinstance(score_val, (int, float)) and score_val == score_val:
            rerank_extras["rerankScore"] = round(float(score_val), 4)
        channel = channels.get(chunk_key(chunk))
        if channel:
            rerank_extras["retrievalChannel"] = channel
        if cat_meta.get("sku_id"):
            rerank_extras["skuId"] = cat_meta["sku_id"]
        if "has_bbox" in cat_meta:
            rerank_extras["hasBbox"] = bool(cat_meta["has_bbox"])
        blocks.append(
            {
                "type": "citation",
                "citation": {
                    "id": chunk.chunk_id or f"chunk-{source_number}",
                    "sourceNumber": source_number,
                    "title": chunk.title or chunk.item_name or "知识库片段",
                    "section": chunk.parent_title or chunk.title or "",
                    "text": (chunk.evidence_excerpt or chunk.content)[:800],
                    "documentId": chunk.document_id or chunk.item_name or chunk.title or "unknown",
                    **({"revisionId": chunk.revision_id} if chunk.revision_id else {}),
                    **relation_fields(chunk),
                    **({"pageStart": chunk.page_start, "pageEnd": chunk.page_end} if chunk.page_start else {}),
                    **rerank_extras,
                },
            }
        )
        citation = blocks[-1]["citation"]
        references.append({"number": source_number, **{
            key: citation[key] for key in ("id", "documentId", "revisionId", "pageStart", "pageEnd")
            if key in citation
        }})
    if text and references and cited_order:
        blocks[0]["citations"] = references
    if not blocks:
        blocks.append({"type": "text", "text": "未检索到可回答该问题的资料。"})
    return blocks


class KnowledgeExecutor:
    def __init__(self, settings: Settings, platform_sessions: Any = None) -> None:
        self._settings = settings
        self._platform_sessions = platform_sessions
        self._llm: Any = None
        self._embedding_cache: OrderedDict[str, tuple[float, list[float]]] = OrderedDict()
        self.last_retrieval_trace: dict[str, Any] | None = None
        self._last_channel_map: dict[str, str] = {}

    async def _citation_catalog_meta(self, chunks: list[KnowledgeChunk]) -> dict[str, dict[str, Any]]:
        if not self._platform_sessions or not chunks:
            return {}
        doc_ids = sorted({chunk.document_id for chunk in chunks if chunk.document_id})
        if not doc_ids:
            return {}
        try:
            from sqlalchemy import text

            async with self._platform_sessions() as session:
                placeholders = ", ".join(f":d{i}" for i in range(len(doc_ids)))
                params = {f"d{i}": doc_id for i, doc_id in enumerate(doc_ids)}
                rows = (await session.execute(text(f"""
                    SELECT l.document_id, l.sku_id, COUNT(a.id) AS anchor_count
                    FROM catalog_document_links l
                    JOIN knowledge_ingest_documents d ON d.id = l.document_id AND d.published_revision_id = l.revision_id
                    LEFT JOIN catalog_spec_evidence_anchors a
                      ON a.sku_id = l.sku_id AND a.document_sha256 = l.source_document_sha256
                    WHERE l.document_id IN ({placeholders}) AND l.confirmed = 1
                      AND l.access_scope IN ('public_catalog', 'owner_scoped')
                      AND (l.source_document_sha256 IS NULL OR l.source_document_sha256 = d.sha256)
                    GROUP BY l.document_id, l.sku_id
                    ORDER BY anchor_count DESC, l.sku_id ASC
                """), params)).fetchall()
            meta: dict[str, dict[str, Any]] = {}
            for doc_id, sku_id, anchor_count in rows:
                if doc_id not in meta:
                    meta[str(doc_id)] = {
                        "sku_id": str(sku_id),
                        "has_bbox": int(anchor_count or 0) > 0,
                    }
            return meta
        except Exception:
            logger.debug("knowledge.citation_catalog_meta.skipped", exc_info=True)
            return {}

    async def execute(self, payload: dict[str, Any], context: Any) -> dict[str, Any]:
        query = str(payload.get("query") or "").strip()
        await publish_progress({"step_id": "knowledge_catalog", "step": "读取已发布资料目录", "status": "running"})
        catalog = await self.catalog(context.owner_id)
        await publish_progress({"step_id": "knowledge_catalog", "step": "读取已发布资料目录", "status": "success"})
        pending = payload.get("pending_action") or {}
        if pending.get("kind") == "knowledge_scope" and not pending.get("options"):
            answer = str(payload.get("answer") or "").strip()
            if not answer:
                raise PlatformError("INVALID_INPUT", "请补充具体商品、型号或资料范围。", 400)
            query = str(pending.get("query") or query) + "\n本轮补充资料范围：" + answer
            scope = resolve_scope(query, catalog)
        elif pending.get("kind") == "knowledge_scope":
            query = str(pending.get("query") or query)
            selected_option = next((option for option in pending.get("options", []) if option["value"] == payload.get("answer")), None)
            if selected_option is None:
                raise PlatformError("STALE_INPUT", "资料选择已失效，请重新指定手册。", 409)
            revisions = selected_option["revision_ids"]
            documents = tuple(document for document in catalog if document["revision_id"] in revisions)
            if {document["revision_id"] for document in documents} != set(revisions):
                raise PlatformError("STALE_INPUT", "所选资料发布状态已变化，请重新选择。", 409)
            expected = selected_option.get("documents")
            if expected is not None and {(document["document_id"], document["revision_id"]) for document in documents} != {
                (document["document_id"], document["revision_id"]) for document in expected
            }:
                raise PlatformError("STALE_INPUT", "所选文档与处理版本关联已变化，请重新选择。", 409)
            scope = ScopeResolution("specific", documents, "user_selected")
        else:
            scope = resolve_scope(query, catalog)
        if scope.status == "missing":
            return {"blocks": [{"type": "text", "text": scope.reason}], "knowledge_scope": {"status": "missing"},
                    "evidence_status": "withheld"}
        if requires_item_scope_clarification(query, scope, catalog):
            identifier = str(uuid.uuid4())
            question = "请先指定具体商品、型号或资料范围。我目前无法确认应使用哪份资料，因此不会根据其他商品的资料生成操作步骤。"
            return {
                "status": "awaiting_input",
                "blocks": [{"type": "text", "text": question}],
                "answer_kind": "scope_clarification",
                "evidence_status": "ambiguous",
                "knowledge_scope": {"status": scope.status, "clarification_required": True},
                "interaction": {"interaction_id": identifier, "question": question, "source": "knowledge", "kind": "collect_scope"},
                "pending_action": {"kind": "knowledge_scope", "query": query, "options": []},
            }
        if scope.status == "ambiguous":
            identifier = str(uuid.uuid4())
            options = [{"value": str(uuid.uuid4()), "label": document["title"], "revision_ids": [document["revision_id"]],
                        "documents": [{"document_id": document["document_id"], "revision_id": document["revision_id"]}]} for document in scope.documents]
            question = "该型号对应多份已发布资料，请选择本次使用的手册。"
            return {"status": "awaiting_input", "evidence_status": "ambiguous", "blocks": [{"type": "options", "prompt": question,
                    "options": [{"id": option["value"], "label": option["label"]} for option in options],
                    "target": {"kind": "input", "interactionId": identifier, "interactionVersion": 1}}],
                    "interaction": {"interaction_id": identifier, "question": question, "source": "knowledge", "kind": "select_document"},
                    "pending_action": {"kind": "knowledge_scope", "query": query, "options": options}}
        await publish_progress({"step_id": "knowledge_retrieval", "step": "检索适用资料", "status": "running"})
        selected = await self.retrieve(query, owner_id=context.owner_id, revision_ids=scope.revision_ids if scope.status == "specific" else None, catalog=catalog)
        await publish_progress({"step_id": "knowledge_retrieval", "step": "检索适用资料", "status": "success"})
        if not selected:
            return {"blocks": to_blocks("", []), "evidence_status": "insufficient"}
        versioned = [chunk for chunk in selected if chunk.revision_id]
        if (scope.status == "specific" and not evidence_targets_in_scope(selected, scope.documents)) or (
            versioned and not evidence_targets_in_scope(versioned, catalog)
        ):
            raise PlatformError("KNOWLEDGE_EVIDENCE_SCOPE_MISMATCH", "检索片段未对应本次文档和处理版本，未生成答复。", 409)
        answer_query = query
        if scope.reason == "user_selected":
            answer_query = "本轮用户已选择适用资料：" + "；".join(document["title"] for document in scope.documents) + "。仅回答所选资料的范围。\n原始问题：" + query
        elif scope.status == "specific":
            answer_query = "本轮检索限定的已发布资料：" + "；".join(document["title"] for document in scope.documents) + "。文档标题仅说明本轮检索范围，不扩大原文支持的参数、接口或功能。\n原始问题：" + query
        async def validate_publication() -> None:
            if versioned or scope.status == "specific":
                current = await self.catalog(context.owner_id)
                if (versioned and not evidence_targets_in_scope(versioned, current)) or any(document not in current for document in scope.documents):
                    raise PlatformError("KNOWLEDGE_SCOPE_CHANGED", "资料或处理版本关联已变化，本次答复未发布。", 409)
                await self.check_relations(selected, context.owner_id)

        versioned_scope = bool(versioned) and len(versioned) == len(selected)
        await publish_progress({"step_id": "knowledge_answer", "step": "依据资料生成答复", "status": "running"})
        task_guidance = multi_goal_answer_guidance(query, scope, catalog, selected)
        assessment = assess(query, selected, scope.documents) if scope.status == "specific" else None
        if assessment:
            if assessment.status in {"insufficient", "withheld", "conflict"}:
                step = "资料存在冲突，暂停确定性回答" if assessment.status == "conflict" else "适用资料依据不足"
                await publish_progress({"step_id": "knowledge_answer", "step": step, "status": "error"})
                summary = assessment.summary()
                return {"blocks": [{"type": "text", "text": step + "。"}], "evidence_status": assessment.status,
                        "evidence_assessment": summary,
                        "coverage_matrix": summary["coverage_matrix"],
                        "missing_facts": summary["missing_facts"],
                        "evidence_conflicts": summary["conflicts"]}
            task_guidance += "\n" + assessment.guidance()
        scope_entities = entity_tokens_from_titles(
            [document["title"] for document in scope.documents]
            + [document.get("model_code", "") for document in scope.documents]
        ) if scope.status == "specific" else set()
        verification: dict[str, Any] = {}
        answer_blocks, fallback = await self.answer_blocks(
            answer_query,
            selected,
            context,
            guard=validate_publication if versioned_scope else None,
            task_guidance=task_guidance,
            assessment=assessment,
            entity_tokens=scope_entities,
            verification=verification,
        )
        await validate_publication()
        blocks = stable_blocks("knowledge", answer_blocks)
        if self._settings.progressive_delivery_enabled and versioned_scope:
            for index, block in enumerate(blocks):
                if block["type"] in {"citation", "figure_gallery"}:
                    continue
                await publish("content.completed" if index == 0 else "block.upsert", {
                    "block_id": block["id"], "version": 1_000_000, "order": index, "block": block}, validate_publication)
        await publish_progress({"step_id": "knowledge_fallback" if fallback else "knowledge_answer", "step": "核对资料摘录" if fallback else "依据资料生成答复", "status": "success"})
        evidence_fields: dict[str, Any] = {}
        nli_payload = verification.get("nli_verification")
        if nli_payload is not None:
            evidence_fields["nli_verification"] = nli_payload
        if assessment:
            summary = assessment.summary()
            if nli_payload is not None:
                summary["nli_verification"] = nli_payload
            evidence_fields.update({
                "evidence_assessment": summary,
                "coverage_matrix": summary["coverage_matrix"],
                "missing_facts": summary["missing_facts"],
                "evidence_conflicts": summary["conflicts"],
            })
        return {"blocks": blocks, "answer_kind": "extractive_fallback" if fallback else "model",
                **({"evidence_status": assessment.status} if assessment else {}),
                **evidence_fields,
                "knowledge_scope": {
            "status": scope.status, "revision_ids": scope.revision_ids,
        }}

    async def catalog(self, owner_id: str) -> list[dict[str, str]]:
        if self._platform_sessions is None:
            return []
        from zhanggui.knowledge.ingestion.repository import IngestionRepository

        return await IngestionRepository(self._platform_sessions).published_catalog(
            owner_id=owner_id,
            collection_name=self._settings.knowledge_ingest_collection, embedding_model=self._settings.knowledge_embedding_model,
            **({'primary_only': True} if self._settings.knowledge_governance_read_enabled else {}),
        )

    async def check_relations(self, chunks, owner_id):
        citations = [{'documentId': chunk.document_id, 'revisionId': chunk.revision_id, **relation_fields(chunk)}
                     for chunk in chunks if chunk.relation_type]
        if citations:
            async with self._platform_sessions() as session:
                await validate_relations(session, citations, owner_id=owner_id)

    async def with_figures(self, chunks, context, *, query: str = "", entity_tokens: set[str] | None = None):
        if not (self._settings.knowledge_governance_read_enabled and self._settings.knowledge_figures_enabled and self._settings.knowledge_figures_access_key and self._settings.knowledge_figures_secret_key):
            return chunks, []
        from zhanggui.knowledge.figures import gallery
        return await gallery(self._settings, IngestionRepository(self._platform_sessions), chunks, context, query=query, entity_tokens=entity_tokens)

    async def answer_blocks(self, query, chunks, context, *, guard, order=0, allow_token_delivery=True, progressive_figures=True,
                            task_guidance="", assessment=None, entity_tokens: set[str] | None = None, verification=None):
        kwargs = dict(guard=guard, order=order, allow_token_delivery=allow_token_delivery)
        if verification is not None:
            kwargs["verification"] = verification
        if assessment:
            kwargs["assessment"] = assessment
        kwargs["task_guidance"] = task_guidance
        if not (context and guard and self._settings.knowledge_governance_read_enabled and self._settings.knowledge_figures_enabled
                and self._settings.knowledge_figures_secret_key and any(chunk.page_start for chunk in chunks)):
            answer, fallback = await self.answer_with_fallback(query, chunks, **kwargs)
            citation_meta = await self._citation_catalog_meta(chunks)
            return to_blocks(answer, chunks, citation_meta=citation_meta, channel_map=self._last_channel_map), fallback
        loading = {'type': 'figure_gallery', 'id': 'knowledge:figures', 'order': order + 1, 'status': 'loading', 'figures': []}
        source = next((chunk for chunk in chunks if chunk.document_id and chunk.page_start), None)
        if source:
            loading['sourcePage'] = {'documentId': source.document_id, 'page': source.page_start}
        async def resolve():
            annotated, figures = await self.with_figures(chunks, context, query=query, entity_tokens=entity_tokens)
            if not self._settings.knowledge_async_media_patch_enabled:
                chunks[:] = annotated
            return {**loading, 'figures': figures, 'status': 'ready' if figures else 'empty'}

        enabled = self._settings.knowledge_async_media_patch_enabled
        # 候选图可能不属于最终答复。并行预取，但只发布定稿后仍被引用的图。
        async with media_patch(loading, resolve, {**loading, 'status': 'fallback'}, guard, progressive=False) as media:
            if not enabled:
                await media
            answer, fallback = await self.answer_with_fallback(query, chunks, **kwargs)
            block = await media
        blocks = to_blocks(
            answer,
            chunks,
            citation_meta=await self._citation_catalog_meta(chunks),
            channel_map=self._last_channel_map,
        )
        if not fallback and block["status"] != "empty":
            cited = {citation_key(ref) for ref in blocks[0].get("citations", [])}
            figures = [fig for fig in block.get("figures", []) if citation_key(fig.get("citation") or {}) in cited]
            if figures:
                block = {**block, "figures": figures, "status": "ready"}
                blocks.insert(1, block)
                if enabled and progressive_figures and self._settings.progressive_delivery_enabled:
                    await publish("block.upsert", {"block_id": block["id"], "order": block["order"],
                                                   "version": 2, "block": block}, guard)
        return blocks, fallback

    async def answer(self, query: str, selected: list[KnowledgeChunk], *, guard: Guard | None = None, order: int = 0,
                     allow_token_delivery: bool = True, first_text_timeout: float | None = None,
                     task_guidance: str = "") -> str:
        if self._llm is None:
            settings = self._settings.model_copy(update={"llm_model": self._settings.knowledge_llm_model}) if self._settings.knowledge_llm_model else self._settings
            self._llm = _build_llm(settings)
        llm = self._llm
        if self._settings.knowledge_llm_reasoning_effort is not None:
            llm = llm.bind(reasoning_effort=self._settings.knowledge_llm_reasoning_effort)
        prompt = prompts.ANSWER.format(context=build_context(selected), question=query, task_guidance=task_guidance)
        received_text = False
        try:
            if self._settings.knowledge_model_streaming_enabled and callable(getattr(llm, "astream", None)):
                enabled = allow_token_delivery and self._settings.progressive_delivery_enabled and self._settings.knowledge_token_delivery_enabled and guard is not None

                async def check() -> None:
                    if guard is not None:
                        await guard()

                started = time.monotonic()
                first = True
                evidence = [{"documentId": chunk.document_id, "revisionId": chunk.revision_id,
                             **relation_fields(chunk)} for chunk in selected]
                async with TextDelivery("knowledge:0", check, enabled, order, evidence=evidence) as delivery, aclosing(
                    llm.astream(prompt, config=invocation_config(version=prompt_version([prompts.ANSWER])))
                ) as stream, asyncio.timeout(first_text_timeout or None) as deadline:
                    async for chunk in stream:
                        content = getattr(chunk, "content", "")
                        text = content if isinstance(content, str) else "".join(
                            block.get("text", "") for block in content if isinstance(block, dict) and block.get("type") in {"text", "text_delta"}
                        )
                        if not text:
                            continue
                        if first:
                            received_text = True
                            deadline.reschedule(None)
                            record_knowledge_first_text((time.monotonic() - started) * 1000)
                            logger.info("ai.answer.first_text", extra={"llm_ttft_ms": round((time.monotonic() - started) * 1000, 2)})
                            first = False
                        await delivery.append(text)
                logger.info("ai.answer.stream.completed", extra={"llm_total_ms": round((time.monotonic() - started) * 1000, 2)})
                if not delivery.text.strip():
                    raise PlatformError("KNOWLEDGE_GENERATION_EMPTY", "模型未返回可用正文。", 502)
                return _strip_gateway_meta_preamble(delivery.text)
            async with asyncio.timeout(first_text_timeout or None):
                message = await llm.ainvoke(prompt, config=invocation_config(version=prompt_version([prompts.ANSWER])))
        except PlatformError:
            raise
        except TimeoutError as exc:
            if received_text:
                raise PlatformError(
                    "KNOWLEDGE_GENERATION_INTERRUPTED",
                    "模型流式回答中断，当前内容不完整；请核对任务失败状态后手动重试，本次未自动改用资料摘录。",
                    504,
                ) from exc
            raise PlatformError(
                "KNOWLEDGE_FIRST_TEXT_TIMEOUT",
                "模型首段回答等待超时；请核对任务失败状态后手动重试，本次未自动改用资料摘录。",
                504,
            ) from exc
        except Exception as exc:
            raise PlatformError("KNOWLEDGE_GENERATION_INTERRUPTED" if received_text else "KNOWLEDGE_GENERATION_FAILED", "回答生成失败，请稍后重试。", 502) from exc
        content = getattr(message, "content", message)
        if isinstance(content, list):
            content = "".join(part.get("text", "") if isinstance(part, dict) else str(part) for part in content)
        text = str(content) if content is not None else ""
        if not text.strip():
            raise PlatformError("KNOWLEDGE_GENERATION_EMPTY", "模型未返回可用正文。", 502)
        return _strip_gateway_meta_preamble(text)

    async def _verify_answer(self, answer: str, chunks: list[KnowledgeChunk], guard: Guard | None,
                             verification: dict[str, Any] | None) -> tuple[str, bool]:
        if not chunks or not self._settings.knowledge_nli_enabled:
            return answer, False
        try:
            report = await verify_answer_nli(
                answer, [str(chunk.content or "") for chunk in chunks],
                endpoint=self._settings.knowledge_nli_endpoint,
                timeout_seconds=self._settings.knowledge_nli_timeout_seconds,
            )
        except PlatformError as error:
            if verification is not None:
                verification["nli_verification"] = {
                    "engine": "unavailable", "status": "not_executed", "binding_scope": "none",
                    "gate_triggered": False, "reason_code": error.code,
                }
            raise
        except Exception as error:
            logger.warning("knowledge.nli.unavailable", extra={"exception_type": type(error).__name__})
            if verification is not None:
                verification["nli_verification"] = {
                    "engine": "unavailable", "status": "not_executed", "binding_scope": "none",
                    "gate_triggered": False, "reason_code": "KNOWLEDGE_NLI_UNAVAILABLE",
                }
            raise PlatformError("KNOWLEDGE_NLI_UNAVAILABLE", "无法完成原文核对，已停止发布生成答复。", 502) from error
        conflict = any(v.label == "contradiction" and v.score >= 0.85 for v in report.verdicts)
        if verification is not None:
            binding_scope = (
                "not_applicable" if not report.verdicts
                else "explicit" if all(verdict.cited_indices for verdict in report.verdicts)
                else "candidate_pool"
            )
            payload = {**report.to_dict(), "status": "conflict" if conflict else "checked",
                       "binding_scope": binding_scope, "gate_triggered": conflict}
            if conflict:
                # 不在核验详情中再次展示已被否决的生成正文。
                payload.update(gate_action="extractive_fallback", verdicts=[])
            verification["nli_verification"] = payload
        if conflict:
            raise PlatformError("KNOWLEDGE_NLI_CONFLICT", "生成内容与原文存在冲突，未发布该结论。", 502)
        if guard:
            await guard()
        return answer, False

    async def answer_with_fallback(self, query: str, selected: list[KnowledgeChunk], *, guard: Guard | None = None,
                                   order: int = 0, allow_token_delivery: bool = True, task_guidance: str = "",
                                   assessment=None, repair_citations: bool = True, verification=None) -> tuple[str, bool]:
        if assessment or self._settings.knowledge_nli_enabled:
            allow_token_delivery = False
        try:
            deadline = time.monotonic() + self._settings.inference_timeout_seconds
            reason = None
            for attempt in range(1 + int(bool(assessment) and repair_citations)):
                remaining = deadline - time.monotonic()
                if remaining <= 0:
                    break
                try:
                    async with asyncio.timeout(remaining):
                        if attempt and guard:
                            await guard()
                        answer = await self.answer(query, selected, guard=guard, order=order,
                            allow_token_delivery=allow_token_delivery, first_text_timeout=self._settings.knowledge_first_text_timeout_seconds,
                            task_guidance=task_guidance if not attempt else task_guidance + "\n上次引用未通过校验。请仅使用此次提供的原证据，"
                            "逐项重新回答，每条事实紧跟一个或多个 [数字] 引用。只回答有直接依据的项目，其余明确写资料不足。")
                except TimeoutError as error:
                    raise PlatformError("KNOWLEDGE_GENERATION_INTERRUPTED", "知识回答已超过执行时限。", 504) from error
                reason = None
                if assessment:
                    reason, detail = assessment.citation_diagnostic(answer, len(selected))
                    logger.info("knowledge.answer.citation_check", extra={"attempt": attempt + 1,
                                "reason": reason or "verified", "citation_detail": detail})
                if reason is None:
                    if assessment and guard:
                        await guard()
                    return await self._verify_answer(answer, selected, guard, verification)
                if attempt >= int(bool(assessment) and repair_citations):
                    repaired = repair_answer_citations(answer, selected, assessment=assessment)
                    repaired_reason, repaired_detail = assessment.citation_diagnostic(repaired, len(selected))
                    if repaired_reason is None:
                        logger.info("knowledge.answer.citefix_repaired", extra={"citation_detail": repaired_detail})
                        if guard:
                            await guard()
                        return await self._verify_answer(repaired, selected, guard, verification)
            if time.monotonic() >= deadline:
                raise PlatformError("KNOWLEDGE_GENERATION_INTERRUPTED", "知识回答已超过执行时限。", 504)
            if guard:
                await guard()
            raise PlatformError(
                "KNOWLEDGE_CITATION_UNVERIFIED",
                "回答引用未能对应适用资料，请缩小问题范围。",
                422,
                details={"answer": locals().get("answer") or "", "citation_reason": reason},
            )
        except PlatformError as error:
            budget_exhausted = error.status_code == 422 and error.code in {"AI_TOKEN_LIMIT", "AI_MODEL_CALL_LIMIT"}
            if (error.code in {"KNOWLEDGE_FIRST_TEXT_TIMEOUT", "KNOWLEDGE_GENERATION_INTERRUPTED"}
                or (error.status_code != 502 and not budget_exhausted)
                or not self._settings.knowledge_extractive_fallback_enabled or guard is None
                or not selected or any(not chunk.document_id or not chunk.revision_id or not chunk.content.strip() for chunk in selected)):
                raise
            await guard()
            record_knowledge_fallback(error.code)
            logger.warning("knowledge.answer.extractive_fallback", extra={"error_code": error.code})
            conflict = error.code == "KNOWLEDGE_NLI_CONFLICT"
            reason = ("模型预算不足" if budget_exhausted else "生成内容与原文存在冲突" if conflict else "内容核对未完成"
                      if error.code == "KNOWLEDGE_NLI_UNAVAILABLE" else "回答生成暂不可用")
            await publish_progress({"step_id": "knowledge_answer", "step": reason + "，改为资料摘录", "status": "error"})
            await publish_progress({"step_id": "knowledge_fallback", "step": "核对资料摘录", "status": "running"})
            excerpts = []
            for index, chunk in enumerate(selected[:3], 1):
                original = chunk.evidence_excerpt if chunk.evidence_excerpt and chunk.evidence_excerpt in chunk.content else chunk.content
                suffix = "（摘录已截断，请查看原文）" if len(original) > 800 else ""
                scope_label = f"（{'勘误' if chunk.relation_type == 'errata' else '补充'}，适用范围：{chunk.effective_scope or '资料未限定'}）" if chunk.relation_type else ''
                # 编号独立成行。原件自带的编号按字面量展示，不能充当本次系统引用。
                literal = f"{chunk.title or '资料'}{scope_label}\n{original[:800]}{suffix}"
                literal = re.sub(r"(?<!\\)(?=[\[【［]\d{1,6}[\]】］])", r"\\", literal)
                excerpts.append(f"[{index}] {literal}")
            return f"【仅原文摘录】{reason}。以下摘录不代表完整排查结论或业务资格。\n\n" + "\n\n".join(excerpts), True

    async def retrieve(self, query: str, *, owner_id: str, revision_ids: list[str] | None = None, model_code: str = "", catalog: list[dict[str, str]] | None = None, _split_goals: bool = True, _goal_anchor_query: str | None = None) -> list[KnowledgeChunk]:
        if not query:
            raise PlatformError("QUERY_EMPTY", "查询内容不能为空。", 400)
        if revision_ids == []:
            return []
        # 调用方指定的型号和修订只能缩小本次读取范围。
        current = await self.catalog(owner_id)
        if catalog is None:
            catalog = current
        else:
            allowed = {(doc["document_id"], doc["revision_id"]) for doc in current}
            catalog = [doc for doc in catalog if (doc["document_id"], doc["revision_id"]) in allowed]
        if not catalog:
            return []
        if model_code and revision_ids is not None:
            catalog = scoped_catalog(catalog, [document for document in catalog if document["revision_id"] in revision_ids], model_code)
        scope = resolve_scope(query, catalog)
        if scope.status == "missing":
            return []
        if scope.status == "ambiguous":
            if revision_ids is None:
                return []
            scope = ScopeResolution("specific", tuple(document for document in scope.documents if document["revision_id"] in revision_ids), "approved_scope")
            if not scope.documents:
                return []
        if scope.status == "specific":
            revision_ids = scope.revision_ids if revision_ids is None else [revision for revision in revision_ids if revision in scope.revision_ids]
            if not revision_ids:
                return []
        goals = retrieval_goals(query, scope, catalog) if _split_goals and self._settings.knowledge_hybrid_retrieval_enabled else []
        if goals and all(set(revisions) <= set(revision_ids or []) for _, revisions in goals):
            async def retrieve_goal(question, revisions):
                return await self.retrieve(question, owner_id=owner_id, revision_ids=revisions, model_code=model_code, catalog=catalog,
                                            _split_goals=False, _goal_anchor_query=question)
            try:
                async with asyncio.timeout(self._settings.inference_timeout_seconds):
                    async with asyncio.TaskGroup() as group:
                        tasks = [group.create_task(retrieve_goal(question, revisions)) for question, revisions in goals]
                selected = interleave_evidence([task.result() for task in tasks], self._settings.knowledge_top_k)
                logger.info("knowledge.retrieval.multi_goal", extra={"goal_count": len(goals),
                    "covered_goals": sum(bool(task.result()) for task in tasks), "selected_count": len(selected)})
                return _truncate_context(selected, self._settings.knowledge_max_context_chars)
            except Exception:
                logger.warning("knowledge.retrieval.multi_goal_fallback")
        search_query = semantic_query(query, scope)
        if _goal_anchor_query is not None and revision_ids is not None and len(revision_ids) <= 2:
            scoped_titles = [document["title"] for document in catalog if document["revision_id"] in revision_ids]
            if scoped_titles:
                search_query = " ".join([search_query, *scoped_titles])
        search_query = expand_technical_query(search_query)
        if not self._settings.siliconflow_key:
            raise PlatformError("CONFIGURATION_REQUIRED", "缺少 SILICONFLOW_API_KEY 配置。", 503)

        ingested = KnowledgeVectorStore(self._settings, ingestion=True)
        native = KnowledgeVectorStore(self._settings, ingestion=True) if self._settings.knowledge_native_bm25_enabled else None
        try:
            revisions = sorted({document["revision_id"] for document in catalog})
            if not revisions:
                return []
            if revision_ids is not None:
                revisions = [revision for revision in revisions if revision in revision_ids]
                if not revisions:
                    return []
            async def available(vector_store: KnowledgeVectorStore, needed: bool) -> bool:
                return needed and await blocking_io(vector_store.has_collection)

            with measurement("knowledge_preparation_ms"):
                try:
                    async with asyncio.TaskGroup() as group:
                        ingested_ready = group.create_task(available(ingested, bool(revisions)))
                        embedding = group.create_task(self._embed(search_query))
                except* PlatformError as errors:
                    raise errors.exceptions[0]
            has_ingested = ingested_ready.result()
            if not has_ingested:
                raise PlatformError(
                    "KNOWLEDGE_UNAVAILABLE", "知识库集合尚未建立，请先完成文档导入。", 503
                )
            vectors = embedding.result()
            candidates: list[KnowledgeChunk] = []
            async def search(vector_store: KnowledgeVectorStore, enabled: bool, **filters: Any) -> list[KnowledgeChunk]:
                if not enabled:
                    return []
                with observation_span("knowledge.retrieve", step_id="published" if filters else "legacy", item_count=self._settings.knowledge_candidate_k):
                    return await blocking_io(vector_store.search, vectors, limit=self._settings.knowledge_candidate_k, **filters)

            retrieval_started = time.monotonic()
            degraded_reason: str | None = None

            async def sparse_search() -> list[KnowledgeChunk]:
                nonlocal degraded_reason
                if native is None or not self._settings.knowledge_hybrid_retrieval_enabled or not has_ingested or not revisions:
                    return []
                try:
                    sparse_query = technical_query_terms(_goal_anchor_query) if _goal_anchor_query is not None else ""
                    return await blocking_io(native.search_bm25, sparse_query or search_query, revision_ids=revisions,
                                             limit=self._settings.knowledge_candidate_k)
                except Exception as error:
                    degraded_reason = f"bm25_{type(error).__name__}"
                    logger.warning("knowledge.bm25.dense_fallback", extra={"error_type": type(error).__name__})
                    return []

            try:
                async with asyncio.TaskGroup() as group:
                    published_hits = group.create_task(search(ingested, has_ingested, revision_ids=revisions))
                    sparse_hits = group.create_task(sparse_search())
            except* PlatformError as errors:
                raise errors.exceptions[0]
            if has_ingested:
                hits = published_hits.result()
                documents = [document for document in catalog if document["revision_id"] in revisions]
                accepted = [chunk for chunk in hits if evidence_in_scope([chunk], documents)]
                if len(accepted) != len(hits):
                    logger.warning("knowledge.scope.discarded", extra={"discarded_count": len(hits) - len(accepted)})
                candidates.extend(accepted)
            candidates.sort(key=lambda chunk: chunk.score, reverse=True)
            candidates = candidates[:self._settings.knowledge_candidate_k]
            # 只有标题、正文近乎为空的切片没有回答价值，先剔除再重排，避免占用预算。
            candidates = [
                chunk
                for chunk in candidates
                if len(chunk.content) >= self._settings.knowledge_min_chunk_chars
                and chunk.score >= self._settings.knowledge_min_score
            ]
            dense_fallback_candidates = list(candidates)
            fused = False
            sparse_anchor = None
            lexical_candidates = []
            candidate_additions = 0
            profile = classify_retrieval_query(
                query,
                base_rrf_k=self._settings.knowledge_rrf_k,
                base_sparse_weight=self._settings.knowledge_rrf_sparse_weight,
            )
            if self._settings.knowledge_hybrid_retrieval_enabled:
                scoped = bool(revisions)
                with measurement("knowledge_lexical_ms"):
                    if native is not None:
                        documents = [document for document in catalog if document["revision_id"] in revisions]
                        lexical_candidates = [chunk for chunk in sparse_hits.result()
                            if evidence_in_scope([chunk], documents) and len(chunk.content) >= self._settings.knowledge_min_chunk_chars]
                    else:
                        scope_entities = entity_tokens_from_titles(
                            [d["title"] for d in catalog if d["revision_id"] in revisions]
                            + [d.get("model_code", "") for d in catalog if d["revision_id"] in revisions]
                        ) if scoped else set()
                        lexical_candidates = lexical_rank(search_query, candidates, exclude_terms=scope_entities) if scoped else []
                if lexical_candidates:
                    candidate_limit = self._settings.knowledge_candidate_k + self._settings.knowledge_hybrid_sparse_additions
                    if self._settings.knowledge_rerank_budget_enabled:
                        candidate_limit = min(candidate_limit, self._settings.knowledge_rerank_max_windows)
                    candidate_limit = max(candidate_limit, len(dense_fallback_candidates))
                    candidates = fuse_candidate_union(
                        candidates,
                        lexical_candidates,
                        limit=candidate_limit,
                        max_sparse_additions=self._settings.knowledge_hybrid_sparse_additions,
                        rrf_k=profile.rrf_k,
                        sparse_weight=profile.sparse_weight,
                        dense_weight=profile.dense_weight,
                    )
                    fused = True
                    candidate_additions = max(0, len(candidates) - len(dense_fallback_candidates))
                    if _goal_anchor_query is not None and technical_query_terms(_goal_anchor_query):
                        sparse_anchor = next((chunk for chunk in lexical_candidates if chunk_key(chunk) in {chunk_key(item) for item in candidates}), None)
                logger.info("knowledge.retrieval.fused", extra={
                    "retrieval_strategy": profile.strategy,
                    "strategy_reason": profile.reason,
                    "dense_candidates": len(dense_fallback_candidates), "candidate_count": len(candidates),
                    "lexical_candidates": len(lexical_candidates), "secondary_additions": candidate_additions,
                    "fusion": ("dense_native_bm25_union_rrf" if native is not None else "dense_lexical_union_rrf") if fused else "dense_only",
                    "rrf_k": profile.rrf_k, "dense_weight": profile.dense_weight, "sparse_weight": profile.sparse_weight,
                    "degraded_reason": degraded_reason,
                    "lexical_scope": "published_revisions" if scoped else "no_published_revisions",
                })
            if self._settings.knowledge_governance_read_enabled and self._settings.knowledge_relations_enabled and candidates:
                parents = {chunk.document_id: chunk.revision_id for chunk in candidates}
                links = await IngestionRepository(self._platform_sessions).list_active_supplements(list(parents), owner_id=owner_id,
                    collection_name=self._settings.knowledge_ingest_collection, embedding_model=self._settings.knowledge_embedding_model)
                if links:
                    hits = await search(ingested, True, revision_ids=sorted({link.revision_id for link in links}))
                    seen = set()
                    governance_fallback: list[KnowledgeChunk] = []
                    for link in sorted(links, key=lambda item: -item.priority):
                        for chunk in hits:
                            if (chunk.document_id, chunk.revision_id) == (link.source_doc_id, link.revision_id) and chunk.content.strip() and chunk.chunk_id not in seen:
                                related = replace(chunk, relation_type=link.relation_type, target_document_id=link.target_doc_id,
                                    target_revision_id=parents[link.target_doc_id], effective_scope=link.effective_scope)
                                candidates.append(related)
                                governance_fallback.append(related)
                                seen.add(chunk.chunk_id)
                    if fused:
                        dense_fallback_candidates.extend(governance_fallback)
            scope_entities = entity_tokens_from_titles(
                [d["title"] for d in catalog if d["revision_id"] in revisions]
                + [d.get("model_code", "") for d in catalog if d["revision_id"] in revisions]
            ) if revisions else set()
            # Filter out pure page-header / product-label boilerplate & Table-of-Contents chunks
            # BEFORE reranking so they cannot crowd out real specification tables or diagram pages.
            if candidates:
                non_label = [
                    c for c in candidates
                    if not (scope_entities and is_low_info_label_chunk(c.content, scope_entities))
                    and not is_toc_or_index_chunk(c.content)
                ]
                if non_label:
                    candidates = non_label
            # Verified Figure-Asset Evidence Fallback: when a scoped document has 0 text vectors
            # (e.g. curve/diagram PDFs like IRM-20-24) or the query asks for a diagram/curve/trend,
            # synthesize a real KnowledgeChunk from active knowledge_figure_assets.
            had_text_candidates = bool(candidates)
            if self._platform_sessions and revisions and (not candidates or re.search(r"图|示意|曲线|趋势|面板|按键|接线|结构|覆盖|减额|特性", query)):
                try:
                    from sqlalchemy import text as sa_text
                    async with self._platform_sessions() as fdb:
                        ph = ", ".join(f":r{i}" for i in range(len(revisions)))
                        fparams = {f"r{i}": r for i, r in enumerate(revisions)}
                        fig_rows = (await fdb.execute(sa_text(
                            f"SELECT id, document_id, revision_id, page_number, caption, width, height "
                            f"FROM knowledge_figure_assets WHERE status='active' AND revision_id IN ({ph}) "
                            f"ORDER BY page_number"
                        ), fparams)).fetchall()
                    doc_title_map = {d["document_id"]: d["title"] for d in catalog}
                    existing_pages = {(c.document_id, c.page_start) for c in candidates}
                    allowed_pairs = {(doc["document_id"], doc["revision_id"]) for doc in catalog}
                    for fid, fdoc, frev, fpage, fcap, fw, fh in fig_rows:
                        if (fdoc, frev) not in allowed_pairs:
                            continue
                        if not candidates or (str(fdoc), int(fpage)) not in existing_pages:
                            dtitle = doc_title_map.get(str(fdoc), "")
                            candidates.append(KnowledgeChunk(
                                chunk_id=f"fig:{fid}",
                                document_id=str(fdoc),
                                revision_id=str(frev),
                                title=dtitle or "已登记图示",
                                parent_title=f"图示 · 第 {fpage} 页",
                                item_name=dtitle or "已登记图示",
                                page_start=int(fpage),
                                page_end=int(fpage),
                                content=f"[已登记图示 · 第 {fpage} 页] {fcap}",
                                score=0.85,
                            ))
                    # Spec-anchor fallback when a scoped document still has 0 text chunks (e.g. MinIO flagship manuals).
                    if not had_text_candidates:
                        doc_ids = [d["document_id"] for d in catalog if d["revision_id"] in revisions]
                        if doc_ids:
                            dph = ", ".join(f":d{i}" for i in range(len(doc_ids)))
                            dparams = {f"d{i}": d for i, d in enumerate(doc_ids)}
                            async with self._platform_sessions() as adb:
                                arows = (await adb.execute(sa_text(
                                    f"SELECT a.document_sha256, a.page_number, a.matched_text "
                                    f"FROM catalog_spec_evidence_anchors a "
                                    f"JOIN knowledge_ingest_documents d ON d.id = a.document_sha256 "
                                    f"WHERE a.document_sha256 IN ({dph}) AND a.matched_text IS NOT NULL "
                                    f"AND (a.revision_id IS NULL OR a.revision_id = d.published_revision_id) "
                                    f"AND EXISTS (SELECT 1 FROM catalog_document_links l WHERE l.sku_id = a.sku_id "
                                    f"AND l.document_id = d.id AND l.revision_id = d.published_revision_id AND l.confirmed = 1 "
                                    f"AND l.access_scope IN ('public_catalog', 'owner_scoped') AND l.source_document_sha256 = d.sha256) "
                                    f"ORDER BY a.page_number LIMIT 40"
                                ), dparams)).fetchall()
                            by_page: dict[tuple[str, int], list[str]] = {}
                            for adoc, apage, atext in arows:
                                by_page.setdefault((str(adoc), int(apage or 1)), []).append(str(atext).strip())
                            rev_by_doc = {d["document_id"]: d["revision_id"] for d in catalog if d["revision_id"] in revisions}
                            for (adoc, apage), texts in by_page.items():
                                frev = rev_by_doc.get(adoc, "")
                                if not frev:
                                    continue
                                dtitle = doc_title_map.get(adoc, "")
                                candidates.append(KnowledgeChunk(
                                    chunk_id=f"anchor:{adoc[:12]}:p{apage}",
                                    document_id=adoc,
                                    revision_id=frev,
                                    title=dtitle or "规格证据锚点",
                                    parent_title=f"已核验规格 · 第 {apage} 页",
                                    item_name=dtitle or "规格证据锚点",
                                    page_start=apage,
                                    page_end=apage,
                                    content="\n".join(texts)[:1200],
                                    score=0.88,
                                ))
                except Exception:
                    logger.debug("knowledge.figure_fallback.skipped", exc_info=True)
            rank_trace: dict[str, str] = {}
            filtered = await self._rerank(
                search_query,
                candidates,
                fallback_chunks=dense_fallback_candidates if fused else None,
                sparse_fallback_chunks=lexical_candidates if fused else None,
                sparse_anchor=sparse_anchor,
                trace=rank_trace,
            )
            filtered = prefer_goal_evidence(filtered, lexical_candidates, _goal_anchor_query, self._settings.knowledge_top_k)
            self.last_retrieval_trace = {
                "retrieval_strategy": profile.strategy,
                "strategy_reason": profile.reason,
                "recall_counts": {
                    "dense": len(dense_fallback_candidates),
                    "sparse": len(lexical_candidates),
                    "fused": len(candidates),
                },
                "rrf_k": profile.rrf_k,
                "weights": {"dense": profile.dense_weight, "sparse": profile.sparse_weight},
                "degraded_reason": degraded_reason,
                "reranker_status": rank_trace.get("status", "empty"),
                "reranker_fallback": rank_trace.get("fallback"),
                "final_evidence_count": len(filtered),
                "elapsed_ms": int((time.monotonic() - retrieval_started) * 1000),
            }
            if not filtered:
                logger.info("knowledge.no_evidence", extra={"candidate_count": len(candidates), "selected_count": 0})
                return []

            pre_expand_count = len(filtered)
            is_procedural = bool(re.search(r"如何|怎么|步骤|怎样|how to", query, re.IGNORECASE))
            has_short_chunks = any(len(c.content) < 350 for c in filtered)
            expand_extra = 3 if (is_procedural or has_short_chunks) else 1
            filtered = section_context(
                filtered,
                candidates,
                self._settings.knowledge_top_k + expand_extra,
                self._settings.knowledge_max_context_chars,
                max_page_distance=2 if is_procedural else 1,
                max_per_anchor=2 if (is_procedural or has_short_chunks) else 1,
            )
            if is_procedural and len(filtered) > pre_expand_count:
                step_re = re.compile(r"(?:^|\n)\s*[1-3][\.\、\s]+[^\n]{6,}")
                filtered[pre_expand_count:] = sorted(
                    filtered[pre_expand_count:],
                    key=lambda c: (0 if step_re.search(c.content or "") else 1),
                )
            self.last_retrieval_trace["parent_child_expanded_count"] = max(0, len(filtered) - pre_expand_count)
            selected = _truncate_context(filtered, self._settings.knowledge_max_context_chars)
            self.last_retrieval_trace["final_evidence_count"] = len(selected)
            logger.info("knowledge.context.selected", extra={
                "candidate_count": len(candidates), "selected_count": len(selected),
                "context_chars": len(build_context(selected)),
            })
            return selected
        finally:
            await blocking_io(ingested.close)
            if native is not None:
                await blocking_io(native.close)

    async def _embed(self, query: str) -> list[float]:
        cache_key = hashlib.sha256(query.encode("utf-8")).hexdigest()
        now = time.monotonic()
        cached = self._embedding_cache.get(cache_key)
        if cached is not None and now < cached[0]:
            self._embedding_cache.move_to_end(cache_key)
            logger.info("knowledge.embedding.cache_hit")
            return list(cached[1])
        # 知识库集合由 BGE-M3 建库，查询必须使用同一模型，否则向量空间不兼容。
        provider = SiliconFlowEmbeddings(
            self._settings.model_copy(
                update={"embedding_model": self._settings.knowledge_embedding_model}
            )
        )
        vector = (await provider.embed([query]))[0]
        if self._settings.knowledge_embedding_cache_ttl_seconds:
            self._embedding_cache[cache_key] = (time.monotonic() + self._settings.knowledge_embedding_cache_ttl_seconds, list(vector))
            self._embedding_cache.move_to_end(cache_key)
            while len(self._embedding_cache) > 128:
                self._embedding_cache.popitem(last=False)
        return vector

    @timed("knowledge_rerank_phase_ms")
    async def _rerank(
        self,
        query: str,
        chunks: list[KnowledgeChunk],
        *,
        retrieval_order: bool = False,
        fallback_chunks: list[KnowledgeChunk] | None = None,
        sparse_fallback_chunks: list[KnowledgeChunk] | None = None,
        sparse_anchor: KnowledgeChunk | None = None,
        trace: dict[str, str] | None = None,
    ) -> list[KnowledgeChunk]:
        """交叉编码器精排；融合失败时保留 dense 基线和一个 sparse 锚点。"""
        if self._settings.knowledge_rerank_budget_enabled:
            candidate_limit = self._settings.knowledge_candidate_k + 2
            if self._settings.knowledge_hybrid_retrieval_enabled:
                candidate_limit += self._settings.knowledge_hybrid_sparse_additions
            bounded = bounded_candidates(chunks, min(candidate_limit, self._settings.knowledge_rerank_max_windows))
            if len(bounded) < len(chunks):
                logger.info("knowledge.rerank.candidates_bounded", extra={"input_count": len(chunks), "candidate_count": len(bounded)})
            chunks = bounded
        if len(chunks) <= 1:
            if trace is not None:
                trace["status"] = "single" if chunks else "empty"
            return chunks
        try:
            if self._settings.knowledge_rerank_budget_enabled:
                async with asyncio.timeout(self._settings.knowledge_rerank_timeout_seconds):
                    ranked = await self._rank_chunks(query, chunks)
            else:
                ranked = await self._rank_chunks(query, chunks)
            if trace is not None:
                trace["status"] = "applied" if ranked else "empty"
            return ranked
        except (PlatformError, TimeoutError) as error:
            fallback = "dense_baseline" if fallback_chunks is not None else "retrieval_order" if retrieval_order else "vector_score"
            if fallback_chunks is not None and sparse_fallback_chunks and self._settings.knowledge_hybrid_sparse_additions:
                fallback = "dense_plus_sparse_anchor"
            if trace is not None:
                trace.update(status="fallback", fallback=fallback)
            logger.warning("knowledge.rerank.fallback", extra={
                "error_code": error.code if isinstance(error, PlatformError) else "RERANK_BUDGET_EXCEEDED",
                "fallback": fallback, "candidate_count": len(chunks),
            })
            # 已被目录页、低信息页过滤或预算裁掉的证据不能在降级时重新进入。
            admitted = {chunk_key(chunk) for chunk in chunks}
            fallback_candidates = ([chunk for chunk in fallback_chunks if chunk_key(chunk) in admitted]
                                   if fallback_chunks is not None else chunks)
            if not fallback_candidates:
                if trace is not None:
                    trace["fallback"] = "retrieval_order"
                return self.select_ranked(chunks, [(len(chunks) - i) / len(chunks) for i in range(len(chunks))])
            scores = (
                [chunk.score for chunk in fallback_candidates]
                if fallback_chunks is not None or not retrieval_order
                else [(len(fallback_candidates) - index) / len(fallback_candidates)
                      for index, _ in enumerate(fallback_candidates)]
            )
            ranked_fallback = self.select_ranked(fallback_candidates, scores)
            if sparse_fallback_chunks and fallback_chunks is not None and self._settings.knowledge_hybrid_sparse_additions:
                sparse_candidates = []
                seen = set()
                for candidate in sparse_fallback_chunks:
                    key = chunk_key(candidate)
                    if key not in admitted or key in seen:
                        continue
                    seen.add(key)
                    sparse_candidates.append(candidate)
                if sparse_anchor is not None:
                    anchor_key = chunk_key(sparse_anchor)
                    sparse_candidates.sort(key=lambda candidate: chunk_key(candidate) != anchor_key)
                if sparse_candidates:
                    sparse_limit = min(
                        1,
                        self._settings.knowledge_hybrid_sparse_additions,
                        max(0, self._settings.knowledge_top_k - 1),
                    )
                    if not sparse_limit:
                        return ranked_fallback
                    reserved = sparse_candidates[:sparse_limit]
                    reserved_keys = {chunk_key(chunk) for chunk in reserved}
                    # 预留一个词法位置，同时保留向量基线的首条结果。
                    if reserved_keys.intersection(chunk_key(chunk) for chunk in ranked_fallback):
                        return ranked_fallback
                    return ranked_fallback[:self._settings.knowledge_top_k - sparse_limit] + reserved
            return ranked_fallback

    def select_ranked(self, chunks, scores):
        boosts = {'errata': .18, 'supplements': .12}
        ordered = sorted(zip(chunks, scores, strict=True), key=lambda pair: -(pair[1] + boosts.get(pair[0].relation_type, 0)))
        # 先按分数和原始顺序排好，再预留补充资料席位，预留不改变入选项的相对名次。
        ranked = []
        seen = set()
        for chunk, _ in ordered:
            key = chunk_key(chunk)
            if key not in seen:
                ranked.append(chunk)
                seen.add(key)
        limit = self._settings.knowledge_top_k
        return bounded_candidates(ranked, limit) if limit > 1 else ranked[:limit]

    async def _rank_chunks(self, query: str, chunks: list[KnowledgeChunk]) -> list[KnowledgeChunk]:
        if self._settings.knowledge_rerank_budget_enabled:
            candidate_limit = self._settings.knowledge_candidate_k + 2
            if self._settings.knowledge_hybrid_retrieval_enabled:
                candidate_limit += self._settings.knowledge_hybrid_sparse_additions
            chunks = bounded_candidates(chunks, min(candidate_limit, self._settings.knowledge_rerank_max_windows))
        if len(chunks) <= 1:
            return chunks
        windows = budgeted_windows(query, chunks, self._settings.knowledge_rerank_max_windows,
                                   self._settings.knowledge_rerank_windows_per_chunk) if self._settings.knowledge_rerank_budget_enabled else rerank_windows(chunks)
        logger.info("knowledge.rerank.prepared", extra={
            "candidate_count": len(chunks), "window_count": len(windows),
            "budget_enabled": self._settings.knowledge_rerank_budget_enabled,
        })
        scores: dict[int, float] = {}
        excerpts: dict[int, str] = {}
        reranker = SiliconFlowReranker(self._settings)
        batch_size = self._settings.rerank_max_documents
        semaphore = asyncio.Semaphore(self._settings.knowledge_rerank_concurrency)

        async def rank(offset: int) -> tuple[list[tuple[int, str]], list[tuple[int, float]]]:
            batch = windows[offset:offset + batch_size]
            async with semaphore:
                ranked = await reranker.rerank(query, [content for _, content in batch], len(batch))
            return batch, ranked

        async with (reranker if hasattr(reranker, "__aenter__") else nullcontext(reranker)):
            try:
                async with asyncio.TaskGroup() as group:
                    tasks = [group.create_task(rank(offset)) for offset in range(0, len(windows), batch_size)]
            except* PlatformError as errors:
                raise errors.exceptions[0]
            except* TimeoutError as errors:
                raise errors.exceptions[0]
        for task in tasks:
            batch, ranked = task.result()
            for index, score in ranked:
                parent = batch[index][0]
                if score > scores.get(parent, float("-inf")):
                    scores[parent] = score
                    excerpts[parent] = batch[index][1]
        ordered = sorted(scores, key=lambda index: (-scores[index], index))
        ranked = self.select_ranked([replace(chunks[index], score=scores[index], evidence_excerpt=excerpts[index]) if len(chunks[index].content) > 512 else replace(chunks[index], score=scores[index])
                                  for index in ordered], [scores[index] for index in ordered])
        # Demote Table-of-Contents / index chunks below substantive body chunks so TOC never steals slot #1.
        body = [c for c in ranked if not is_toc_or_index_chunk(c.content)]
        toc = [c for c in ranked if is_toc_or_index_chunk(c.content)]
        return (body + toc)[:self._settings.knowledge_top_k] if body else ranked
