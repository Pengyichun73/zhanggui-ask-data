from __future__ import annotations

import asyncio
import hashlib
import hmac
import io
import logging
import os
import re
import tempfile
import time
from datetime import UTC, datetime
from pathlib import Path
from typing import Any
from urllib.parse import urlencode

from pydantic import BaseModel, Field
from sqlalchemy import select

from zhanggui.catalog.evidence import _signing_secret
from zhanggui.core.async_io import blocking_io
from zhanggui.core.errors import PlatformError
from zhanggui.knowledge.ingestion.artifacts import Artifacts, file_hash, source_path
from zhanggui.knowledge.ingestion.models import KnowledgeDocument, KnowledgeSource
from zhanggui.knowledge.originals import ORIGINAL_HEADERS, authorize_evidence, check_original_permission
from zhanggui.knowledge.scope import canonical_text

logger = logging.getLogger(__name__)

_TICKET_TTL_SECONDS = 300
_HEX64 = re.compile(r"^[0-9a-f]{64}$")
_SPLIT_RE = re.compile(r"[\r\n。；！？；;!?]+")


class CitationPreviewRequest(BaseModel):
    revision_id: str | None = Field(default=None, max_length=64)
    run_id: str | None = Field(default=None, max_length=128)
    page: int = Field(default=1, ge=1)
    page_end: int | None = Field(default=None, ge=1)
    auto_locate: bool = Field(default=True)
    query: str | None = Field(default=None, max_length=500)
    document_title: str | None = Field(default=None, max_length=256)
    excerpt: str | None = Field(default=None, max_length=2000)
    citation_id: str | None = Field(default=None, max_length=128)


def knowledge_page_signature(
    settings: Any,
    document_id: str,
    revision_id: str,
    page: int,
    owner_id: str,
    run_id: str,
    expires: int,
    canvas: str = "pdf",
) -> str:
    msg = f"kb-evidence-page-v2\n{canvas}\n{document_id}\n{revision_id}\n{page}\n{owner_id}\n{run_id}\n{expires}".encode("utf-8")
    secret = _signing_secret(settings)
    if not secret:
        raise PlatformError("EVIDENCE_RENDER_UNAVAILABLE", "预览签名密钥未配置，当前仅可查看摘录。", 503)
    return hmac.digest(secret, msg, "sha256").hex()


def verify_knowledge_page_signature(
    settings: Any,
    document_id: str,
    revision_id: str,
    page: int,
    owner_id: str,
    run_id: str,
    expires: int,
    sig: str,
    canvas: str = "pdf",
) -> None:
    if expires < int(time.time()):
        raise PlatformError("EVIDENCE_SIGNATURE_EXPIRED", "预览链接已过期，请刷新重试。", 403)
    expected = knowledge_page_signature(settings, document_id, revision_id, page, owner_id, run_id, expires, canvas)
    if not hmac.compare_digest(expected, (sig or "").lower()):
        raise PlatformError("EVIDENCE_SIGNATURE_EXPIRED", "预览签名校验失败。", 403)


_COVER_SPEC_RE = re.compile(r"\d+\s*(?:Mbps|Gbps|GHz|MHz|dBi|mm|Wh|mAh|V|A|W|Hz|端口|网口|WAN|LAN)\b", re.IGNORECASE)
_COVER_KV_RE = re.compile(r"[:：]\s*\S")
_URL_PREFIX_RE = re.compile(r"^(?:www\.|https?://)", re.IGNORECASE)
_COPYRIGHT_RE = re.compile(r"(?:copyright\s*©?\s*\d{4}|all rights reserved)", re.IGNORECASE)
_MARGIN_BOILERPLATE_RE = re.compile(
    r"(?:owner'?s\s+manual|user\s+(?:manual|guide)|product\s+specifications\s+reference|"
    r"\bdatasheet\b|\b\d+\s+of\s+\d+\b|\bseries\b.{0,28}(?:manual|guide|watch|router|monitor))",
    re.IGNORECASE,
)
_SPEC_TOKEN_RE = re.compile(
    r"(?:\d+\s*[\*×x]\s*\d+(?:/\d+)*\s*(?:Mbps|Gbps|dBi|mm|cm)?|\b\d+(?:/\d+)+\s*(?:Mbps|Gbps)\b|\b(?:WAN|LAN)\s*ports?\b|\bIEEE\s*802\.\d+[a-z0-9/]*\b|\b\d+(?:\.\d+)?\s*(?:~|-|–)\s*\d+(?:\.\d+)?\s*(?:VAC|VDC|V|A|W|Hz|°C|dBi|cd/m²?|nit|Wh|mAh)\b)",
    re.IGNORECASE,
)


