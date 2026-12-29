"""Dynamic product specification extraction & 3-layer semantic normalization engine.

Stage 1: Deterministic prose + key-value pre-extraction from product descriptions & manuals.
Stage 2: Optional controlled LLM structured extraction (strict schema + source_excerpt grounding;
         graceful fallback to Stage 1 if LLM is unconfigured or unavailable).
Stage 3: 3-layer normalization:
         - L1: DB custom alias + POS-stripped canonical dictionary
         - L2: Vector semantic auto-merge (cosine >= 0.86) + unit/value synonym normalizer
         - Controlled Semantic Tag extraction (feature / scene / audience / accessory)
"""
from __future__ import annotations

import json
import logging
import os
import re
from typing import Any

import httpx
from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncSession

from zhanggui.catalog.canonical_dictionary import (
    CATEGORY_TO_DOMAIN,
    SEMANTIC_TAG_TAXONOMY,
    consolidate_canonical_key,
    extract_semantic_tags,
    get_canonical_def,
    normalize_alias_text,
    normalize_spec_value,
    resolve_canonical_key,
)
from zhanggui.catalog.semantic_matcher import match_canonical_key_semantic

logger = logging.getLogger(__name__)

# Stage 1a: Explicit "key: value" or "key为value" patterns in Chinese/English text.
_KV_LINE_RE = re.compile(
    r"(?:^|[；;。\n,，])\s*([A-Za-z0-9\u4e00-\u9fff/\-]{2,18})\s*(?:[:：]|为|是)\s*([^；;。\n,，]{1,80})"
)

# Stage 1b: Natural-language prose extractors (no colon required).
_PROSE_DIMENSIONS_RE = re.compile(
    r"(?:垫面尺寸|展开尺寸|外形尺寸|产品尺寸|机身尺寸|尺寸|规格|长宽高)\s*[:：约]?\s*"
    r"(\d+(?:\.\d+)?\s*(?:cm|厘米|mm|毫米)?\s*[×xX*＊]\s*\d+(?:\.\d+)?(?:\s*[×xX*＊]\s*\d+(?:\.\d+)?)?\s*(?:cm|厘米|mm|毫米))",
    re.IGNORECASE,
)
_PROSE_THICKNESS_RE = re.compile(
    r"(?:垫面厚度|机身厚度|厚度|厚约|厚|加厚至?)\s*[:：约]?\s*(\d+(?:\.\d+)?\s*(?:mm|毫米|cm|厘米))",
    re.IGNORECASE,
)
_PROSE_WEIGHT_RE = re.compile(
    r"((?:自重|净重|裸重|单只重?量?|整机重?量?|重约|重量)\s*[:：约]?\s*\d[\d,]*(?:\.\d+)?\s*(?:kg|千克|公斤|g|克)"
    r")",
    re.IGNORECASE,
)
_PROSE_MATERIAL_RE = re.compile(
    r"(?:采用|选用|使用|主体材质为?|材质为?|面料为?)\s*([A-Za-z0-9\u4e00-\u9fff+\-/ ]{2,26}(?:丁腈橡胶|天然橡胶|热塑性弹性体|橡胶|NBR|TPE|EVA|PU|碳纤维|全棉|纯棉|实木|铝合金|不锈钢|硅胶|PPSU|尼龙|涤纶|网面|真皮|头层牛皮)(?:材质|材料|面料)?)",
    re.IGNORECASE,
)


