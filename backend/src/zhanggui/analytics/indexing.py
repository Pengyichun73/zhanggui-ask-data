"""显式重建问数向量与 ES 索引。

用法：python -m zhanggui.analytics.indexing
不在 API/Worker 启动时自动执行，避免启动副作用和隐性付费调用。
"""

import asyncio
import argparse
import hashlib
import logging
from typing import Any

from zhanggui.analytics.es_repository import ValueIndex
from zhanggui.analytics.milvus_repository import MilvusVectorStore, VectorPoint
from zhanggui.analytics.providers import SiliconFlowEmbeddings
from zhanggui.analytics.repository import MetaRepository
from zhanggui.core.config import load_settings
from zhanggui.core.database import create_analytics_engines, create_session_factory
from zhanggui.core.errors import PlatformError
from zhanggui.core.logging import configure_logging

logger = logging.getLogger(__name__)


def _stable_id(*parts: str) -> str:
    digest = hashlib.sha1("\x1f".join(parts).encode("utf-8")).hexdigest()
    return digest[:32]


def _array(value: Any) -> list[Any] | tuple[Any, ...]:
    if value is None:
        return []
    if not isinstance(value, (list, tuple)):
        raise PlatformError("METADATA_INVALID", "索引输入必须是已解析的数组，禁止逐字符索引 JSON 文本。", 400)
    return value


def _column_points(column: Any) -> list[VectorPoint]:
    business_id = column.id
    texts = [(column.name, "name"), (column.description or "", "description")]
    for alias in _array(column.alias):
        if isinstance(alias, str):
            texts.append((alias, "alias"))
    points = [
        VectorPoint(
            point_id=_stable_id("column", business_id, kind, text),
            business_id=business_id,
            kind=kind,
            text=text,
        )
        for text, kind in texts
        if text and text.strip()
    ]
    return points


def _metric_points(metric: Any) -> list[VectorPoint]:
    business_id = metric.id
    texts = [(metric.name, "name"), (metric.description or "", "description")]
    for alias in _array(metric.alias):
        if isinstance(alias, str):
            texts.append((alias, "alias"))
    return [
        VectorPoint(
            point_id=_stable_id("metric", business_id, kind, text),
            business_id=business_id,
            kind=kind,
            text=text,
        )
        for text, kind in texts
        if text and text.strip()
    ]


async def rebuild(*, only: str = "all") -> dict[str, int]:
    if only not in {"all", "metric"}:
        raise ValueError("Unknown index selection")
    settings = load_settings()
    if not settings.siliconflow_key:
        raise PlatformError("CONFIGURATION_REQUIRED", "缺少 SILICONFLOW_API_KEY 配置。", 503)

    engines = create_analytics_engines(settings)
    if "meta" not in engines:
        raise PlatformError("DEPENDENCY_UNAVAILABLE", "请配置 ANALYTICS_META_DATABASE_URL。", 503)
    meta_sessions = create_session_factory(engines["meta"])
    embeddings = SiliconFlowEmbeddings(settings)
    vectors = MilvusVectorStore(settings)
    values = ValueIndex(settings)

    try:
        async with meta_sessions() as session:
            meta = MetaRepository(session)
            columns = await meta.list_columns() if only == "all" else []
            metrics = await meta.list_metrics()

        column_points: list[VectorPoint] = []
        for column in columns:
            column_points.extend(_column_points(column))
        metric_points: list[VectorPoint] = []
        for metric in metrics:
            metric_points.extend(_metric_points(metric))
        column_points = list({point.point_id: point for point in column_points}.values())
        metric_points = list({point.point_id: point for point in metric_points}.values())

        value_rows: dict[str, dict[str, str]] = {}
        for column in columns:
            for example in _array(column.examples):
                value = str(example).strip()
                if value:
                    identifier = f"{column.id}.{value}"
                    value_rows[identifier] = {"id": identifier, "value": value, "column_id": column.id}

        prepared: list[tuple[str, list[VectorPoint], list[list[float]]]] = []
        for kind, points in (("column", column_points), ("metric", metric_points)):
            if not points:
                continue
            prepared.append((kind, points, await embeddings.embed([point.text for point in points])))
        vectors.ensure_collections()
        for kind, points, embedded in prepared:
            vectors.replace(kind, points, embedded)

        if only == "all":
            await values.replace(list(value_rows.values()))
        logger.info(
            "analytics.index.rebuilt",
            extra={
                "column_count": len(column_points), "metric_count": len(metric_points),
                "value_count": len(value_rows),
            },
        )
        return {
            "columns": len(column_points),
            "metrics": len(metric_points),
            "values": len(value_rows),
        }
    finally:
        await values.close()
        vectors.close()
        for engine in engines.values():
            await engine.dispose()


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--only", choices=["all", "metric"], default="all")
    arguments = parser.parse_args()
    configure_logging(load_settings(), "analytics-reindex")
    print(asyncio.run(rebuild(only=arguments.only)))
