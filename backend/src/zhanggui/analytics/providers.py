"""硅基流动 embedding / rerank 客户端。

两个接口都是外部付费推理，调用前必须做输入边界检查，返回后必须校验维度、
条数和有限性；任何一项不符都视为失败，不能把坏向量写进索引或参与排序。
"""

import math
from collections.abc import Sequence
from contextlib import asynccontextmanager
from typing import Any

import httpx

from zhanggui.core.config import Settings
from zhanggui.core.errors import PlatformError
from zhanggui.orchestration.harness import observation_span
from zhanggui.core.performance import timed

_MAX_TEXT_LENGTH = 20_000


@asynccontextmanager
async def _request_client(timeout: float, shared: httpx.AsyncClient | None = None):
    if shared is not None:
        yield shared
    else:
        async with httpx.AsyncClient(timeout=timeout) as client:
            yield client


def _validate_texts(texts: Sequence[str]) -> None:
    if not texts:
        raise PlatformError("EMBEDDING_INPUT_EMPTY", "向量化输入不能为空。", 400)
    for text in texts:
        if not text or not text.strip():
            raise PlatformError("EMBEDDING_INPUT_INVALID", "向量化输入包含空文本。", 400)
        if len(text) > _MAX_TEXT_LENGTH:
            raise PlatformError("EMBEDDING_INPUT_TOO_LARGE", "向量化输入文本过长。", 400)


class SiliconFlowEmbeddings:
    def __init__(self, settings: Settings) -> None:
        self._base_url = settings.embedding_base_url.rstrip("/")
        self._model = settings.embedding_model
        self._dimensions = settings.embedding_dimensions
        self._batch_size = settings.embedding_batch_size
        self._timeout = settings.inference_timeout_seconds
        self._api_key = settings.siliconflow_key

    def _headers(self) -> dict[str, str]:
        if not self._api_key:
            raise PlatformError("CONFIGURATION_REQUIRED", "缺少 SILICONFLOW_API_KEY 配置。", 503)
        return {"Authorization": f"Bearer {self._api_key}", "Content-Type": "application/json"}

    @timed("embedding_ms")
    async def embed(self, texts: Sequence[str]) -> list[list[float]]:
        _validate_texts(texts)
        headers = self._headers()
        vectors: list[list[float]] = []
        async with httpx.AsyncClient(timeout=self._timeout) as client:
            for start in range(0, len(texts), self._batch_size):
                batch = list(texts[start : start + self._batch_size])
                payload = {"model": self._model, "input": batch}
                with observation_span("ai.embedding", model=self._model, batch_size=len(batch), provider="siliconflow") as metrics:
                    try:
                        response = await client.post(
                            f"{self._base_url}/embeddings", json=payload, headers=headers
                        )
                        metrics["status_code"] = response.status_code
                        response.raise_for_status()
                    except httpx.HTTPError as exc:
                        raise PlatformError(
                            "EMBEDDING_UNAVAILABLE", "向量服务暂时不可用。", 503
                        ) from exc
                    try:
                        body = response.json()
                    except ValueError as exc:
                        raise PlatformError(
                            "EMBEDDING_RESPONSE_INVALID", "向量服务返回格式异常。", 502
                        ) from exc
                    vectors.extend(self._parse(body, len(batch)))
        return vectors

    def _parse(self, body: Any, expected: int) -> list[list[float]]:
        try:
            items = sorted(body["data"], key=lambda item: item["index"])
            rows = [[float(value) for value in item["embedding"]] for item in items]
        except (KeyError, TypeError, ValueError) as exc:
            raise PlatformError("EMBEDDING_RESPONSE_INVALID", "向量服务返回格式异常。", 502) from exc
        if len(rows) != expected:
            raise PlatformError("EMBEDDING_RESPONSE_INVALID", "向量数量与输入不一致。", 502)
        for row in rows:
            if len(row) != self._dimensions:
                raise PlatformError("EMBEDDING_RESPONSE_INVALID", "向量维度与配置不一致。", 502)
            if any(not math.isfinite(value) for value in row):
                raise PlatformError("EMBEDDING_RESPONSE_INVALID", "向量包含非有限值。", 502)
        return rows


