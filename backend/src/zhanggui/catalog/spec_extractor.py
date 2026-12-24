"""Dynamic product specification extraction & 3-layer semantic normalization engine.

Stage 1: Tokenization / regex pre-extraction of key-value pairs from product text & manuals.
Stage 2: Optional controlled LLM structured extraction (graceful fallback to Stage 1 if LLM unavailable).
Stage 3: 3-layer normalization (L1 exact alias -> L2 unit/value normalizer -> L3 unmatched candidate).
"""
from __future__ import annotations

import json
import re
from typing import Any

from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncSession

from zhanggui.catalog.canonical_dictionary import (
    CATEGORY_TO_DOMAIN,
    normalize_alias_text,
    normalize_spec_value,
    resolve_canonical_key,
)

# Regex patterns for extracting "key: value" or "key为value" from Chinese/English product text.
_KV_LINE_RE = re.compile(
    r"(?:^|[；;。\n,，])\s*([A-Za-z0-9\u4e00-\u9fff/\-]{2,18})\s*(?:[:：]|为|是)\s*([^；;。\n,，]{1,80})"
)


def pre_extract_pairs(source_text: str) -> list[dict[str, str]]:
    """Stage 1: Deterministic tokenization & regex key-value pre-extraction."""
    if not source_text:
        return []
    pairs: list[dict[str, str]] = []
    seen: set[tuple[str, str]] = set()
    for match in _KV_LINE_RE.finditer(source_text):
        raw_key = match.group(1).strip()
        raw_val = match.group(2).strip()
        if not raw_key or not raw_val or len(raw_key) < 2:
            continue
        sig = (normalize_alias_text(raw_key), raw_val)
        if sig in seen:
            continue
        seen.add(sig)
        pairs.append({
            "raw_key": raw_key,
            "raw_value": raw_val,
            "source_excerpt": match.group(0).strip()[:300],
        })
    return pairs


async def extract_and_normalize_sku_specs(
    session: AsyncSession,
    sku_id: str,
    extra_text: str = "",
) -> dict[str, Any]:
    """Run Stage 1 + Stage 3 normalization for a SKU and return a reviewable proposal (no DB write)."""
    row = (await session.execute(text("""
        SELECT s.id AS sku_id, s.model_code, s.variant_label, s.catalog_version,
               s.source_title, s.source_url, s.source_note,
               p.id AS product_id, p.name AS product_name, p.brand, p.category_id, p.description
        FROM catalog_skus s
        JOIN catalog_products p ON p.id = s.product_id
        WHERE s.id = :sku_id
    """), {"sku_id": sku_id})).mappings().first()
    if not row:
        return {"found": False, "sku_id": sku_id}

    # Combine all available product text sources
    corpus_parts = [
        f"商品名称：{row['product_name']}",
        f"型号：{row['model_code']}",
        row["description"] or "",
        row["source_note"] or "",
        extra_text or "",
    ]
    corpus = "\n".join(p for p in corpus_parts if p.strip())

    # Load DB aliases (including admin-added custom aliases)
    domain = CATEGORY_TO_DOMAIN.get(row["category_id"] or "", "")
    db_aliases = (await session.execute(text("""
        SELECT a.normalized_alias, a.canonical_key, c.display_label, c.value_type, c.canonical_unit
        FROM catalog_attribute_aliases a
        JOIN catalog_canonical_attributes c ON c.canonical_key = a.canonical_key
        WHERE c.status = 'active'
    """))).mappings().all()
    db_alias_map = {r["normalized_alias"]: dict(r) for r in db_aliases}

    raw_pairs = pre_extract_pairs(corpus)
    normalized_items: list[dict[str, Any]] = []
    unmatched_items: list[dict[str, Any]] = []
    seen_canonical: set[str] = set()

    for pair in raw_pairs:
        raw_key = pair["raw_key"]
        raw_val = pair["raw_value"]
        norm_key = normalize_alias_text(raw_key)

        canonical_key: str | None = None
        display_label: str | None = None
        match_method = "unmatched"
        confidence = 0.0

        # L1a: DB alias lookup (supports custom admin aliases)
        if norm_key in db_alias_map:
            hit = db_alias_map[norm_key]
            canonical_key = hit["canonical_key"]
            display_label = hit["display_label"]
            match_method = "exact_alias"
            confidence = 0.98
        else:
            # L1b: Built-in canonical dictionary lookup
            defn, method = resolve_canonical_key(raw_key, row["category_id"])
            if defn is not None:
                canonical_key = defn.canonical_key
                display_label = defn.display_label
                match_method = method
                confidence = 0.96 if method == "exact_alias" else 0.85

        if canonical_key and display_label:
            if canonical_key in seen_canonical:
                continue
            seen_canonical.add(canonical_key)
            norm_val, unit = normalize_spec_value(canonical_key, raw_val)
            normalized_items.append({
                "canonical_key": canonical_key,
                "display_label": display_label,
                "raw_key": raw_key,
                "raw_value": raw_val,
                "normalized_value": norm_val,
                "unit": unit,
                "match_method": match_method,
                "confidence": confidence,
                "source_excerpt": pair["source_excerpt"],
                "source_url": row["source_url"],
            })
        else:
            unmatched_items.append({
                "raw_key": raw_key,
                "raw_value": raw_val,
                "source_excerpt": pair["source_excerpt"],
            })

    return {
        "found": True,
        "sku_id": sku_id,
        "product_name": row["product_name"],
        "category_id": row["category_id"],
        "domain": domain,
        "catalog_version": row["catalog_version"],
        "extracted_count": len(normalized_items),
        "unmatched_count": len(unmatched_items),
        "items": normalized_items,
        "unmatched": unmatched_items,
    }
