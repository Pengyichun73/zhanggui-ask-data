"""知识库 Milvus 检索。

复用旧智库已建好的 `kb_chunks` 集合（BGE-M3 dense + sparse），只做只读检索。
不负责解析、切片、入库；这些属于离线导入流水线，不能混进请求路径。
"""

from dataclasses import dataclass
import math
import time
from typing import Any

from zhanggui.core.config import Settings
from zhanggui.core.errors import PlatformError
from zhanggui.core.performance import timed


@dataclass(frozen=True, slots=True)
class KnowledgeChunk:
    chunk_id: str
    content: str
    title: str
    parent_title: str
    item_name: str
    score: float
    document_id: str = ""
    page_start: int | None = None
    page_end: int | None = None
    revision_id: str = ""
    evidence_excerpt: str = ""
    relation_type: str = ""
    target_document_id: str = ""
    target_revision_id: str = ""
    effective_scope: str | None = None
    figure_directory: tuple[str, ...] = ()


class KnowledgeVectorStore:
    def __init__(self, settings: Settings, *, ingestion: bool = False) -> None:
        self._uri = settings.milvus_uri
        self._collection = settings.knowledge_ingest_collection if ingestion else settings.knowledge_chunks_collection
        self._ingestion = ingestion
        self._timeout = settings.analytics_query_timeout_seconds
        self._bm25_collection = settings.knowledge_native_bm25_collection
        self._bm25_timeout = settings.knowledge_native_bm25_timeout_seconds
        self._client: Any | None = None

    @property
    def client(self) -> Any:
        if self._client is None:
            try:
                from pymilvus import MilvusClient
            except ImportError as exc:  # pragma: no cover
                raise PlatformError(
                    "DEPENDENCY_UNAVAILABLE", "缺少 pymilvus 依赖，请安装 analytics extra。", 503
                ) from exc
            self._client = MilvusClient(uri=self._uri, timeout=self._timeout)
        return self._client

    def close(self) -> None:
        if self._client is not None:
            close = getattr(self._client, "close", None)
            if callable(close):
                close()
            self._client = None

    def has_collection(self) -> bool:
        try:
            return bool(self.client.has_collection(collection_name=self._collection))
        except Exception as exc:  # noqa: BLE001
            raise PlatformError(
                "KNOWLEDGE_UNAVAILABLE", "知识库向量服务不可用。", 503
            ) from exc

    @timed("milvus_ms")
    def search(
        self,
        vector: list[float],
        *,
        limit: int,
        item_names: list[str] | None = None,
        sparse_vector: dict[int, float] | None = None,
        revision_ids: list[str] | None = None,
    ) -> list[KnowledgeChunk]:
        if not vector:
            return []
        if not self._ingestion and revision_ids is not None:
            return []
        filter_expr = ""
        if self._ingestion:
            if not revision_ids:
                return []
            filter_expr = "revision_id in [" + ",".join(_quote(value) for value in revision_ids) + "]"
        if item_names:
            quoted = ", ".join(_quote(value) for value in item_names)
            item_filter = f"item_name in [{quoted}]"
            filter_expr = f"({filter_expr}) and ({item_filter})" if filter_expr else item_filter
        try:
            results = self._search(vector, limit, filter_expr, sparse_vector)
        except Exception as exc:  # noqa: BLE001
            raise PlatformError("KNOWLEDGE_UNAVAILABLE", "知识库检索失败。", 503) from exc
        if not results:
            return []

        chunks: list[KnowledgeChunk] = []
        for hit in results[0]:
            entity = hit.get("entity") or {}
            if self._ingestion and (not entity.get("document_id") or not entity.get("chunk_id") or entity.get("revision_id") not in revision_ids):
                continue
            content = str(entity.get("content") or "").strip()
            if not content:
                continue
            chunks.append(
                KnowledgeChunk(
                    chunk_id=str(entity.get("chunk_id") or ""),
                    content=content,
                    title=str(entity.get("title") or ""),
                    parent_title=str(entity.get("parent_title") or ""),
                    item_name=str(entity.get("item_name") or ""),
                    score=float(hit.get("distance") or 0.0),
                    document_id=str(entity.get("document_id") or ""),
                    page_start=entity.get("page_start"),
                    page_end=entity.get("page_end"),
                    revision_id=str(entity.get("revision_id") or ""),
                )
            )
        return chunks

    def _search(
        self,
        vector: list[float],
        limit: int,
        filter_expr: str,
        sparse_vector: dict[int, float] | None,
    ) -> Any:
        output_fields = ["chunk_id", "content", "title", "parent_title", "item_name"]
        if self._ingestion:
            output_fields.extend(["document_id", "revision_id", "page_start", "page_end"])
        # 集合同时具备 dense/sparse 索引时走混合检索；否则退回纯 dense。
        if sparse_vector:
            from pymilvus import AnnSearchRequest, WeightedRanker

            dense_req = AnnSearchRequest(
                data=[vector],
                anns_field="dense_vector",
                param={"metric_type": "COSINE"},
                expr=filter_expr,
                limit=limit,
            )
            sparse_req = AnnSearchRequest(
                data=[sparse_vector],
                anns_field="sparse_vector",
                param={"metric_type": "IP"},
                expr=filter_expr,
                limit=limit,
            )
            return self.client.hybrid_search(
                collection_name=self._collection,
                reqs=[dense_req, sparse_req],
                ranker=WeightedRanker(0.8, 0.2, norm_score=True),
                limit=limit,
                output_fields=output_fields,
                timeout=self._timeout,
            )
        return self.client.search(
            collection_name=self._collection,
            data=[vector],
            anns_field="dense_vector",
            limit=limit,
            filter=filter_expr,
            output_fields=output_fields,
            search_params={"metric_type": "COSINE"},
            timeout=self._timeout,
        )

    @timed("knowledge_bm25_ms")
    def search_bm25(self, query: str, vector: list[float], *, revision_ids: list[str], limit: int) -> list[KnowledgeChunk]:
        if not self._ingestion or not query.strip() or not vector or not 0 < len(revision_ids) <= 4 or limit < 1:
            return []
        deadline = time.monotonic() + self._bm25_timeout
        expression = "revision_id in [" + ",".join(_quote(value) for value in revision_ids) + "]"
        fields = ["chunk_id", "document_id", "revision_id", "content", "title", "parent_title", "item_name", "page_start", "page_end", "dense_vector"]
        results = self.client.search(collection_name=self._bm25_collection, data=[query], anns_field="sparse_vector",
            filter=expression, limit=limit, output_fields=fields, search_params={"metric_type": "BM25", "params": {}},
            consistency_level="Strong", timeout=max(0.001, deadline - time.monotonic()))
        hits = results[0] if results else []
        identifiers = list(dict.fromkeys(str((hit.get("entity") or {}).get("chunk_id") or "") for hit in hits))
        identifiers = [identifier for identifier in identifiers if identifier]
        if not identifiers:
            return []
        remaining = deadline - time.monotonic()
        if remaining <= 0:
            raise TimeoutError("BM25 source verification deadline exceeded")
        current = self.client.query(collection_name=self._collection,
            filter="(" + expression + ") and chunk_id in [" + ",".join(_quote(value) for value in identifiers) + "]",
            output_fields=fields, consistency_level="Strong", timeout=remaining)
        by_id = {(row["document_id"], row["revision_id"], row["chunk_id"]): row for row in current}
        magnitude = math.sqrt(sum(value * value for value in vector))
        chunks = []
        for hit in hits:
            snapshot = hit.get("entity") or {}
            row = by_id.get((snapshot.get("document_id"), snapshot.get("revision_id"), snapshot.get("chunk_id")))
            if not row or any(row.get(field) != snapshot.get(field) for field in fields):
                continue
            dense = row.get("dense_vector") or []
            norm = math.sqrt(sum(value * value for value in dense))
            if len(dense) != len(vector) or not magnitude or not norm:
                continue
            cosine = sum(left * right for left, right in zip(dense, vector, strict=True)) / (magnitude * norm)
            if not math.isfinite(cosine) or not row.get("document_id") or not row.get("content"):
                continue
            chunks.append(KnowledgeChunk(chunk_id=row["chunk_id"], content=row["content"], title=row.get("title") or "",
                parent_title=row.get("parent_title") or "", item_name=row.get("item_name") or "", score=cosine,
                document_id=row["document_id"], revision_id=row["revision_id"], page_start=row.get("page_start"), page_end=row.get("page_end")))
        return chunks


def _quote(value: str) -> str:
    """Milvus 表达式里的字符串字面量；转义反斜杠与双引号。"""
    escaped = value.replace("\\", "\\\\").replace('"', '\\"')
    return f'"{escaped}"'