def _extract_entity_tokens(document_title: str | None, query: str | None = None) -> set[str]:
    from zhanggui.knowledge.retrieval import entity_tokens_from_titles

    return entity_tokens_from_titles([t for t in (document_title, query) if t])


def _is_pure_label_text(text: str, entity_tokens: set[str] | None = None) -> bool:
    cleaned = re.sub(r"(?:www\.\S+|https?://\S+)", " ", canonical_text(text or ""), flags=re.IGNORECASE)
    cleaned = _COPYRIGHT_RE.sub(" ", cleaned)
    if entity_tokens:
        for tok in sorted(entity_tokens, key=len, reverse=True):
            canon_tok = canonical_text(tok)
            if canon_tok:
                cleaned = re.sub(re.escape(canon_tok), " ", cleaned, flags=re.IGNORECASE)
    cleaned = re.sub(r"[\d\s\-_/\\|.,;:!?()\[\]{}·•©®™\"'“”‘’、，。；：！？]+", "", cleaned)
    return len(cleaned) < 4


def _is_margin_boilerplate_box(box: list[float], text: str, entity_tokens: set[str] | None = None) -> bool:
    is_top_or_bottom = box[3] < 0.08 or box[1] > 0.91
    if not is_top_or_bottom:
        return False
    return (
        not (text or "").strip()
        or _is_pure_label_text(text, entity_tokens)
        or bool(_URL_PREFIX_RE.search(text or ""))
        or bool(_COPYRIGHT_RE.search(text or ""))
        or bool(_MARGIN_BOILERPLATE_RE.search(text or ""))
    )


def _is_cover_promo_page_text(text: str, page_number: int, total_pages: int) -> bool:
    if total_pages <= 1 or page_number != 1:
        return False
    compact = re.sub(r"\s+", "", text or "")
    if len(compact) >= 160:
        return False
    if _COVER_SPEC_RE.search(text or "") or _COVER_KV_RE.search(text or ""):
        return False
    return True


def _candidate_needles(
    excerpt: str,
    *,
    query: str | None = None,
    entity_tokens: set[str] | None = None,
    max_needles: int = 12,
) -> list[tuple[str, str]]:
    """Return prioritized (needle, match_strategy) pairs excluding bare product-label boilerplate."""
    if not excerpt:
        return []
    query_tokens: set[str] = set()
    if query:
        for tok in re.findall(r"[A-Za-z0-9]{2,}|[\u3400-\u9fff]{2,}", query.casefold()):
            if not entity_tokens or tok not in entity_tokens:
                query_tokens.add(tok)

    raw_parts = _SPLIT_RE.split(excerpt)
    scored_exact: list[tuple[tuple[int, int, int], str]] = []
    seen: set[str] = set()
    for part in raw_parts:
        clean = " ".join(part.strip().split())
        if len(clean) < 6:
            continue
        stripped = re.sub(r"^(?:www\.\S+|https?://\S+)\s+", "", clean, flags=re.IGNORECASE).strip()
        base = stripped if stripped else clean
        candidates = [base[:36], base[:22], base[:14]] if len(base) > 36 else [base]
        for item in candidates:
            item = item.strip()
            if len(item) < 6 or item in seen:
                continue
            if _is_pure_label_text(item, entity_tokens):
                continue
            seen.add(item)
            item_cf = item.casefold()
            overlap = sum(1 for qt in query_tokens if qt in item_cf)
            has_spec = 1 if _COVER_SPEC_RE.search(item) or _SPEC_TOKEN_RE.search(item) else 0
            scored_exact.append(((overlap, has_spec, 1 if len(item) >= 12 else 0), item))

    scored_exact.sort(key=lambda pair: pair[0], reverse=True)
    needles: list[tuple[str, str]] = [(item, "dynamic_exact") for _, item in scored_exact[:max_needles]]

    for tok_match in _SPEC_TOKEN_RE.findall(excerpt):
        tok = tok_match.strip()
        if len(tok) >= 4 and tok not in seen and not _is_pure_label_text(tok, entity_tokens):
            seen.add(tok)
            needles.append((tok, "dynamic_spec_token"))

    if scored_exact:
        top_clause = scored_exact[0][1]
        if len(top_clause) >= 12:
            for start in range(0, max(1, len(top_clause) - 9), 5):
                win = top_clause[start:start + 10].strip()
                if len(win) >= 8 and win not in seen and not _is_pure_label_text(win, entity_tokens):
                    seen.add(win)
                    needles.append((win, "dynamic_fuzzy"))
                if len(needles) >= max_needles + 6:
                    break
    return needles[:max_needles + 6]


