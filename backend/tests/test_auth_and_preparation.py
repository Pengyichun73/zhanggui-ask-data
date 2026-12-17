import hashlib
import threading
from types import SimpleNamespace
from unittest.mock import AsyncMock

import pytest
from starlette.requests import Request

from zhanggui.api.dependencies import get_owner_id
from zhanggui.core.config import Settings
from zhanggui.core.errors import PlatformError
from zhanggui.knowledge.capability import KnowledgeExecutor
from zhanggui.knowledge.repository import KnowledgeChunk


@pytest.mark.parametrize("secret,headers,status,code", [
    ("", {}, 503, "AUTHENTICATION_UNAVAILABLE"),
    ("a" * 32, {}, 401, "AUTHENTICATION_REQUIRED"),
    ("a" * 32, {"x-zhanggui-gateway-key": "incorrect", "x-zhanggui-subject": "subject"}, 403, "AUTHENTICATION_INVALID"),
    ("a" * 32, {"x-zhanggui-gateway-key": "a" * 32, "x-zhanggui-subject": "invalid subject"}, 403, "AUTHENTICATION_INVALID"),
])
def test_authentication_failures_are_distinguished(secret, headers, status, code):
    settings = Settings(APP_ENV="production", TRUSTED_GATEWAY_SECRET=secret)
    request = Request({"type": "http", "headers": [(key.encode(), value.encode()) for key, value in headers.items()],
                       "app": SimpleNamespace(state=SimpleNamespace(settings=settings))})
    with pytest.raises(PlatformError) as caught:
        get_owner_id(request)
    assert caught.value.status_code == status and caught.value.code == code


def test_valid_gateway_identity_preserves_owner_derivation():
    headers = [(b"x-zhanggui-gateway-key", b"a" * 32), (b"x-zhanggui-subject", b"subject")]
    settings = Settings(APP_ENV="production", TRUSTED_GATEWAY_SECRET="a" * 32)
    request = Request({"type": "http", "headers": headers, "app": SimpleNamespace(state=SimpleNamespace(settings=settings))})
    assert get_owner_id(request) == "access:" + hashlib.sha256(b"subject").hexdigest()[:48]


@pytest.mark.asyncio
async def test_query_embedding_cache_is_bounded_expiring_and_returns_copies(monkeypatch):
    embed = AsyncMock(return_value=[[0.1, 0.2]])
    monkeypatch.setattr("zhanggui.knowledge.capability.SiliconFlowEmbeddings", lambda settings: SimpleNamespace(embed=embed))
    executor = KnowledgeExecutor(Settings(KNOWLEDGE_EMBEDDING_CACHE_TTL_SECONDS=300))
    first = await executor._embed("query")
    first[0] = 99
    assert await executor._embed("query") == [0.1, 0.2]
    assert embed.await_count == 1
    key = hashlib.sha256(b"query").hexdigest()
    executor._embedding_cache[key] = (-1, [0.1, 0.2])
    await executor._embed("query")
    assert embed.await_count == 2
    for index in range(129):
        await executor._embed(str(index))
    assert len(executor._embedding_cache) == 128
    assert key not in executor._embedding_cache
    uncached = KnowledgeExecutor(Settings(KNOWLEDGE_EMBEDDING_CACHE_TTL_SECONDS=0))
    await uncached._embed("query")
    assert not uncached._embedding_cache


@pytest.mark.asyncio
async def test_preparation_and_two_retrieval_sources_overlap_without_changing_scope(monkeypatch):
    embedding_started = threading.Event()
    searches = threading.Barrier(2, timeout=2)
    closed = []

    class Store:
        def __init__(self, settings, ingestion=False):
            self.ingestion = ingestion

        def has_collection(self):
            assert embedding_started.wait(2), "Embedding must overlap collection readiness"
            return True

        def search(self, vector, **filters):
            searches.wait()
            assert vector == [1.0]
            if self.ingestion:
                assert filters["revision_ids"] == ["revision"]
            return [KnowledgeChunk(chunk_id=str(self.ingestion), content="合成测试资料内容" * 10,
                title="资料", parent_title="", item_name="设备", score=0.8,
                document_id="document" if self.ingestion else "", revision_id="revision" if self.ingestion else "")]

        def close(self):
            closed.append(self.ingestion)

    async def embed(query):
        embedding_started.set()
        return [1.0]

    monkeypatch.setattr("zhanggui.knowledge.capability.KnowledgeVectorStore", Store)
    executor = KnowledgeExecutor(Settings(SILICONFLOW_API_KEY="synthetic-key", KNOWLEDGE_GOVERNANCE_READ_ENABLED=False))
    executor._embed = embed
    executor._rerank = AsyncMock(side_effect=lambda query, chunks, **kwargs: chunks)
    result = await executor.retrieve("如何连接网络", catalog=[{"document_id": "document", "revision_id": "revision", "title": "用户手册"}])
    assert len(result) == 2 and set(closed) == {False, True}


@pytest.mark.asyncio
async def test_preparation_failure_retains_public_error_code(monkeypatch):
    class Store:
        def __init__(self, *args, **kwargs):
            pass

        def has_collection(self):
            raise PlatformError("KNOWLEDGE_UNAVAILABLE", "合成故障", 503)

        def close(self):
            pass

    monkeypatch.setattr("zhanggui.knowledge.capability.KnowledgeVectorStore", Store)
    executor = KnowledgeExecutor(Settings(SILICONFLOW_API_KEY="synthetic-key", KNOWLEDGE_GOVERNANCE_READ_ENABLED=False))
    executor._embed = AsyncMock(return_value=[1.0])
    with pytest.raises(PlatformError) as caught:
        await executor.retrieve("如何使用", catalog=[])
    assert caught.value.code == "KNOWLEDGE_UNAVAILABLE"
