import math
from typing import Any

from zhanggui.knowledge.ingestion.errors import IngestionError


DIMENSIONS = 1024
FIELDS = (
    "chunk_id", "revision_id", "document_id", "content", "title", "parent_title", "item_name",
    "page_start", "page_end", "dense_vector",
)


def valid_vectors(vectors: Any, expected: int) -> bool:
    return (
        isinstance(vectors, list) and len(vectors) == expected
        and all(isinstance(vector, list) and len(vector) == DIMENSIONS and all(
            isinstance(value, (float, int)) and not isinstance(value, bool) and math.isfinite(value)
            for value in vector
        ) for vector in vectors)
    )


def sparse_row(row):
    content = "\n".join(row[key] for key in ("title", "parent_title", "item_name", "content"))
    if len(content.encode()) > 16384:
        raise IngestionError("INDEXING_FAILED")
    return {**row, "bm25_text": content}


class VectorWriter:
    def __init__(self, settings: Any) -> None:
        self.collection = settings.knowledge_ingest_collection
        self.sparse_collection = (settings.knowledge_native_bm25_collection
                                  if getattr(settings, "knowledge_native_bm25_enabled", False) else None)
        self.uri = settings.milvus_uri
        self.timeout = min(60.0, float(settings.inference_timeout_seconds))
        self._client: Any | None = None

    @property
    def client(self) -> Any:
        if self._client is None:
            try:
                from pymilvus import MilvusClient
            except ImportError:
                raise IngestionError("DEPENDENCY_UNAVAILABLE") from None
            self._client = MilvusClient(uri=self.uri, timeout=self.timeout)
        return self._client

    def ensure_collection(self) -> None:
        try:
            from pymilvus import DataType
        except ImportError:
            raise IngestionError("DEPENDENCY_UNAVAILABLE") from None
        try:
            client = self.client
            if not client.has_collection(collection_name=self.collection, timeout=self.timeout):
                schema = client.create_schema(auto_id=False, enable_dynamic_field=False)
                schema.add_field("chunk_id", DataType.VARCHAR, is_primary=True, max_length=64)
                schema.add_field("revision_id", DataType.VARCHAR, max_length=64)
                schema.add_field("document_id", DataType.VARCHAR, max_length=64)
                schema.add_field("content", DataType.VARCHAR, max_length=8192)
                for name in ("title", "parent_title", "item_name"):
                    schema.add_field(name, DataType.VARCHAR, max_length=2048)
                schema.add_field("page_start", DataType.INT64)
                schema.add_field("page_end", DataType.INT64)
                schema.add_field("dense_vector", DataType.FLOAT_VECTOR, dim=DIMENSIONS)
                indexes = client.prepare_index_params()
                indexes.add_index(
                    field_name="dense_vector", index_type="HNSW", metric_type="COSINE",
                    params={"M": 16, "efConstruction": 200},
                )
                try:
                    client.create_collection(
                        collection_name=self.collection, schema=schema, index_params=indexes,
                        consistency_level="Strong", timeout=self.timeout,
                    )
                except Exception:
                    if not client.has_collection(collection_name=self.collection, timeout=self.timeout):
                        raise
            description = client.describe_collection(collection_name=self.collection, timeout=self.timeout)
            fields = {field["name"]: field for field in description["fields"]}
            if (set(fields) != set(FIELDS) or description.get("auto_id")
                    or description.get("enable_dynamic_field")):
                raise IngestionError("COLLECTION_INCOMPATIBLE")
            for name, field in fields.items():
                expected = DataType.FLOAT_VECTOR if name == "dense_vector" else (
                    DataType.INT64 if name in ("page_start", "page_end") else DataType.VARCHAR
                )
                if field["type"] != expected:
                    raise IngestionError("COLLECTION_INCOMPATIBLE")
            if not fields["chunk_id"].get("is_primary") or int(fields["dense_vector"]["params"]["dim"]) != DIMENSIONS:
                raise IngestionError("COLLECTION_INCOMPATIBLE")
            minimum_lengths = {"chunk_id": 64, "revision_id": 64, "document_id": 64, "content": 8192,
                               "title": 2048, "parent_title": 2048, "item_name": 2048}
            for name, length in minimum_lengths.items():
                if int(fields[name]["params"]["max_length"]) < length:
                    raise IngestionError("COLLECTION_INCOMPATIBLE")
            index_names = client.list_indexes(collection_name=self.collection, timeout=self.timeout)
            dense_index = [client.describe_index(
                collection_name=self.collection, index_name=name, timeout=self.timeout,
            ) for name in index_names]
            if not any(index.get("field_name") == "dense_vector" and index.get("metric_type") == "COSINE" for index in dense_index):
                raise IngestionError("COLLECTION_INCOMPATIBLE")
            client.load_collection(collection_name=self.collection, timeout=self.timeout)
        except IngestionError:
            raise
        except Exception:
            raise IngestionError("INDEXING_FAILED") from None

    def upsert(self, chunks: list[dict[str, Any]], vectors: list[list[float]]) -> None:
        if not valid_vectors(vectors, len(chunks)):
            raise IngestionError("EMBEDDING_FAILED")
        try:
            # 页内定位框保留在 chunks.json，固定集合只接收已声明的字段。
            rows = [
                {**{key: chunk[key] for key in FIELDS if key != "dense_vector"}, "dense_vector": vector}
                for chunk, vector in zip(chunks, vectors, strict=True)
            ]
            if self.sparse_collection == self.collection:
                raise IngestionError("COLLECTION_INCOMPATIBLE")
            self.client.upsert(collection_name=self.collection, data=rows, timeout=self.timeout)
            if self.sparse_collection:
                self.client.upsert(collection_name=self.sparse_collection, data=[sparse_row(row) for row in rows],
                                   timeout=self.timeout)
        except IngestionError:
            raise
        except Exception:
            raise IngestionError("INDEXING_FAILED") from None

    def finish(self, revision_id: str, chunk_ids: list[str], *,
               expected_chunks: dict[str, dict[str, Any]] | None = None) -> None:
        try:
            if (not chunk_ids or len(set(chunk_ids)) != len(chunk_ids)
                    or expected_chunks is not None and set(expected_chunks) != set(chunk_ids)):
                raise IngestionError("INDEXING_FAILED")
            self.client.flush(collection_name=self.collection, timeout=self.timeout)
            if self.sparse_collection:
                self.client.flush(collection_name=self.sparse_collection, timeout=self.timeout)
            for start in range(0, len(chunk_ids), 128):
                ids = chunk_ids[start:start + 128]
                fields = [key for key in FIELDS if key != "dense_vector"]
                rows = self.client.get(
                    collection_name=self.collection, ids=ids, output_fields=fields,
                    consistency_level="Strong", timeout=self.timeout,
                )
                if (len(rows) != len(ids) or {row["chunk_id"] for row in rows} != set(ids)
                        or any(row["revision_id"] != revision_id or expected_chunks is not None and any(
                            row[key] != expected_chunks[row["chunk_id"]][key] for key in fields
                        ) for row in rows)):
                    raise IngestionError("INDEXING_FAILED")
                if self.sparse_collection:
                    sparse = self.client.get(collection_name=self.sparse_collection, ids=ids,
                        output_fields=[*fields, "bm25_text"], consistency_level="Strong", timeout=self.timeout)
                    expected = {row["chunk_id"]: sparse_row({key: row[key] for key in fields}) for row in rows}
                    if ({row["chunk_id"] for row in sparse} != set(ids) or len(sparse) != len(ids)
                            or any(any(row[key] != value for key, value in expected[row["chunk_id"]].items())
                                   for row in sparse)):
                        raise IngestionError("INDEXING_FAILED")
        except IngestionError:
            raise
        except Exception:
            raise IngestionError("INDEXING_FAILED") from None

    def close(self) -> None:
        if self._client is not None:
            self._client.close()
            self._client = None