class SiliconFlowReranker:
    def __init__(self, settings: Settings) -> None:
        self._base_url = settings.rerank_base_url.rstrip("/")
        self._model = settings.rerank_model
        self._max_documents = settings.rerank_max_documents
        self._timeout = settings.inference_timeout_seconds
        self._api_key = settings.siliconflow_key
        self._client: httpx.AsyncClient | None = None

    async def __aenter__(self):
        self._client = httpx.AsyncClient(timeout=self._timeout)
        return self

    async def __aexit__(self, *args):
        if self._client is not None:
            await self._client.aclose()
            self._client = None

    def _headers(self) -> dict[str, str]:
        if not self._api_key:
            raise PlatformError("CONFIGURATION_REQUIRED", "缺少 SILICONFLOW_API_KEY 配置。", 503)
        return {"Authorization": f"Bearer {self._api_key}", "Content-Type": "application/json"}

    @timed("rerank_ms")
    async def rerank(self, query: str, documents: Sequence[str], limit: int) -> list[tuple[int, float]]:
        """返回 (原始下标, 分数)，按分数降序，最多 limit 条。"""
        if not query.strip():
            raise PlatformError("RERANK_INPUT_INVALID", "重排查询不能为空。", 400)
        if not documents:
            return []
        if len(documents) > self._max_documents:
            raise PlatformError("RERANK_INPUT_TOO_LARGE", "重排候选数量超出上限。", 400)
        if not 1 <= limit <= len(documents):
            raise PlatformError("RERANK_INPUT_INVALID", "重排条数无效。", 400)

        payload = {
            "model": self._model,
            "query": query,
            "documents": list(documents),
            "top_n": len(documents),
            "return_documents": False,
        }
        with observation_span("ai.rerank", model=self._model, item_count=len(documents), provider="siliconflow") as metrics:
            try:
                async with _request_client(self._timeout, self._client) as client:
                    response = await client.post(
                        f"{self._base_url}/rerank", json=payload, headers=self._headers()
                    )
                    metrics["status_code"] = response.status_code
                    response.raise_for_status()
            except httpx.HTTPError as exc:
                raise PlatformError("RERANK_UNAVAILABLE", "重排服务暂时不可用。", 503) from exc
            try:
                body = response.json()
            except ValueError as exc:
                raise PlatformError("RERANK_RESPONSE_INVALID", "重排服务返回格式异常。", 502) from exc
            return self._parse(body, len(documents), limit)

    @staticmethod
    def _parse(body: Any, expected: int, limit: int) -> list[tuple[int, float]]:
        try:
            results = body["results"]
            scored = [
                (int(item["index"]), float(item["relevance_score"])) for item in results
            ]
        except (KeyError, TypeError, ValueError) as exc:
            raise PlatformError("RERANK_RESPONSE_INVALID", "重排服务返回格式异常。", 502) from exc
        if len(scored) != expected:
            raise PlatformError("RERANK_RESPONSE_INVALID", "重排结果数量与候选不一致。", 502)
        if len({index for index, _ in scored}) != len(scored):
            raise PlatformError("RERANK_RESPONSE_INVALID", "重排结果包含重复下标。", 502)
        if any(not 0 <= index < expected for index, _ in scored):
            raise PlatformError("RERANK_RESPONSE_INVALID", "重排结果下标越界。", 502)
        if any(not math.isfinite(score) for _, score in scored):
            raise PlatformError("RERANK_RESPONSE_INVALID", "重排分数包含非有限值。", 502)
        scored.sort(key=lambda item: item[1], reverse=True)
        return scored[:limit]
