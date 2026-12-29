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

from zhanggui.api.routes.knowledge_uploads import can_manage_knowledge
from zhanggui.catalog.evidence import _signing_secret
from zhanggui.catalog.models import DocumentLink, SpecEvidenceAnchor
from zhanggui.core.async_io import blocking_io
from zhanggui.core.errors import PlatformError
from zhanggui.knowledge.ingestion.artifacts import Artifacts, source_path
from zhanggui.knowledge.ingestion.models import KnowledgeDocument, KnowledgeSource
from zhanggui.knowledge.originals import ORIGINAL_HEADERS, authorize_evidence

logger = logging.getLogger(__name__)

_TICKET_TTL_SECONDS = 300
_HEX64 = re.compile(r"^[0-9a-f]{64}$")
_SPLIT_RE = re.compile(r"[\r\n。；！？；;!?]+")


class CitationPreviewRequest(BaseModel):
    revision_id: str | None = Field(default=None, max_length=64)
    run_id: str | None = Field(default=None, max_length=128)
    page: int = Field(default=1, ge=1)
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
) -> str:
    msg = f"kb-evidence-page-v1\n{document_id}\n{revision_id}\n{page}\n{owner_id}\n{run_id}\n{expires}".encode("utf-8")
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
) -> None:
    if expires < int(time.time()):
        raise PlatformError("EVIDENCE_SIGNATURE_EXPIRED", "预览链接已过期，请刷新重试。", 403)
    expected = knowledge_page_signature(settings, document_id, revision_id, page, owner_id, run_id, expires)
    if not hmac.compare_digest(expected, (sig or "").lower()):
        raise PlatformError("EVIDENCE_SIGNATURE_EXPIRED", "预览签名校验失败。", 403)


def _candidate_needles(excerpt: str, max_needles: int = 8) -> list[str]:
    if not excerpt:
        return []
    raw_parts = _SPLIT_RE.split(excerpt)
    needles: list[str] = []
    seen: set[str] = set()
    for part in raw_parts:
        clean = " ".join(part.strip().split())
        if len(clean) < 6:
            continue
        candidates = [clean[:36], clean[:20], clean[:12]] if len(clean) > 36 else [clean]
        for item in candidates:
            item = item.strip()
            if len(item) >= 6 and item not in seen:
                seen.add(item)
                needles.append(item)
                if len(needles) >= max_needles:
                    return needles
    return needles


def _merge_nearby_boxes(boxes: list[list[float]], y_gap: float = 0.022) -> list[list[float]]:
    if not boxes:
        return []
    ordered = sorted(boxes, key=lambda b: (b[1], b[0]))
    merged: list[list[float]] = [list(ordered[0])]
    for cur in ordered[1:]:
        prev = merged[-1]
        vertical_close = cur[1] - prev[3] <= y_gap
        horizontal_close = not (cur[0] > prev[2] + 0.08 or cur[2] < prev[0] - 0.08)
        if vertical_close and horizontal_close:
            prev[0] = min(prev[0], cur[0])
            prev[1] = min(prev[1], cur[1])
            prev[2] = max(prev[2], cur[2])
            prev[3] = max(prev[3], cur[3])
        else:
            merged.append(list(cur))
    return [[round(max(0.0, min(1.0, v)), 4) for v in b] for b in merged]


def _clamp_box(x1: float, y1: float, x2: float, y2: float, pad: float = 0.004) -> list[float]:
    return [
        round(max(0.0, min(1.0, x1 - pad)), 4),
        round(max(0.0, min(1.0, y1 - pad)), 4),
        round(max(0.0, min(1.0, x2 + pad)), 4),
        round(max(0.0, min(1.0, y2 + pad)), 4),
    ]


def _search_page_bboxes(page: Any, page_number: int, excerpt: str, max_boxes: int = 4) -> list[dict[str, Any]]:
    needles = _candidate_needles(excerpt)
    if not needles:
        return []
    page_w, page_h = page.get_size()
    if page_w <= 0 or page_h <= 0:
        return []
    textpage = page.get_textpage()
    raw_boxes: list[list[float]] = []
    matched_text = ""
    try:
        for needle in needles:
            searcher = textpage.search(needle, match_case=False)
            hit = searcher.get_next()
            if hit is None:
                continue
            char_idx, char_count = hit
            rect_count = textpage.count_rects(char_idx, char_count)
            for i in range(min(rect_count, 8)):
                left, bottom, right, top = textpage.get_rect(i)
                x1 = left / page_w
                y1 = (page_h - top) / page_h
                x2 = right / page_w
                y2 = (page_h - bottom) / page_h
                if x2 > x1 and y2 > y1:
                    raw_boxes.append(_clamp_box(x1, y1, x2, y2))
            if raw_boxes:
                matched_text = needle
                break
    finally:
        textpage.close()
    merged = _merge_nearby_boxes(raw_boxes)[:max_boxes]
    return [
        {"page": page_number, "bbox": box, "text": matched_text, "kind": "text_block", "confidence": 0.9}
        for box in merged
    ]


def extract_page_text_bboxes(
    pdf_path: Path,
    page_number: int,
    excerpt: str,
    max_boxes: int = 4,
) -> tuple[dict[str, int] | None, list[dict[str, Any]], int]:
    import pypdfium2 as pdfium

    pdf = pdfium.PdfDocument(str(pdf_path))
    try:
        total_pages = len(pdf)
        if not 1 <= page_number <= total_pages:
            return None, [], total_pages
        page = pdf[page_number - 1]
        pw, ph = page.get_size()
        dims = {"width": int(round(pw)), "height": int(round(ph))}
        highlights = _search_page_bboxes(page, page_number, excerpt, max_boxes=max_boxes)
        return dims, highlights, total_pages
    finally:
        pdf.close()


