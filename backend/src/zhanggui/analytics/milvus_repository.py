"""问数列/指标向量的 Milvus 仓储。

每个业务对象会生成多个检索点（名称、说明、别名），与原 Qdrant 实现一致；
检索结果按业务 ID 去重，避免同一字段因多条命中重复进入上下文。
"""

from dataclasses import dataclass
from typing import Any

from zhanggui.core.config import Settings
from zhanggui.core.errors import PlatformError
from zhanggui.core.performance import timed

_OUTPUT_FIELDS = ("business_id", "kind", "text")


@dataclass(frozen=True, slots=True)
class VectorPoint:
    point_id: str
    business_id: str
    kind: str
    text: str


class MilvusVectorStore:
    def __init__(self, settings: Settings) -> None:
        self._uri = settings.milvus_uri
        self._dimensions = settings.embedding_dimensions
        self._timeout = settings.analytics_query_timeout_seconds
        self._collections = {
            "column": settings.milvus_column_collection,
            "metric": settings.milvus_metric_collection,
        }
        self._client: Any | None = None

    @property
    def client(self) -> Any:
        if self._client is None:
            try:
                from pymilvus import MilvusClient
            except ImportError as exc:  # pragma: no cover - 依赖缺失时给出明确指引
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

    def collection(self, kind: str) -> str:
        try:
            return self._collections[kind]
        except KeyError as exc:
            raise ValueError(f"未知的向量类别：{kind}") from exc

    def ensure_collections(self) -> None:
        from pymilvus import DataType

        client = self.client
        for name in self._collections.values():
            if client.has_collection(collection_name=name):
                continue
            schema = client.create_schema(auto_id=False, enable_dynamic_field=False)
            schema.add_field("point_id", DataType.VARCHAR, is_primary=True, max_length=255)
            schema.add_field("business_id", DataType.VARCHAR, max_length=255)
            schema.add_field("kind", DataType.VARCHAR, max_length=32)
            schema.add_field("text", DataType.VARCHAR, max_length=20000)
            schema.add_field("vector", DataType.FLOAT_VECTOR, dim=self._dimensions)
            index_params = client.prepare_index_params()
            index_params.add_index(
                field_name="vector",
                index_type="HNSW",
                metric_type="COSINE",
                params={"M": 16, "efConstruction": 200},
            )
            client.create_collection(
                collection_name=name, schema=schema, index_params=index_params
            )

    def upsert(self, kind: str, points: list[VectorPoint], vectors: list[list[float]]) -> None:
        if len(points) != len(vectors):
            raise ValueError("向量数量与检索点数量不一致")
        if not points:
            return
        rows = [
            {
                "point_id": point.point_id,
                "business_id": point.business_id,
                "kind": point.kind,
                "text": point.text,
                "vector": vector,
            }
            for point, vector in zip(points, vectors)
        ]
        self.client.upsert(collection_name=self.collection(kind), data=rows)

    def replace(self, kind: str, points: list[VectorPoint], vectors: list[list[float]]) -> None:
        """重建语义：先按类别清空再写入，避免旧对象残留。"""
        name = self.collection(kind)
        self.client.delete(collection_name=name, filter='kind != ""')
        self.upsert(kind, points, vectors)
        # 写入后显式 flush，保证重建命令返回时数据可检索。
        self.client.flush(collection_name=name)

    def search(self, kind: str, vector: list[float], limit: int = 10) -> list[dict[str, Any]]:
        if not vector:
            return []
        return self.search_many(kind, [vector], limit)[0]

    @timed("milvus_ms")
    def search_many(self, kind: str, vectors: list[list[float]], limit: int = 10) -> list[list[dict[str, Any]]]:
        if not vectors:
            return []
        results = self.client.search(
            collection_name=self.collection(kind),
            data=vectors,
            limit=limit,
            output_fields=list(_OUTPUT_FIELDS),
            search_params={"metric_type": "COSINE"},
            timeout=self._timeout,
        )
        if len(results) != len(vectors):
            raise PlatformError("VECTOR_RESPONSE_INVALID", "向量批量召回数量与输入不一致。", 502)
        return [[{
                    "business_id": entity.get("business_id"),
                    "kind": entity.get("kind"),
                    "text": entity.get("text"),
                    "score": hit.get("distance"),
                } for hit in hits for entity in [hit.get("entity", {})]] for hits in results]


def dedupe_by_business_id(hits: list[dict[str, Any]]) -> list[str]:
    seen: set[str] = set()
    ordered: list[str] = []
    for hit in hits:
        business_id = hit.get("business_id")
        if not business_id or business_id in seen:
            continue
        seen.add(business_id)
        ordered.append(business_id)
    return ordered
