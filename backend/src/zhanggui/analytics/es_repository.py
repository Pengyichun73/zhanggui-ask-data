"""问数字段取值的 Elasticsearch 检索。

ES 是可重建投影：索引失败不影响 meta 事实，但调用方必须看到失败。
索引名使用统一前缀 `zg-`，不复用旧 `data-agent-value`，避免跨环境写混。
"""

from typing import Any

from zhanggui.core.config import Settings
from zhanggui.core.errors import PlatformError
from zhanggui.core.performance import timed

MAPPINGS: dict[str, Any] = {
    "dynamic": False,
    "properties": {
        "id": {"type": "keyword"},
        "value": {"type": "text", "analyzer": "ik_max_word", "search_analyzer": "ik_max_word"},
        "column_id": {"type": "keyword"},
    },
}


class ValueIndex:
    def __init__(self, settings: Settings) -> None:
        self._url = settings.elasticsearch_url
        self._index = settings.elasticsearch_value_index
        self._client: Any | None = None

    @property
    def client(self) -> Any:
        if self._client is None:
            try:
                from elasticsearch import AsyncElasticsearch
            except ImportError as exc:  # pragma: no cover
                raise PlatformError(
                    "DEPENDENCY_UNAVAILABLE", "缺少 elasticsearch 依赖，请安装 analytics extra。", 503
                ) from exc
            self._client = AsyncElasticsearch(hosts=[self._url])
        return self._client

    async def close(self) -> None:
        if self._client is not None:
            await self._client.close()
            self._client = None

    async def ensure_index(self) -> None:
        client = self.client
        if await client.indices.exists(index=self._index):
            return
        await client.indices.create(index=self._index, mappings=MAPPINGS)

    async def replace(self, rows: list[dict[str, str]], batch_size: int = 500) -> None:
        client = self.client
        await self.ensure_index()
        await client.delete_by_query(
            index=self._index,
            query={"match_all": {}},
            refresh=True,
            conflicts="proceed",
        )
        for start in range(0, len(rows), batch_size):
            operations: list[dict[str, Any]] = []
            for row in rows[start : start + batch_size]:
                operations.append({"index": {"_index": self._index, "_id": row["id"]}})
                operations.append(row)
            if operations:
                response = await client.bulk(operations=operations, refresh=False)
                if response.get("errors"):
                    raise PlatformError("VALUE_INDEX_WRITE_FAILED", "取值索引存在写入失败，索引重建未完成。", 503)
        await client.indices.refresh(index=self._index)
        count = await client.count(index=self._index)
        if count["count"] != len({row["id"] for row in rows}):
            raise PlatformError("VALUE_INDEX_WRITE_FAILED", "取值索引数量与待写入数据不一致。", 503)

    @timed("elasticsearch_ms")
    async def search(self, keyword: str, limit: int = 10) -> list[dict[str, Any]]:
        if not keyword.strip():
            return []
        client = self.client
        response = await client.search(
            index=self._index,
            query={"match": {"value": keyword}},
            size=limit,
        )
        return [
            {
                "id": hit["_source"].get("id"),
                "value": hit["_source"].get("value"),
                "column_id": hit["_source"].get("column_id"),
                "score": hit.get("_score"),
            }
            for hit in response["hits"]["hits"]
        ]

    @timed("elasticsearch_ms")
    async def search_many(self, keywords: list[str], limit: int = 10) -> list[list[dict[str, Any]]]:
        searches = []
        positions = []
        for position, keyword in enumerate(keywords):
            if keyword.strip():
                positions.append(position)
                searches.extend([{}, {"query": {"match": {"value": keyword}}, "size": limit}])
        result: list[list[dict[str, Any]]] = [[] for _ in keywords]
        if not searches:
            return result
        response = await self.client.msearch(index=self._index, searches=searches)
        replies = response.get("responses", [])
        if len(replies) != len(positions) or any(item.get("error") or item.get("status", 200) >= 400 for item in replies):
            raise PlatformError("VALUE_RETRIEVAL_FAILED", "取值批量召回未完整成功。", 503)
        for position, item in zip(positions, replies, strict=True):
            result[position] = [{"id": hit["_source"].get("id"), "value": hit["_source"].get("value"),
                                 "column_id": hit["_source"].get("column_id"), "score": hit.get("_score")}
                                for hit in item["hits"]["hits"]]
        return result