def _valid_box(box: Any) -> bool:
    if not isinstance(box, list) or len(box) != 4 or not all(type(v) in (int, float) for v in box):
        return False
    x1, y1, x2, y2 = box
    return 0 <= x1 < x2 <= 1 and 0 <= y1 < y2 <= 1 and box != [0, 0, 1, 1]


def _clamp_box(x1: float, y1: float, x2: float, y2: float, pad: float = 0.004) -> list[float]:
    return [
        round(max(0.0, min(1.0, x1 - pad)), 4),
        round(max(0.0, min(1.0, y1 - pad)), 4),
        round(max(0.0, min(1.0, x2 + pad)), 4),
        round(max(0.0, min(1.0, y2 + pad)), 4),
    ]


_GENERIC_BILINGUAL_STOPWORDS = frozenset({
    "the", "and", "for", "with", "from", "that", "this", "are", "was", "has", "have",
    "page", "pages", "manual", "guide", "user", "owner", "series", "features", "layout",
    "how", "what", "which", "where", "can", "into", "via",
})


def _bilingual_query_needles(query: str, entity_tokens: set[str] | None = None) -> list[tuple[str, str]]:
    from zhanggui.knowledge.retrieval import expand_technical_query

    expanded = expand_technical_query(query or "")
    words = [
        w for w in re.findall(r"[A-Za-z][A-Za-z0-9.\-]{2,24}", expanded)
        if w.casefold() not in _GENERIC_BILINGUAL_STOPWORDS
        and (not entity_tokens or w.casefold() not in entity_tokens)
    ]
    seen: set[str] = set()
    needles: list[tuple[str, str]] = []
    # Two-word English phrases first (more specific on spec/hardware pages)
    for i in range(len(words) - 1):
        phrase = f"{words[i]} {words[i + 1]}"
        key = phrase.casefold()
        if key not in seen and not _is_pure_label_text(phrase, entity_tokens):
            seen.add(key)
            needles.append((phrase, "dynamic_query_bilingual"))
    for w in words:
        key = w.casefold()
        if key not in seen and not _is_pure_label_text(w, entity_tokens):
            seen.add(key)
            needles.append((w, "dynamic_query_bilingual"))
    return needles[:12]