def pre_extract_pairs(source_text: str) -> list[dict[str, str]]:
    """Stage 1: Deterministic KV + natural-language prose pre-extraction."""
    if not source_text:
        return []
    # 商品简介可能被目录导入和模型上下文重复拼接。保留段落顺序，去除完全重复段落，
    # 使摘录定位稳定，也避免同一属性被重复计入冲突候选。
    paragraphs = []
    seen_paragraphs = set()
    for paragraph in re.split(r"\r?\n+", source_text):
        normalized = re.sub(r"\s+", " ", paragraph).strip()
        if normalized and normalized not in seen_paragraphs:
            seen_paragraphs.add(normalized)
            paragraphs.append(paragraph)
    source_text = "\n".join(paragraphs)
    pairs: list[dict[str, str]] = []
    seen: set[tuple[str, str]] = set()

    def _add(raw_key: str, raw_val: str, excerpt: str) -> None:
        rk = raw_key.strip()
        rv = raw_val.strip()
        if not rk or not rv:
            return
        sig = (normalize_alias_text(rk), normalize_alias_text(rv))
        if sig in seen:
            return
        seen.add(sig)
        pairs.append({
            "raw_key": rk,
            "raw_value": rv,
            "source_excerpt": excerpt.strip()[:300],
        })

    # 1. Explicit KV lines
    for match in _KV_LINE_RE.finditer(source_text):
        raw_key = match.group(1).strip()
        raw_val = match.group(2).strip()
        if len(raw_key) < 2:
            continue
        _add(raw_key, raw_val, match.group(0))

    # 2. Natural-language prose patterns (handles descriptions without colons)
    for m in _PROSE_THICKNESS_RE.finditer(source_text):
        _add("厚度", m.group(1), m.group(0))

    for m in _PROSE_DIMENSIONS_RE.finditer(source_text):
        _add("产品尺寸", m.group(1), m.group(0))

    for m in _PROSE_WEIGHT_RE.finditer(source_text):
        _add("重量", m.group(1), m.group(0))

    for m in _PROSE_MATERIAL_RE.finditer(source_text):
        _add("材质", m.group(1), m.group(0))

    return pairs


async def llm_extract_specs_and_tags(
    source_text: str,
    category_id: str | None = None,
    timeout_seconds: float = 25.0,
) -> dict[str, Any] | None:
    """Stage 2: Optional controlled LLM structured extraction with strict excerpt grounding.

    Returns None gracefully if LLM credentials/endpoint are unavailable or parsing fails.
    """
    base_url = (
        os.getenv("LLM_BASE_URL")
        or os.getenv("LOCAL_LLM_BASE_URL")
        or os.getenv("OPENAI_BASE_URL")
        or ""
    ).rstrip("/")
    api_key = os.getenv("LLM_API_KEY") or os.getenv("OPENAI_API_KEY") or ""
    model = (
        os.getenv("LLM_MODEL")
        or os.getenv("KNOWLEDGE_LLM_MODEL")
        or os.getenv("OPENAI_MODEL")
        or ""
    )
    if not base_url or not model or not source_text.strip():
        return None

    from zhanggui.core.prompts import render_prompt

    allowed_tags = [f"{t.tag_key}({t.display_label})" for t in SEMANTIC_TAG_TAXONOMY]
    prompt = render_prompt(
        "catalog/spec_extractor_system",
        allowed_tags=", ".join(allowed_tags),
        category_id=category_id or "unknown",
        source_text=source_text[:2500],
    )
    headers = {"Content-Type": "application/json"}
    if api_key:
        headers["Authorization"] = f"Bearer {api_key}"
    try:
        async with httpx.AsyncClient(timeout=timeout_seconds) as client:
            resp = await client.post(
                f"{base_url}/chat/completions",
                headers=headers,
                json={
                    "model": model,
                    "temperature": 0.0,
                    "response_format": {"type": "json_object"},
                    "messages": [{"role": "user", "content": prompt}],
                },
            )
            if resp.status_code != 200:
                logger.debug("Stage 2 LLM returned HTTP %s: %s", resp.status_code, resp.text[:200])
                return None
            content = (resp.json()["choices"][0]["message"]["content"] or "").strip()
            if content.startswith("```"):
                content = re.sub(r"^```(?:json)?\s*|\s*```$", "", content, flags=re.IGNORECASE | re.DOTALL).strip()
            parsed = json.loads(content)
            if not isinstance(parsed, dict):
                return None
            return parsed
    except Exception as exc:
        logger.debug("Stage 2 controlled LLM extraction skipped (%s)", exc)
        return None


_GROUNDING_NUM_UNIT_RE = re.compile(
    r"\d[\d,]*(?:\.\d+)?\s*(?:mm|cm|m|kg|g|ml|l|wh|mah|hz|khz|mhz|ghz|gb|tb|mb|w|v|a|dpi|nits|atm|英寸|毫米|厘米|克|千克|码|页)?",
    re.IGNORECASE,
)