def enrich_chunks_with_bboxes(pdf_path: Path, chunks: list[dict[str, Any]]) -> tuple[list[dict[str, Any]], int]:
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
                    found = _search_page_bboxes(page, p, str(chunk.get("content") or ""), max_boxes=2)
                    if found:
                        chunk["bboxes"] = [
                            {"page": item["page"], "bbox": item["bbox"], "kind": item["kind"]}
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
    if candidate.is_file():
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
            if resolved.suffix.lower() == ".pdf" and resolved.is_file():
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
    if await can_manage_knowledge(request, owner_id):
        effective_rev = revision_id
        if not effective_rev and state.session_factory is not None:
            async with state.session_factory() as session:
                doc = await session.get(KnowledgeDocument, document_id)
                if doc is not None:
                    effective_rev = doc.published_revision_id
        return True, effective_rev

    if run_id and revision_id and _HEX64.match(revision_id):
        try:
            await authorize_evidence(
                settings, state.session_factory, state.customer_session_factory, owner_id, document_id, revision_id, run_id
            )
            return True, revision_id
        except PlatformError:
            pass

    if state.session_factory is not None:
        async with state.session_factory() as session:
            doc = await session.get(KnowledgeDocument, document_id)
            if doc is not None and doc.published_revision_id:
                pub_link = await session.scalar(
                    select(DocumentLink.id).where(
                        DocumentLink.document_id == document_id,
                        DocumentLink.confirmed.is_(True),
                        DocumentLink.access_scope == "public_catalog",
                    ).limit(1)
                )
                if pub_link is not None:
                    return True, doc.published_revision_id
    return False, None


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
            "fallback_reason": "ORIGINAL_NOT_ACCESSIBLE",
        }

    pdf_path = await resolve_pdf_file(settings, state.session_factory, document_id)
    if pdf_path is None:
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
        }

    highlights: list[dict[str, Any]] = []
    dims: dict[str, int] | None = None
    total_pages: int | None = None

    # 1. Check precomputed bboxes in chunks.json
    if _HEX64.match(effective_rev) and payload.citation_id:
        artifacts = Artifacts(Path(settings.knowledge_artifacts_dir))
        chunks = await blocking_io(artifacts.read, document_id, effective_rev, "chunks.json")
        if isinstance(chunks, list):
            for ch in chunks:
                if isinstance(ch, dict) and ch.get("chunk_id") == payload.citation_id and isinstance(ch.get("bboxes"), list):
                    page_boxes = [b for b in ch["bboxes"] if isinstance(b, dict) and int(b.get("page") or 0) == payload.page]
                    if page_boxes:
                        highlights = page_boxes[:4]
                        break

    # 2. Check existing SpecEvidenceAnchor records
    if not highlights and state.session_factory is not None:
        async with state.session_factory() as session:
            anchors = list(
                await session.scalars(
                    select(SpecEvidenceAnchor).where(
                        SpecEvidenceAnchor.document_sha256 == document_id,
                        SpecEvidenceAnchor.page_number == payload.page,
                        SpecEvidenceAnchor.anchor_mode == "bbox",
                    ).limit(20)
                )
            )
        excerpt_norm = (payload.excerpt or "").replace(" ", "")
        for a in anchors:
            if a.bbox_x1 is None or a.bbox_y1 is None or a.bbox_x2 is None or a.bbox_y2 is None:
                continue
            mt = (a.matched_text or "").replace(" ", "")
            if not excerpt_norm or (mt and (mt[:10] in excerpt_norm or excerpt_norm[:10] in mt)):
                highlights.append({
                    "page": a.page_number,
                    "bbox": [float(a.bbox_x1), float(a.bbox_y1), float(a.bbox_x2), float(a.bbox_y2)],
                    "text": a.matched_text or "",
                    "kind": "anchor",
                    "confidence": float(a.confidence) if a.confidence is not None else 0.9,
                })
                if len(highlights) >= 4:
                    break

    # 3. Dynamic PyPDFium2 text search fallback (cached in app.state.cache)
    excerpt_text = (payload.excerpt or "").strip()
    cache = getattr(state, "cache", None)
    excerpt_sig = hashlib.sha1(excerpt_text.encode("utf-8")).hexdigest()[:12] if excerpt_text else "none"

    async def _compute_page_locate():
        return await blocking_io(extract_page_text_bboxes, pdf_path, payload.page, excerpt_text, 4)

    if not highlights or total_pages is None:
        if cache is not None:
            located = await cache.get_or_set(f"kb:bbox:{document_id}:{effective_rev}:{payload.page}:{excerpt_sig}", 600, _compute_page_locate)
        else:
            located = await _compute_page_locate()
        dims, dynamic_boxes, total_pages = located
        if not highlights and dynamic_boxes:
            highlights = dynamic_boxes

    safe_page = min(payload.page, max(1, total_pages or payload.page))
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
    verify_knowledge_page_signature(settings, document_id, rev, page, owner_id, run_id, expires, sig)
    authorized, _ = await _is_authorized_for_preview(request, owner_id, document_id, rev, run_id or None)
    if not authorized:
        raise PlatformError("EVIDENCE_SIGNATURE_EXPIRED", "当前账号无权读取该原件页图。", 403)
    pdf_path = await resolve_pdf_file(settings, state.session_factory, document_id)
    if pdf_path is None:
        raise PlatformError("ORIGINAL_UNAVAILABLE", "原件 PDF 当前不可用。", 404)
    async with asyncio.timeout(15):
        async with state.original_gate:
            data, _ = await blocking_io(render_pdf_page_webp, settings, pdf_path, document_id, rev, page)
    return data, {**ORIGINAL_HEADERS, "Content-Type": "image/webp"}
