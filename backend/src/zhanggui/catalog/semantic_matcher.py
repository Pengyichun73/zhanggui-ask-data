"""L2 Vector Semantic Matcher for canonical attribute auto-merging.

When L1 deterministic/POS-stripped alias matching misses an attribute key
(e.g., "垫子厚薄程度", "整垫裸重", "表面止滑面料"), this module computes
embedding cosine similarity against all canonical attribute descriptors
(display_label + aliases).

- Auto-merge threshold: cosine >= AUTO_MERGE_THRESHOLD (0.86)
- Uses the configured OpenAI-compatible embedding endpoint (`EMBEDDING_BASE_URL` / `EMBEDDING_MODEL`)
  with in-memory caching.
- Gracefully degrades to deterministic character n-gram TF-IDF cosine similarity
  when the embedding API is unconfigured, offline, or times out.
"""
from __future__ import annotations

import logging
import math
import os
from collections import Counter
from typing import Any

import httpx
from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncSession

from zhanggui.catalog.canonical_dictionary import (
    CANONICAL_DEFINITIONS,
    CATEGORY_TO_DOMAIN,
    CanonicalAttrDef,
    consolidate_canonical_key,
    get_canonical_def,
    normalize_alias_text,
    strip_pos_modifiers,
)
from zhanggui.core.config import load_settings

logger = logging.getLogger(__name__)

AUTO_MERGE_THRESHOLD = 0.86
CANDIDATE_THRESHOLD = 0.72

# Process-level vector cache: descriptor_text -> normalized embedding vector
_EMBEDDING_CACHE: dict[str, list[float]] = {}
_CANONICAL_EMBEDDINGS_READY = False


def _cosine(a: list[float], b: list[float]) -> float:
    if not a or not b or len(a) != len(b):
        return 0.0
    dot = sum(x * y for x, y in zip(a, b))
    na = math.sqrt(sum(x * x for x in a))
    nb = math.sqrt(sum(y * y for y in b))
    if na == 0.0 or nb == 0.0:
        return 0.0
    return dot / (na * nb)


def _char_ngram_vector(text_str: str) -> Counter[str]:
    norm = strip_pos_modifiers(text_str) or normalize_alias_text(text_str)
    if not norm:
        return Counter()
    grams: list[str] = list(norm)
    for n in (2, 3):
        if len(norm) >= n:
            grams.extend(norm[i : i + n] for i in range(len(norm) - n + 1))
    return Counter(grams)


def _ngram_cosine(a: str, b: str) -> float:
    va = _char_ngram_vector(a)
    vb = _char_ngram_vector(b)
    if not va or not vb:
        return 0.0
    common = set(va) & set(vb)
    if not common:
        return 0.0
    dot = sum(va[k] * vb[k] for k in common)
    na = math.sqrt(sum(v * v for v in va.values()))
    nb = math.sqrt(sum(v * v for v in vb.values()))
    return dot / (na * nb) if na and nb else 0.0


def _descriptor_for(defn: CanonicalAttrDef) -> str:
    sample_aliases = "、".join(defn.aliases[:8])
    return f"{defn.display_label}（{sample_aliases}）"


async def _fetch_embeddings(texts: list[str], timeout_seconds: float = 8.0) -> list[list[float]] | None:
    """Call the configured OpenAI-compatible embeddings endpoint; return None on any error."""
    if not texts:
        return []
    settings = load_settings()
    base_url = (settings.embedding_base_url or "").rstrip("/")
    api_key = (
        (settings.siliconflow_api_key.get_secret_value() if settings.siliconflow_api_key else "")
        or os.getenv("EMBEDDING_API_KEY", "")
        or os.getenv("OPENAI_API_KEY", "")
    )
    if not base_url:
        return None
    headers: dict[str, str] = {"Content-Type": "application/json"}
    if api_key:
        headers["Authorization"] = f"Bearer {api_key}"
    try:
        async with httpx.AsyncClient(timeout=timeout_seconds) as client:
            resp = await client.post(
                f"{base_url}/embeddings",
                headers=headers,
                json={"model": settings.embedding_model, "input": texts},
            )
            if resp.status_code != 200:
                logger.debug("L2 embedding API returned HTTP %s; falling back to lexical similarity", resp.status_code)
                return None
            payload = resp.json()
            data = payload.get("data") or []
            data_sorted = sorted(data, key=lambda item: item.get("index", 0))
            vectors = [item.get("embedding") for item in data_sorted]
            if len(vectors) != len(texts) or any(not isinstance(v, list) for v in vectors):
                return None
            return vectors  # type: ignore[return-value]
    except Exception as exc:
        logger.debug("L2 embedding API unavailable (%s); falling back to lexical similarity", exc)
        return None


