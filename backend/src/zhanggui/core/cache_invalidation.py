from __future__ import annotations

import logging
from typing import Any, Iterable

logger = logging.getLogger(__name__)


async def invalidate_catalog_knowledge_cache(cache: Any) -> None:
    if cache is None or not hasattr(cache, "delete_prefix"):
        return
    prefixes = ("catalog:", "knowledge:", "kb:")
    for prefix in prefixes:
        await cache.delete_prefix(prefix)
    logger.info("cache.invalidated", extra={"scope": "catalog_knowledge_all", "prefixes": list(prefixes)})


async def invalidate_sku_and_document_cache(
    cache: Any,
    *,
    sku_ids: Iterable[str] | None = None,
    document_ids: Iterable[str] | None = None,
    reason: str = "resource_updated",
) -> dict[str, Any]:
    """Invalidate only targeted SKU/document cache entries and their list indexes."""
    if cache is None:
        return {"invalidated_keys": [], "invalidated_prefixes": [], "reason": reason}
    keys: list[str] = []
    prefixes: list[str] = []
    if sku_ids:
        for sku_id in sorted({s for s in sku_ids if s}):
            keys.append(f"catalog:sku:{sku_id}")
            prefixes.append(f"catalog:sku:{sku_id}:")
        prefixes.append("catalog:skus:")
        prefixes.append("catalog:list:")
    if document_ids:
        for doc_id in sorted({d for d in document_ids if d}):
            keys.append(f"kb:doc:{doc_id}")
            prefixes.append(f"kb:doc:{doc_id}:")
            prefixes.append(f"knowledge:doc:{doc_id}:")
        prefixes.append("kb:docs:")
        prefixes.append("knowledge:docs:")
    for key in keys:
        if hasattr(cache, "delete"):
            await cache.delete(key)
    for prefix in prefixes:
        if hasattr(cache, "delete_prefix"):
            await cache.delete_prefix(prefix)
    logger.info(
        "cache.invalidated",
        extra={
            "scope": "targeted",
            "reason": reason,
            "keys_count": len(keys),
            "prefixes": prefixes,
        },
    )
    return {"invalidated_keys": keys, "invalidated_prefixes": prefixes, "reason": reason}