def _search_page_bboxes(
    page: Any,
    page_number: int,
    excerpt: str,
    *,
    query: str | None = None,
    entity_tokens: set[str] | None = None,
    max_boxes: int = 4,
) -> tuple[list[dict[str, Any]], str]:
    is_fig_caption = (excerpt or "").lstrip().startswith("[已登记图示")
    needles = [] if is_fig_caption else _candidate_needles(excerpt, query=query, entity_tokens=entity_tokens)
    if needles and not is_fig_caption and excerpt.strip():
        needles.insert(0, (excerpt.strip(), "full_excerpt"))
    if not needles and query:
        needles = _bilingual_query_needles(query, entity_tokens)
    if not needles:
        return [], "none"
    page_w, page_h = page.get_size()
    if page_w <= 0 or page_h <= 0 or page.get_rotation() != 0:
        return [], "none"
    textpage = page.get_textpage()
    raw_boxes: list[list[float]] = []
    matched_text = ""
    matched_strategy = "none"
    try:
        def _run_search(candidates: list[tuple[str, str]]) -> bool:
            nonlocal raw_boxes, matched_text, matched_strategy
            for needle, strategy in candidates:
                searcher = textpage.search(needle, match_case=strategy == "full_excerpt")
                hit = searcher.get_next()
                if hit is None:
                    continue
                if searcher.get_next() is not None:
                    continue
                char_idx, char_count = hit
                rect_count = textpage.count_rects(char_idx, char_count)
                candidate_boxes: list[list[float]] = []
                for i in range(min(rect_count, 8)):
                    left, bottom, right, top = textpage.get_rect(i)
                    x1 = left / page_w
                    y1 = (page_h - top) / page_h
                    x2 = right / page_w
                    y2 = (page_h - bottom) / page_h
                    if _valid_box([x1, y1, x2, y2]):
                        box = _clamp_box(x1, y1, x2, y2)
                        if not _is_margin_boilerplate_box(box, needle, entity_tokens):
                            candidate_boxes.append(box)
                if candidate_boxes:
                    raw_boxes = candidate_boxes
                    matched_text = needle
                    complete = len(candidate_boxes) == rect_count <= max_boxes
                    matched_strategy = strategy if complete or strategy != "full_excerpt" else "dynamic_exact"
                    return True
            return False

        if not _run_search(needles) and not is_fig_caption and query:
            fallback_needles = _bilingual_query_needles(query, entity_tokens)
            if fallback_needles:
                _run_search(fallback_needles)
    finally:
        textpage.close()
    boxes = [box for box in raw_boxes if _valid_box(box)][:max_boxes]
    if not boxes:
        return [], "none"
    return [
        {"page": page_number, "bbox": box, "text": matched_text, "kind": "text_block", "confidence": 0.9}
        for box in boxes
    ], matched_strategy


def extract_page_text_bboxes(
    pdf_path: Path,
    page_number: int,
    excerpt: str,
    max_boxes: int = 4,
    *,
    query: str | None = None,
    entity_tokens: set[str] | None = None,
) -> tuple[dict[str, int] | None, list[dict[str, Any]], int, str]:
    import pypdfium2 as pdfium

    pdf = pdfium.PdfDocument(str(pdf_path))
    try:
        total_pages = len(pdf)
        if not 1 <= page_number <= total_pages:
            return None, [], total_pages, "none"
        page = pdf[page_number - 1]
        pw, ph = page.get_size()
        if page.get_rotation() != 0:
            return None, [], total_pages, "none"
        dims = {"width": int(round(pw)), "height": int(round(ph))}
        highlights, strategy = _search_page_bboxes(
            page, page_number, excerpt, query=query, entity_tokens=entity_tokens, max_boxes=max_boxes
        )
        return dims, highlights, total_pages, strategy
    finally:
        pdf.close()


def locate_best_evidence_page(
    pdf_path: Path,
    page_start: int,
    page_end: int | None,
    excerpt: str,
    *,
    auto_locate: bool = True,
    max_boxes: int = 4,
    query: str | None = None,
    entity_tokens: set[str] | None = None,
) -> tuple[int, dict[str, int] | None, list[dict[str, Any]], int, str]:
    import pypdfium2 as pdfium

    pdf = pdfium.PdfDocument(str(pdf_path))
    try:
        total_pages = len(pdf)
        if total_pages <= 0:
            return max(1, page_start), None, [], 0, "none"
        start_p = max(1, min(page_start, total_pages))
        if not auto_locate:
            page = pdf[start_p - 1]
            pw, ph = page.get_size()
            dims = {"width": int(round(pw)), "height": int(round(ph))}
            highlights, strategy = _search_page_bboxes(
                page, start_p, excerpt, query=query, entity_tokens=entity_tokens, max_boxes=max_boxes
            )
            return start_p, dims, highlights, total_pages, strategy

        end_p = min(total_pages, max(page_end or start_p, start_p), start_p + 4)
        best_score: tuple[int, int, int, int, int, int] | None = None
        best_result: tuple[int, dict[str, int] | None, list[dict[str, Any]], int, str] = (
            start_p, None, [], total_pages, "none"
        )
        for p in range(start_p, end_p + 1):
            page = pdf[p - 1]
            pw, ph = page.get_size()
            dims = {"width": int(round(pw)), "height": int(round(ph))}
            tp = page.get_textpage()
            try:
                page_text = tp.get_text_range() or ""
            finally:
                tp.close()
            is_cover = _is_cover_promo_page_text(page_text, p, total_pages)
            boxes, strategy = _search_page_bboxes(
                page, p, excerpt, query=query, entity_tokens=entity_tokens, max_boxes=max_boxes
            )
            has_substantive_box = any(
                not _is_pure_label_text(str(b.get("text") or ""), entity_tokens)
                for b in boxes
            )
            score = (
                int(has_substantive_box),
                int(bool(boxes)),
                int(p == start_p),
                int(not is_cover),
                len(boxes),
                -p,
            )
            if best_score is None or score > best_score:
                best_score = score
                best_result = (p, dims, boxes, total_pages, strategy)
        return best_result
    finally:
        pdf.close()