async def _ensure_canonical_embeddings() -> bool:
    global _CANONICAL_EMBEDDINGS_READY
    if _CANONICAL_EMBEDDINGS_READY:
        return True
    missing = [_descriptor_for(d) for d in CANONICAL_DEFINITIONS if _descriptor_for(d) not in _EMBEDDING_CACHE]
    if not missing:
        _CANONICAL_EMBEDDINGS_READY = True
        return True
    # Batch in chunks of 16
    for i in range(0, len(missing), 16):
        chunk = missing[i : i + 16]
        vecs = await _fetch_embeddings(chunk)
        if vecs is None:
            return False
        for txt, vec in zip(chunk, vecs):
            _EMBEDDING_CACHE[txt] = vec
    _CANONICAL_EMBEDDINGS_READY = True
    return True


def match_canonical_key_lexical(
    raw_key: str,
    category_id: str | None = None,
    *,
    threshold: float = AUTO_MERGE_THRESHOLD,
) -> tuple[CanonicalAttrDef | None, float]:
    """Deterministic character n-gram cosine fallback when embedding API is offline."""
    domain = CATEGORY_TO_DOMAIN.get(category_id or "", None)
    best_def: CanonicalAttrDef | None = None
    best_score = 0.0
    for defn in CANONICAL_DEFINITIONS:
        domain_bonus = 0.04 if (domain and defn.domain in (domain, "general")) else 0.0
        local_best = max(
            (_ngram_cosine(raw_key, alias) for alias in (defn.display_label, *defn.aliases)),
            default=0.0,
        )
        score = min(1.0, local_best + domain_bonus)
        if score > best_score:
            best_score = score
            best_def = defn
    if best_def is not None and best_score >= threshold:
        unified = get_canonical_def(consolidate_canonical_key(best_def.canonical_key)) or best_def
        return unified, round(best_score, 4)
    return None, round(best_score, 4)


async def match_canonical_key_semantic(
    raw_key: str,
    category_id: str | None = None,
    *,
    session: AsyncSession | None = None,
    use_embedding_api: bool = True,
    auto_merge_threshold: float = AUTO_MERGE_THRESHOLD,
) -> tuple[CanonicalAttrDef | None, str, float]:
    """L2 semantic matcher. Auto-merges when cosine >= auto_merge_threshold (0.86).

    If `session` is provided and an auto-merge occurs, persists the newly discovered alias
    into `catalog_attribute_aliases` with `source='semantic_auto'` so future runs hit L1 in O(1).
    """
    cleaned = strip_pos_modifiers(raw_key) or raw_key.strip()
    if not cleaned:
        return None, "unmatched", 0.0

    domain = CATEGORY_TO_DOMAIN.get(category_id or "", "general")
    best_def: CanonicalAttrDef | None = None
    best_score = 0.0
    method = "unmatched"

    if use_embedding_api and await _ensure_canonical_embeddings():
        query_vec = _EMBEDDING_CACHE.get(cleaned)
        if query_vec is None:
            fetched = await _fetch_embeddings([cleaned])
            if fetched:
                query_vec = fetched[0]
                _EMBEDDING_CACHE[cleaned] = query_vec
        if query_vec is not None:
            for defn in CANONICAL_DEFINITIONS:
                desc_vec = _EMBEDDING_CACHE.get(_descriptor_for(defn))
                if not desc_vec:
                    continue
                score = _cosine(query_vec, desc_vec)
                if defn.domain in (domain, "general"):
                    score = min(1.0, score + 0.02)
                if score > best_score:
                    best_score = score
                    best_def = defn
            if best_def is not None and best_score >= auto_merge_threshold:
                best_def = get_canonical_def(consolidate_canonical_key(best_def.canonical_key)) or best_def
                method = "semantic_vector"

    # Graceful offline fallback if embedding API was unavailable
    if method == "unmatched":
        lex_def, lex_score = match_canonical_key_lexical(cleaned, category_id, threshold=auto_merge_threshold)
        if lex_def is not None:
            best_def = lex_def
            best_score = lex_score
            method = "semantic_lexical"

    if best_def is not None and method in ("semantic_vector", "semantic_lexical"):
        if session is not None:
            norm_alias = normalize_alias_text(raw_key)
            if norm_alias:
                try:
                    await session.execute(
                        text("""
                            INSERT IGNORE INTO catalog_attribute_aliases
                            (alias_text, normalized_alias, canonical_key, domain, source)
                            VALUES (:alias, :norm, :ckey, :domain, 'semantic_auto')
                        """),
                        {
                            "alias": raw_key[:128],
                            "norm": norm_alias[:128],
                            "ckey": best_def.canonical_key,
                            "domain": best_def.domain,
                        },
                    )
                except Exception as exc:
                    logger.debug("Skipping auto-alias persistence for %s: %s", raw_key, exc)
        return best_def, method, round(best_score, 4)

    return None, "unmatched", round(best_score, 4)