def verify_grounded_spec(corpus: str, raw_value: str, excerpt: str) -> tuple[bool, int | None, int | None]:
    """Strict grounding check: full contiguous excerpt in corpus + numeric/unit tokens preserved."""
    ex = excerpt.strip()
    val = raw_value.strip()
    if not ex or not val or len(ex) > 300:
        return False, None, None
    pos = corpus.find(ex)
    if pos == -1:
        return False, None, None
    if val not in ex:
        return False, None, None
    # Verify every numeric token in raw_value appears verbatim in excerpt (prevents 920g -> 1200g drift)
    val_nums = [m.group(0).replace(",", "").strip().lower() for m in _GROUNDING_NUM_UNIT_RE.finditer(val) if any(ch.isdigit() for ch in m.group(0))]
    ex_compact = ex.replace(",", "").lower()
    if any(tok not in ex_compact for tok in val_nums):
        return False, None, None
    return True, pos, pos + len(ex)


async def extract_specs_and_tags_from_text(
    corpus: str,
    category_id: str | None = None,
    *,
    source_url: str | None = None,
    session: AsyncSession | None = None,
    db_alias_map: dict[str, dict[str, Any]] | None = None,
    db_value_synonyms: dict[tuple[str, str], str] | None = None,
    use_llm: bool = False,
    use_embedding_api: bool = True,
) -> dict[str, Any]:
    """Run full Stage 1 (+ optional Stage 2 LLM) + Stage 3 (L1 -> L2 auto-merge -> Value & Tag) pipeline."""
    raw_pairs = pre_extract_pairs(corpus)
    llm_tags: list[dict[str, Any]] = []

    if use_llm:
        llm_out = await llm_extract_specs_and_tags(corpus, category_id)
        if llm_out:
            for item in llm_out.get("specs") or []:
                if isinstance(item, dict) and item.get("raw_key") and item.get("raw_value"):
                    excerpt = str(item.get("source_excerpt") or "").strip()
                    raw_val_str = str(item["raw_value"]).strip()
                    ok, span_start, span_end = verify_grounded_spec(corpus, raw_val_str, excerpt)
                    if ok:
                        raw_pairs.append({
                            "raw_key": str(item["raw_key"]).strip(),
                            "raw_value": raw_val_str,
                            "source_excerpt": excerpt[:300],
                            "span_start": span_start,
                            "span_end": span_end,
                        })
            for tag_item in llm_out.get("tags") or []:
                if isinstance(tag_item, dict) and tag_item.get("tag_key"):
                    tag_ex = str(tag_item.get("source_excerpt") or "").strip()
                    if not tag_ex or tag_ex in corpus:
                        llm_tags.append(tag_item)

    normalized_items: list[dict[str, Any]] = []
    unmatched_items: list[dict[str, Any]] = []
    alias_lookup = db_alias_map or {}

    for pair in raw_pairs:
        raw_key = pair["raw_key"]
        raw_val = pair["raw_value"]
        norm_key = normalize_alias_text(raw_key)

        canonical_key: str | None = None
        display_label: str | None = None
        match_method = "unmatched"
        confidence = 0.0

        # L1a: DB custom alias lookup
        if norm_key in alias_lookup:
            hit = alias_lookup[norm_key]
            ckey = consolidate_canonical_key(hit["canonical_key"])
            cdef = get_canonical_def(ckey)
            canonical_key = cdef.canonical_key if cdef else hit["canonical_key"]
            display_label = cdef.display_label if cdef else hit["display_label"]
            match_method = "exact_alias"
            confidence = 0.98
        else:
            # L1b: Built-in canonical dictionary + POS modifier stripping
            defn, method = resolve_canonical_key(raw_key, category_id, consolidate=True)
            if defn is not None:
                canonical_key = defn.canonical_key
                display_label = defn.display_label
                match_method = method
                confidence = 0.96 if method == "exact_alias" else (0.93 if method == "pos_normalized_alias" else 0.85)
            else:
                # L2: Vector semantic matching with auto-merge (>= 0.86)
                sem_def, sem_method, sem_score = await match_canonical_key_semantic(
                    raw_key,
                    category_id,
                    session=session,
                    use_embedding_api=use_embedding_api,
                )
                if sem_def is not None:
                    canonical_key = sem_def.canonical_key
                    display_label = sem_def.display_label
                    match_method = sem_method
                    confidence = sem_score

        if canonical_key and display_label:
            if any(entry['canonical_key'] == canonical_key and entry['raw_value'] == raw_val for entry in normalized_items):
                continue
            norm_val, unit = normalize_spec_value(canonical_key, raw_val, db_value_synonyms=db_value_synonyms)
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
                "source_url": source_url,
            })
        else:
            unmatched_items.append({
                "raw_key": raw_key,
                "raw_value": raw_val,
                "source_excerpt": pair["source_excerpt"],
            })

    # Extract controlled semantic tags (deterministic taxonomy + optional grounded LLM tags)
    semantic_tags = extract_semantic_tags(corpus, category_id)
    tag_index = {t["tag_key"] for t in semantic_tags}
    tag_defs = {t.tag_key: t for t in SEMANTIC_TAG_TAXONOMY}
    for lt in llm_tags:
        tkey = str(lt.get("tag_key") or "").strip()
        if tkey in tag_defs and tkey not in tag_index:
            tdef = tag_defs[tkey]
            semantic_tags.append({
                "tag_key": tdef.tag_key,
                "tag_group": tdef.tag_group,
                "display_label": tdef.display_label,
                "matched_term": tdef.display_label,
                "source_excerpt": str(lt.get("source_excerpt") or "")[:255],
                "match_method": "llm_extract",
                "confidence": 0.9,
            })
            tag_index.add(tkey)

    return {
        "extracted_count": len(normalized_items),
        "unmatched_count": len(unmatched_items),
        "semantic_tag_count": len(semantic_tags),
        "items": normalized_items,
        "unmatched": unmatched_items,
        "semantic_tags": semantic_tags,
    }