def enrich_chunks_with_bboxes(
    pdf_path: Path,
    chunks: list[dict[str, Any]],
    *,
    entity_tokens: set[str] | None = None,
) -> tuple[list[dict[str, Any]], int]:
    import pypdfium2 as pdfium

    hits = 0
    pdf = pdfium.PdfDocument(str(pdf_path))
    try:
        total_pages = len(pdf)
        by_page: dict[int, list[dict[str, Any]]] = {}
        for chunk in chunks:
            if not isinstance(chunk, dict):
                continue
            p = int(chunk.get("page_start") or 1)
            if 1 <= p <= total_pages:
                by_page.setdefault(p, []).append(chunk)
        for p, page_chunks in by_page.items():
            page = pdf[p - 1]
            for chunk in page_chunks:
                try:
                    found, _ = _search_page_bboxes(
                        page, p, str(chunk.get("content") or ""), entity_tokens=entity_tokens, max_boxes=2
                    )
                    if found:
                        chunk["bboxes"] = [
                            {"page": item["page"], "bbox": item["bbox"], "text": item["text"], "kind": item["kind"]}
                            for item in found
                        ]
                        hits += 1
                except Exception:
                    continue
    finally:
        pdf.close()
    return chunks, hits


def _page_cache_path(settings: Any, document_id: str, revision_id: str, page_number: int) -> Path:
    if not _HEX64.match(document_id):
        raise PlatformError("RESOURCE_NOT_FOUND", "文档标识无效。", 404)
    rev_key = revision_id if _HEX64.match(revision_id or "") else "latest"
    return Path(settings.knowledge_artifacts_dir) / document_id / rev_key / "pages" / f"p{page_number}.webp"


def render_pdf_page_webp(
    settings: Any,
    pdf_path: Path,
    document_id: str,
    revision_id: str,
    page_number: int,
) -> tuple[bytes, dict[str, int]]:
    from PIL import Image
    import pypdfium2 as pdfium

    cache_file = _page_cache_path(settings, document_id, revision_id, page_number)
    if cache_file.is_file():
        data = cache_file.read_bytes()
        with Image.open(io.BytesIO(data)) as img:
            return data, {"width": img.width, "height": img.height}

    pdf = pdfium.PdfDocument(str(pdf_path))
    try:
        if not 1 <= page_number <= len(pdf):
            raise PlatformError("INVALID_PREVIEW_PAGE", "请求页码超出文档总页数。", 422)
        page = pdf[page_number - 1]
        scale = min(2.0, 2200 / max(page.get_size()))
        pil_img = page.render(scale=scale).to_pil()
        dims = {"width": pil_img.width, "height": pil_img.height}
        buf = io.BytesIO()
        pil_img.save(buf, format="WEBP", quality=84)
        data = buf.getvalue()
    finally:
        pdf.close()

    try:
        cache_file.parent.mkdir(parents=True, exist_ok=True)
        fd, tmp_name = tempfile.mkstemp(prefix=".page-", dir=cache_file.parent)
        try:
            with os.fdopen(fd, "wb") as fp:
                fp.write(data)
            os.replace(tmp_name, cache_file)
        except Exception:
            if os.path.exists(tmp_name):
                os.unlink(tmp_name)
    except Exception:
        logger.debug("Skipping page cache write for %s p%s", document_id[:12], page_number)
    return data, dims


