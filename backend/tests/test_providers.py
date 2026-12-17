import httpx
import pytest

from zhanggui.analytics.providers import SiliconFlowEmbeddings, SiliconFlowReranker
from zhanggui.core.config import Settings
from zhanggui.core.errors import PlatformError


def _settings(**overrides):
    base = {
        "siliconflow_api_key": "test-key",
        "embedding_dimensions": 4,
        "embedding_batch_size": 2,
        "rerank_max_documents": 4,
    }
    base.update(overrides)
    return Settings(**base)


def test_embedding_parses_and_orders() -> None:
    provider = SiliconFlowEmbeddings(_settings())
    body = {
        "data": [
            {"index": 1, "embedding": [0.0, 1.0, 0.0, 0.0]},
            {"index": 0, "embedding": [1.0, 0.0, 0.0, 0.0]},
        ]
    }
    rows = provider._parse(body, expected=2)
    assert rows[0][0] == 1.0
    assert rows[1][1] == 1.0


@pytest.mark.parametrize(
    "body",
    [
        {"data": [{"index": 0, "embedding": [1.0, 0.0]}]},
        {"data": [{"index": 0, "embedding": [1.0, 0.0, 0.0, float("nan")]}]},
        {"data": []},
        {"nope": []},
    ],
)
def test_embedding_rejects_bad_response(body) -> None:
    provider = SiliconFlowEmbeddings(_settings())
    with pytest.raises(PlatformError):
        provider._parse(body, expected=1)


def test_rerank_sorts_and_limits() -> None:
    body = {
        "results": [
            {"index": 0, "relevance_score": 0.1},
            {"index": 1, "relevance_score": 0.9},
        ]
    }
    scored = SiliconFlowReranker._parse(body, expected=2, limit=1)
    assert scored == [(1, 0.9)]


@pytest.mark.parametrize(
    "body",
    [
        {"results": [{"index": 0, "relevance_score": 0.1}]},
        {"results": [{"index": 9, "relevance_score": 0.1}, {"index": 1, "relevance_score": 0.2}]},
        {"results": [{"index": 0, "relevance_score": float("inf")}, {"index": 1, "relevance_score": 0.2}]},
        {"results": [{"index": 0, "relevance_score": 0.1}, {"index": 0, "relevance_score": 0.2}]},
    ],
)
def test_rerank_rejects_bad_response(body) -> None:
    with pytest.raises(PlatformError):
        SiliconFlowReranker._parse(body, expected=2, limit=2)


@pytest.mark.asyncio
@pytest.mark.parametrize(
    ("provider_type", "expected_code"),
    [
        (SiliconFlowEmbeddings, "EMBEDDING_RESPONSE_INVALID"),
        (SiliconFlowReranker, "RERANK_RESPONSE_INVALID"),
    ],
)
async def test_provider_normalizes_invalid_json_response(
    provider_type, expected_code, monkeypatch
):
    original_client = httpx.AsyncClient
    transport = httpx.MockTransport(lambda request: httpx.Response(200, content=b"not-json"))

    def offline_client(*args, **kwargs):
        kwargs["transport"] = transport
        return original_client(*args, **kwargs)

    monkeypatch.setattr("zhanggui.analytics.providers.httpx.AsyncClient", offline_client)
    provider = provider_type(_settings())

    with pytest.raises(PlatformError) as raised:
        if provider_type is SiliconFlowEmbeddings:
            await provider.embed(["synthetic query"])
        else:
            await provider.rerank("synthetic query", ["candidate one", "candidate two"], 2)

    assert raised.value.code == expected_code