async def extract_and_normalize_sku_specs(
    session: AsyncSession,
    sku_id: str,
    extra_text: str = "",
    *,
    use_llm: bool = False,
    use_embedding_api: bool = True,
) -> dict[str, Any]:
    """Run full extraction & normalization pipeline for a SKU and return a reviewable proposal (no spec overwrite)."""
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

    # Exclude boilerplate source_note metadata from extraction corpus to avoid noisy KV hits
    note = (row["source_note"] or "").strip()
    if any(marker in note for marker in ("all-220-catalog-index", "目录路径：", "本批次只登记", "本地知识库目录登记")):
        note = ""
    corpus_parts = [
        f"商品名称：{row['product_name']}",
        f"型号：{row['model_code']}",
        row["description"] or "",
        note,
        extra_text or "",
    ]
    corpus = "\n".join(p for p in corpus_parts if p.strip())

    domain = CATEGORY_TO_DOMAIN.get(row["category_id"] or "", "")
    db_aliases = (await session.execute(text("""
        SELECT a.normalized_alias, a.canonical_key, c.display_label, c.value_type, c.canonical_unit
        FROM catalog_attribute_aliases a
        JOIN catalog_canonical_attributes c ON c.canonical_key = a.canonical_key
        WHERE c.status = 'active'
    """))).mappings().all()
    db_alias_map = {r["normalized_alias"]: dict(r) for r in db_aliases}

    db_value_synonyms: dict[tuple[str, str], str] = {}
    try:
        syn_rows = (await session.execute(text("""
            SELECT canonical_key, raw_value_norm, canonical_value
            FROM catalog_value_synonyms
        """))).mappings().all()
        db_value_synonyms = {(r["canonical_key"], r["raw_value_norm"]): r["canonical_value"] for r in syn_rows}
    except Exception:
        # Table may not exist before migration 0021 is applied; built-in VALUE_SYNONYMS still works.
        pass

    result = await extract_specs_and_tags_from_text(
        corpus,
        row["category_id"],
        source_url=row["source_url"],
        session=session,
        db_alias_map=db_alias_map,
        db_value_synonyms=db_value_synonyms,
        use_llm=use_llm,
        use_embedding_api=use_embedding_api,
    )

    existing = (await session.execute(text("""
        SELECT attr.key, attr.label, val.raw_value, val.quality
        FROM catalog_spec_attributes attr LEFT JOIN catalog_spec_values val
          ON val.attribute_id=attr.id AND val.sku_id=:sku
        WHERE attr.category_id=:category
    """), dict(sku=sku_id, category=row['category_id']))).mappings().all()
    conflict_keys = {
        item['canonical_key']
        for item in result['items']
        if any(other['canonical_key'] == item['canonical_key']
               and other['normalized_value'] != item['normalized_value']
               for other in result['items'])
    }
    candidate_values = {
        key: sorted({str(item['normalized_value']) for item in result['items']
                     if item['canonical_key'] == key and item['normalized_value'] is not None})
        for key in {item['canonical_key'] for item in result['items']}
    }
    existing_conflicts: set[str] = set()
    for item in result['items']:
        matches = [attr for attr in existing if attr['key'] == item['canonical_key'] or attr['label'] == item['display_label']]
        item['previous_value'] = matches[0]['raw_value'] if len(matches) == 1 else None
        previous_values = [
            str(match['raw_value']) for match in matches
            if match['quality'] == 'known' and match['raw_value'] is not None
        ]
        previous_normalized_values = []
        for previous_value in previous_values:
            normalized, _ = normalize_spec_value(
                item['canonical_key'], previous_value, db_value_synonyms=db_value_synonyms
            )
            if normalized is not None:
                previous_normalized_values.append(str(normalized))
        previous_normalized = previous_normalized_values[0] if len(previous_normalized_values) == 1 else None
        item['previous_values'] = previous_values
        item['previous_normalized_value'] = previous_normalized
        if (len(set(previous_normalized_values)) > 1
                or (any(value != str(item['normalized_value']) for value in previous_normalized_values)
                    and item['normalized_value'] is not None)):
            existing_conflicts.add(item['canonical_key'])
        if item['source_excerpt'] and item['source_excerpt'] in (row['description'] or ''):
            item['source_url'] = None
        has_grounded_excerpt = bool(item['source_excerpt']) and item['source_excerpt'] in (row['description'] or '')
        item['grounding_status'] = 'description_excerpt' if has_grounded_excerpt else 'document_candidate'
        item['review_required'] = (
            len(matches) != 1
            or not has_grounded_excerpt
            or item['canonical_key'] in conflict_keys
            or item['canonical_key'] in existing_conflicts
        )
        item['review_reason'] = (
            '新候选值与已保存属性值冲突，需人工核对' if item['canonical_key'] in existing_conflicts
            else '同一属性存在互相冲突的候选值' if item['canonical_key'] in conflict_keys
            else '属性未能唯一映射到当前类目字典' if len(matches) != 1
            else '来源摘录不是当前商品简介，需核对资料关联和发布状态'
            if not has_grounded_excerpt
            else None
        )
        item['conflict_status'] = 'conflict' if (
            item['canonical_key'] in conflict_keys or item['canonical_key'] in existing_conflicts
        ) else 'none'
        item['conflict_values'] = sorted({
            *candidate_values.get(item['canonical_key'], []),
            *previous_normalized_values,
        }) if item['canonical_key'] in conflict_keys or item['canonical_key'] in existing_conflicts else []
        item['proposal_status'] = (
            'conflict' if item['conflict_status'] == 'conflict'
            else 'needs_review' if item['review_required']
            else 'ready_for_confirmation'
        )
    return {
        "found": True,
        "sku_id": sku_id,
        "product_name": row["product_name"],
        "category_id": row["category_id"],
        "domain": domain,
        "catalog_version": row["catalog_version"],
        **result,
        "review_summary": {
            "total_candidates": len(result['items']),
            "ready_for_confirmation": sum(item['proposal_status'] == 'ready_for_confirmation' for item in result['items']),
            "needs_review": sum(item['proposal_status'] == 'needs_review' for item in result['items']),
            "conflicts": sum(item['conflict_status'] == 'conflict' for item in result['items']),
            "unmatched": len(result['unmatched']),
        },
    }