async def resolve_pdf_file(settings: Any, session_factory: Any, document_id: str) -> Path | None:
    if not _HEX64.match(document_id):
        return None
    candidate = Artifacts(Path(settings.knowledge_original_dir)).original(document_id)
    if candidate.is_file() and await blocking_io(file_hash, candidate) == document_id:
        return candidate
    if session_factory is None:
        return None
    async with session_factory() as session:
        sources = list(
            await session.scalars(select(KnowledgeSource).where(KnowledgeSource.published_sha256 == document_id))
        )
    src_root = Path(settings.knowledge_source_dir)
    for src in sources:
        try:
            resolved = source_path(src_root, src.relative_path)
            if resolved.suffix.lower() == ".pdf" and resolved.is_file() and await blocking_io(file_hash, resolved) == document_id:
                return resolved
        except Exception:
            continue
    return None


async def _is_authorized_for_preview(
    request: Any,
    owner_id: str,
    document_id: str,
    revision_id: str | None,
    run_id: str | None,
) -> tuple[bool, str | None]:
    state = request.app.state
    settings = state.settings
    check_original_permission(settings, owner_id)
    if settings.environment == 'local' and any(request.headers.get(name) for name in ('x-zhanggui-subject', 'x-zhanggui-gateway-key')):
        raise PlatformError("ORIGINAL_FORBIDDEN", "原件页图需要独立认证身份。", 403)
    if run_id:
        if not revision_id or not _HEX64.match(revision_id):
            return False, None
        await authorize_evidence(
            settings, state.session_factory, state.customer_session_factory, owner_id, document_id, revision_id, run_id
        )
        return True, revision_id
    if state.session_factory is not None:
        from zhanggui.knowledge.visibility import readable_ids
        async with state.session_factory() as session:
            published = await session.scalar(select(KnowledgeDocument.published_revision_id).where(
                KnowledgeDocument.id == document_id,
                KnowledgeDocument.id.in_(readable_ids(owner_id))))
            if published and (revision_id is None or published == revision_id):
                return True, published
    return False, None


async def _resolve_minio_figure_page(
    session_factory: Any,
    document_id: str,
    revision_id: str,
    requested_page: int,
) -> Any | None:
    if session_factory is None:
        return None
    from zhanggui.knowledge.ingestion.models import KnowledgeFigureAsset

    async with session_factory() as session:
        assets = list(await session.scalars(
            select(KnowledgeFigureAsset).where(
                KnowledgeFigureAsset.document_id == document_id,
                KnowledgeFigureAsset.revision_id == revision_id,
                KnowledgeFigureAsset.status == "active",
                KnowledgeFigureAsset.page_number == requested_page,
            ).limit(2)
        ))
    # 同页多图缺少唯一映射，不能默认选第一张。
    return assets[0] if len(assets) == 1 else None


