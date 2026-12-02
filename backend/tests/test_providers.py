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
