from __future__ import annotations

import re
from typing import Literal

from pydantic import BaseModel, Field

from zhanggui.core.prompts import render_prompt

FigureRole = Literal[
    "cover_promo",
    "logo_banner",
    "feature_overview",
    "spec_table",
    "hardware_diagram",
    "wiring_guide",
    "curve_chart",
    "ui_screenshot",
    "troubleshooting",
]

_GENERIC_CAPTION_RE = re.compile(
    r"(?:datasheet-p\d+-img\d+|psref-p\d+-img\d+|user-guide-p\d+|规格手册第\s*\d+\s*页原件|物理第\s*\d+\s*页|第\s*\d+\s*页|原手册|原厂规格书|仅展示原图与图注|不推导未经确认数值)",
    re.IGNORECASE,
)
_URL_RE = re.compile(r"(?:www\.\S+|https?://\S+)", re.IGNORECASE)
_COVER_CAPTION_RE = re.compile(r"(?:cover|logo|banner|watermark|封面|宣传图|标志|商标)", re.IGNORECASE)


class FigureSemanticRecord(BaseModel):
    figure_role: FigureRole = "feature_overview"
    is_substantive: bool = True
    semantic_summary: str = Field(default="", max_length=400)
    capabilities_or_topics: list[str] = Field(default_factory=list, max_length=8)
    answerable_intents: list[str] = Field(default_factory=list, max_length=6)


def build_figure_extract_prompt(
    *,
    caption: str,
    page_text: str,
    document_title: str,
) -> str:
    return render_prompt(
        "knowledge/figure_semantic_extract",
        document_title=(document_title or "").strip()[:200],
        caption=(caption or "").strip()[:300],
        page_text=(page_text or "").strip()[:2000],
    )


def strip_figure_noise(text: str, entity_tokens: set[str] | None = None) -> str:
    cleaned = _URL_RE.sub(" ", text or "")
    cleaned = _GENERIC_CAPTION_RE.sub(" ", cleaned)
    if entity_tokens:
        for tok in sorted(entity_tokens, key=len, reverse=True):
            cleaned = re.sub(re.escape(tok), " ", cleaned, flags=re.IGNORECASE)
    return re.sub(r"\s+", " ", cleaned).strip()


def is_non_substantive_figure(
    caption: str,
    width: int | None,
    height: int | None,
    entity_tokens: set[str] | None = None,
) -> bool:
    """Fast deterministic gate rejecting tiny logos/banners and pure label/cover captions."""
    w = width or 0
    h = height or 0
    if w > 0 and h > 0 and w < 420 and h < 240:
        return True
    if _COVER_CAPTION_RE.search(caption or ""):
        return True
    cleaned = strip_figure_noise(caption or "", entity_tokens)
    meaningful = re.sub(r"[\d\s\-_/\\|.,;:!?()\[\]{}·•©®™\"'“”‘’、，。；：！？]+", "", cleaned)
    return len(meaningful) < 2