async def build_citation_preview(
    request: Any,
    owner_id: str,
    document_id: str,
    payload: CitationPreviewRequest,
) -> dict[str, Any]:
    if not _HEX64.match(document_id):
        return {
            "document_id": document_id,
            "revision_id": payload.revision_id,
            "page": payload.page,
            "page_count": None,
            "preview_mode": "excerpt_only",
            "signed_page_url": None,
            "expires_at": None,
            "page_dimensions": None,
            "highlights": [],
            "fallback_reason": "UNARCHIVED_REFERENCE",
            "page_source": "none",
            "match_strategy": "none",
        }

    state = request.app.state
    settings = state.settings
    authorized, effective_rev = await _is_authorized_for_preview(
        request, owner_id, document_id, payload.revision_id, payload.run_id
    )
    if not authorized or not effective_rev:
        return {
            "document_id": document_id,
            "revision_id": payload.revision_id,
            "page": payload.page,
            "page_count": None,
            "preview_mode": "excerpt_only",
            "signed_page_url": None,
            "expires_at": None,
            "page_dimensions": None,
            "highlights": [],
            "fallback_reason": "PRIVATE_DOCUMENT_RESTRICTED",
            "visibility": "private",
            "page_source": "none",
            "match_strategy": "none",
        }

    pdf_path = await resolve_pdf_file(settings, state.session_factory, document_id)
    if pdf_path is None:
        fig_asset = (await _resolve_minio_figure_page(state.session_factory, document_id, effective_rev, payload.page)
            if settings.knowledge_governance_read_enabled and settings.knowledge_figures_enabled else None)
        if fig_asset is None:
            return {
                "document_id": document_id,
                "revision_id": effective_rev,
                "page": payload.page,
                "page_count": None,
                "preview_mode": "excerpt_only",
                "signed_page_url": None,
                "expires_at": None,
                "page_dimensions": None,
                "highlights": [],
                "fallback_reason": "PDF_NOT_AVAILABLE",
                "page_source": "none",
                "match_strategy": "none",
            }
        fig_page = int(fig_asset.page_number or payload.page)
        # 图示不具备整页坐标，签名同时绑定图件和内容，防止取图时切换画布。
        canvas = f"figure:{fig_asset.id}:{fig_asset.sha256}"
        expires = int(time.time()) + _TICKET_TTL_SECONDS
        run_id_val = payload.run_id or ""
        sig = knowledge_page_signature(settings, document_id, effective_rev, fig_page, owner_id, run_id_val, expires, canvas)
        qs = urlencode({"rev": effective_rev, "run_id": run_id_val, "expires": expires, "sig": sig})
        signed_url = f"/api/v1/knowledge/evidence-pages/{document_id}/{fig_page}/content?{qs}"
        dims = {"width": int(fig_asset.width), "height": int(fig_asset.height)} if fig_asset.width and fig_asset.height else None
        return {
            "document_id": document_id,
            "revision_id": effective_rev,
            "page": fig_page,
            "page_count": None,
            "preview_mode": "page_image",
            "signed_page_url": signed_url,
            "expires_at": datetime.fromtimestamp(expires, UTC).isoformat(),
            "page_dimensions": dims,
            "highlights": [],
            "fallback_reason": "BBOX_UNAVAILABLE",
            "page_source": "minio_figure",
            "match_strategy": "figure_page",
        }

    highlights: list[dict[str, Any]] = []
    dims: dict[str, int] | None = None
    total_pages: int | None = None
    match_strategy = "none"
    entity_tokens = _extract_entity_tokens(payload.document_title, payload.query)

    # 只采纳本修订唯一片段中与当前摘录相符的候选框，不借用同页商品锚点。
    if _HEX64.match(effective_rev) and payload.citation_id and payload.excerpt:
        artifacts = Artifacts(Path(settings.knowledge_artifacts_dir))
        chunks = await blocking_io(artifacts.read, document_id, effective_rev, "chunks.json")
        matches = [
            ch for ch in chunks if isinstance(ch, dict) and ch.get("chunk_id") == payload.citation_id
            and ch.get("document_id", document_id) == document_id and ch.get("revision_id", effective_rev) == effective_rev
        ] if isinstance(chunks, list) else []
        if len(matches) == 1 and isinstance(matches[0].get("bboxes"), list):
            for box in matches[0]["bboxes"]:
                if not isinstance(box, dict) or box.get("page") != payload.page or not _valid_box(box.get("bbox")):
                    continue
                text = str(box.get("text") or "").strip()
                if text and text in payload.excerpt and not _is_pure_label_text(text, entity_tokens):
                    highlights.append(box)
            if highlights:
                highlights = highlights[:4]
                match_strategy = "precomputed_chunk"

    excerpt_text = (payload.excerpt or "").strip()
    query_text = (payload.query or "").strip()
    cache = getattr(state, "cache", None)
    excerpt_sig = hashlib.sha256(repr((query_text, excerpt_text, payload.document_title)).encode("utf-8")).hexdigest()
    resolved_page = payload.page
    should_auto_locate = bool(payload.auto_locate and not highlights and payload.page_end and payload.page_end > payload.page)

    async def _compute_page_locate():
        if should_auto_locate:
            return await blocking_io(
                locate_best_evidence_page,
                pdf_path,
                payload.page,
                payload.page_end,
                excerpt_text,
                auto_locate=True,
                max_boxes=4,
                query=query_text or None,
                entity_tokens=entity_tokens,
            )
        d, b, tp, st = await blocking_io(
            extract_page_text_bboxes,
            pdf_path,
            payload.page,
            excerpt_text,
            4,
            query=query_text or None,
            entity_tokens=entity_tokens,
        )
        return payload.page, d, b, tp, st

    cache_key = (
        f"kb:bbox:v6:{document_id}:{effective_rev}:{payload.page}:{payload.page_end or 0}:{int(should_auto_locate)}:{excerpt_sig}"
    )
    if cache is not None:
        located = await cache.get_or_set(cache_key, 600, _compute_page_locate)
    else:
        located = await _compute_page_locate()
    loc_page, dims, dynamic_boxes, total_pages, dyn_strategy = located
    if should_auto_locate and loc_page != payload.page:
        resolved_page = loc_page
        highlights = dynamic_boxes
        match_strategy = dyn_strategy
    elif dynamic_boxes and (not highlights or dyn_strategy == "full_excerpt"):
        highlights = dynamic_boxes
        match_strategy = dyn_strategy

    if not total_pages or not 1 <= payload.page <= resolved_page <= total_pages:
        raise PlatformError("INVALID_PREVIEW_PAGE", "引用页超出文档范围。", 422)
    safe_page = resolved_page
    if not dims:
        highlights, match_strategy = [], "none"
    if match_strategy == "full_excerpt" and (not payload.auto_locate or payload.page_end not in (None, payload.page)):
        match_strategy = "dynamic_exact"
    expires = int(time.time()) + _TICKET_TTL_SECONDS
    run_id_val = payload.run_id or ""
    sig = knowledge_page_signature(settings, document_id, effective_rev, safe_page, owner_id, run_id_val, expires)
    qs = urlencode({"rev": effective_rev, "run_id": run_id_val, "expires": expires, "sig": sig})
    signed_url = f"/api/v1/knowledge/evidence-pages/{document_id}/{safe_page}/content?{qs}"

    return {
        "document_id": document_id,
        "revision_id": effective_rev,
        "page": safe_page,
        "page_count": total_pages,
        "preview_mode": "bbox" if highlights else "page_image",
        "signed_page_url": signed_url,
        "expires_at": datetime.fromtimestamp(expires, UTC).isoformat(),
        "page_dimensions": dims,
        "highlights": highlights,
        "fallback_reason": None if highlights else "BBOX_UNAVAILABLE",
        "page_source": "pdf_render",
        "match_strategy": match_strategy,
    }


