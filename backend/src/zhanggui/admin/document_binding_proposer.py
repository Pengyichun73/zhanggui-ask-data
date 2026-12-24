import asyncio
import json
from pathlib import Path
import re
from typing import Literal

from pydantic import Field

from zhanggui.catalog.schemas import Identifier, StrictModel
from zhanggui.core.errors import PlatformError
from zhanggui.orchestration.models import build_llm


class BindingRecommendation(StrictModel):
    sku_id: Identifier
    confidence: Literal["high", "medium", "low"]
    evidence_excerpt: str = Field(min_length=1, max_length=240)
    reason: str = Field(min_length=1, max_length=200)


class BindingRecommendationList(StrictModel):
    recommendations: list[BindingRecommendation] = Field(default_factory=list, max_length=3)


def _norm_code(value: str) -> str:
    return re.sub(r"[^a-z0-9]+", "", (value or "").lower())


def _tokenize(value: str) -> set[str]:
    return {tok for tok in re.findall(r"[a-z0-9]{2,}|[\u4e00-\u9fff]{2,}", (value or "").lower()) if len(tok) >= 2}


def read_document_excerpt(
    artifacts_dir: str | Path,
    document_id: str,
    revision_id: str,
    title: str,
    source_names: list[str] | None = None,
    max_chars: int = 2400,
) -> str:
    parts: list[str] = [f"文档标题：{title}"]
    if source_names:
        parts.append("来源文件名：" + " / ".join(source_names[:3]))
    chunks_path = Path(artifacts_dir) / document_id / revision_id / "chunks.json"
    if chunks_path.is_file():
        try:
            raw = json.loads(chunks_path.read_text(encoding="utf-8"))
            if isinstance(raw, list):
                collected = []
                total = 0
                for item in raw[:4]:
                    if not isinstance(item, dict):
                        continue
                    text = str(item.get("content") or item.get("text") or "").strip()
                    if not text:
                        continue
                    collected.append(text)
                    total += len(text)
                    if total >= max_chars:
                        break
                if collected:
                    parts.append("文档节选：\n" + "\n---\n".join(collected))
        except Exception:
            pass
    merged = "\n".join(parts)
    return merged[:max_chars]


def screen_sku_candidates(
    doc_title: str,
    excerpt: str,
    sku_rows: list[dict],
    *,
    limit: int = 5,
) -> list[dict]:
    norm_title = _norm_code(doc_title)
    norm_excerpt = _norm_code(excerpt)
    title_tokens = _tokenize(doc_title)
    excerpt_tokens = _tokenize(excerpt)

    scored: list[tuple[int, str, dict]] = []
    for row in sku_rows:
        score = 0
        model_norm = _norm_code(row.get("model_code") or "")
        brand_lower = (row.get("brand") or "").strip().lower()
        name_tokens = _tokenize(row.get("product_name") or "") | _tokenize(row.get("series") or "")

        if len(model_norm) >= 3:
            if model_norm in norm_title:
                score += 120
            elif model_norm in norm_excerpt:
                score += 100
        if len(brand_lower) >= 2:
            if brand_lower in doc_title.lower():
                score += 30
            elif brand_lower in excerpt.lower():
                score += 15
        overlap_title = len(name_tokens & title_tokens)
        overlap_excerpt = len(name_tokens & excerpt_tokens)
        score += min(40, overlap_title * 15 + overlap_excerpt * 8)

        if score > 0:
            scored.append((score, row["sku_id"], {**row, "screen_score": score}))

    scored.sort(key=lambda item: (-item[0], item[1]))
    return [item[2] for item in scored[:limit]]


def _strip_json_fence(text: str) -> str:
    cleaned = (text or "").strip()
    if cleaned.startswith("```"):
        cleaned = re.sub(r"^```(?:json)?\s*", "", cleaned)
        cleaned = re.sub(r"\s*```$", "", cleaned)
    return cleaned.strip()


async def recommend_document_bindings(
    settings,
    *,
    document_title: str,
    excerpt: str,
    candidates: list[dict],
) -> list[BindingRecommendation]:
    if not candidates:
        return []
    allowed_ids = {item["sku_id"] for item in candidates}
    prompt_candidates = [
        {
            "sku_id": item["sku_id"],
            "brand": item.get("brand"),
            "model_code": item.get("model_code"),
            "product_name": item.get("product_name"),
            "series": item.get("series"),
        }
        for item in candidates
    ]
    user_payload = json.dumps(
        {"document_title": document_title, "document_excerpt": excerpt, "candidates": prompt_candidates},
        ensure_ascii=False,
    )
    system_prompt = (
        "你是企业商品资料绑定审核助手。请根据给定的知识文档标题与节选，从 candidates 列表中判断该文档适用于哪几个候选商品（最多3个；若均不匹配返回空数组）。"
        "严格遵守：\n"
        "1. 只能从 candidates 的 sku_id 中选择，严禁编造或修改 sku_id。\n"
        "2. 型号必须精确对应，避免将同系列不同型号（如 AC86U 与 AC68U）混淆；系列通用手册可推荐多个适用型号。\n"
        "3. evidence_excerpt 必须摘录文档标题或节选中支持该判断的原文片段（不超过240字），reason 简述匹配依据（不超过200字）。\n"
        "4. 只输出严格 JSON 对象，格式为：{\"recommendations\":[{\"sku_id\":\"...\",\"confidence\":\"high|medium|low\",\"evidence_excerpt\":\"...\",\"reason\":\"...\"}]}。"
    )
    try:
        async with asyncio.timeout(30):
            message = await build_llm(settings).ainvoke([
                ("system", system_prompt),
                ("human", user_payload),
            ])
        raw_text = _strip_json_fence(getattr(message, "text", None) or str(getattr(message, "content", "")))
        parsed = BindingRecommendationList.model_validate_json(raw_text)
    except (ValueError, TypeError):
        raise PlatformError("ADMIN_PROPOSAL_INVALID", "模型返回的绑定推荐格式无效，未保存提案。", 502) from None
    except Exception:
        raise PlatformError("ADMIN_PROPOSAL_MODEL_UNAVAILABLE", "AI 文档绑定推荐暂不可用，未执行任何修改。", 503) from None

    seen: set[str] = set()
    for rec in parsed.recommendations:
        if rec.sku_id not in allowed_ids or rec.sku_id in seen:
            raise PlatformError("ADMIN_PROPOSAL_INVALID", "模型推荐了候选范围外或重复的型号，未保存提案。", 502)
        seen.add(rec.sku_id)
    return parsed.recommendations