async def read_knowledge_page_content(
    request: Any,
    owner_id: str,
    document_id: str,
    page: int,
    rev: str,
    run_id: str,
    expires: int,
    sig: str,
) -> tuple[bytes, dict[str, str]]:
    state = request.app.state
    settings = state.settings
    canvas = "pdf"
    fig_asset = None
    expected = knowledge_page_signature(settings, document_id, rev, page, owner_id, run_id, expires)
    if (not hmac.compare_digest(expected, sig) and expires >= int(time.time())
            and settings.knowledge_governance_read_enabled and settings.knowledge_figures_enabled):
        fig_asset = await _resolve_minio_figure_page(state.session_factory, document_id, rev, page)
        if fig_asset is not None:
            canvas = f"figure:{fig_asset.id}:{fig_asset.sha256}"
    verify_knowledge_page_signature(settings, document_id, rev, page, owner_id, run_id, expires, sig, canvas)

    async def recheck():
        authorized, _ = await _is_authorized_for_preview(request, owner_id, document_id, rev, run_id or None)
        if not authorized:
            raise PlatformError("EVIDENCE_SIGNATURE_EXPIRED", "当前账号无权读取该原件页图。", 403)
    await recheck()
    if fig_asset is not None:
        from zhanggui.knowledge.figures import read_asset

        async with asyncio.timeout(15):
            async with state.original_gate:
                data = await blocking_io(read_asset, settings, fig_asset)
        await recheck()
        return data, {**ORIGINAL_HEADERS, "Content-Type": fig_asset.mime_type or "image/png"}
    pdf_path = await resolve_pdf_file(settings, state.session_factory, document_id)
    if pdf_path is None:
        raise PlatformError("ORIGINAL_UNAVAILABLE", "原件 PDF 当前不可用。", 404)
    async with asyncio.timeout(15):
        async with state.original_gate:
            data, _ = await blocking_io(render_pdf_page_webp, settings, pdf_path, document_id, rev, page)
    await recheck()
    return data, {**ORIGINAL_HEADERS, "Content-Type": "image/webp"}
