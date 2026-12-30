import hashlib
import re
from typing import Any

from zhanggui.knowledge.ingestion.errors import IngestionError


_HEADING = re.compile(r"^(?:#{1,6}\s+|第[一二三四五六七八九十百千万\d]+[篇部章节条]\s*|[一二三四五六七八九十]+[、．.]|\d+(?:\.\d+)*[、.．)）\s]|[（(][一二三四五六七八九十\d]+[）)])")
_COVER_SPEC_RE = re.compile(r"\d+\s*(?:Mbps|Gbps|GHz|MHz|dBi|mm|cm|Wh|mAh|V|A|W|Hz|端口|网口|WAN|LAN)\b", re.IGNORECASE)
_COVER_KV_RE = re.compile(r"[:：]\s*\S")


def _is_cover_promo_page(text: str, page_number: int, total_pages: int) -> bool:
    if total_pages <= 1 or page_number != 1:
        return False
    compact = re.sub(r"\s+", "", text or "")
    if len(compact) >= 160:
        return False
    if _COVER_SPEC_RE.search(text or "") or _COVER_KV_RE.search(text or ""):
        return False
    sentence_ends = len(re.findall(r"[。！？!?]|\.(?:\s|$)", text or ""))
    return sentence_ends < 2


def _normalize_margin_line(line: str) -> str:
    cleaned = re.sub(r"\b\d{1,4}\b", "", line or "")
    cleaned = re.sub(r"\s+", " ", cleaned).strip().casefold()
    return cleaned


def _strip_repeated_headers_footers(pages: list[dict[str, Any]]) -> list[dict[str, Any]]:
    if len(pages) < 3:
        return pages
    from collections import Counter

    counts: Counter[str] = Counter()
    for page in pages:
        non_empty = [ln.strip() for ln in str(page.get("text") or "").splitlines() if ln.strip()]
        candidates = set()
        for ln in non_empty[:2] + non_empty[-2:]:
            if len(ln) <= 120:
                norm = _normalize_margin_line(ln)
                if len(norm) >= 4:
                    candidates.add(norm)
        for norm in candidates:
            counts[norm] += 1

    threshold = max(3, int(len(pages) * 0.4))
    boilerplate = {norm for norm, c in counts.items() if c >= threshold}
    if not boilerplate:
        return pages

    cleaned_pages: list[dict[str, Any]] = []
    for page in pages:
        lines = str(page.get("text") or "").splitlines()
        non_empty_idx = [idx for idx, ln in enumerate(lines) if ln.strip()]
        edge_idx = set(non_empty_idx[:2] + non_empty_idx[-2:])
        kept = []
        for idx, ln in enumerate(lines):
            if idx in edge_idx and len(ln.strip()) <= 120 and _normalize_margin_line(ln) in boilerplate:
                continue
            kept.append(ln)
        cleaned_pages.append({**page, "text": "\n".join(kept)})
    return cleaned_pages


def _heading_level(text: str) -> int:
    if text.startswith("#"):
        return len(text) - len(text.lstrip("#"))
    if re.match(r"^第.+[篇部章]", text) or re.match(r"^[一二三四五六七八九十]+[、．.]", text):
        return 1
    if re.match(r"^[（(]", text):
        return 3
    numbered = re.match(r"^(\d+(?:\.\d+)*)", text)
    return numbered.group(1).count(".") + 2 if numbered else 2


def chunk_pages(parsed: dict[str, Any], revision_id: str, document_id: str, name: str, *, chars: int, overlap: int) -> list[dict[str, Any]]:
    if not 64 <= chars <= 1400 or not 0 <= overlap < chars:
        raise IngestionError("CACHE_INVALID")
    sections: list[dict[str, Any]] = []
    hierarchy: list[tuple[int, str]] = []
    current: dict[str, Any] = {"title": name, "parent_title": "", "parts": []}
    raw_pages = parsed["pages"]
    total_pages = len(raw_pages)
    filtered_pages = [
        p for p in raw_pages
        if not _is_cover_promo_page(str(p.get("text") or ""), int(p.get("page_number") or 0), total_pages)
    ]
    pages = filtered_pages if any(str(p.get("text") or "").strip() for p in filtered_pages) else raw_pages
    pages = _strip_repeated_headers_footers(pages)
    for page in pages:
        paragraph: list[str] = []

        def flush_paragraph() -> None:
            if paragraph:
                current["parts"].append(("\n".join(paragraph), page["page_number"]))
                paragraph.clear()

        for line in page["text"].splitlines():
            text = line.strip()
            if not text:
                flush_paragraph()
            elif len(text) <= 120 and _HEADING.match(text):
                flush_paragraph()
                if current["parts"]:
                    sections.append(current)
                level = _heading_level(text)
                while hierarchy and hierarchy[-1][0] >= level:
                    hierarchy.pop()
                parent = hierarchy[-1][1] if hierarchy else name
                hierarchy.append((level, text))
                current = {"title": text, "parent_title": parent, "parts": [(text, page["page_number"])]}
            else:
                paragraph.append(text)
        flush_paragraph()
    if current["parts"]:
        sections.append(current)
    chunks = []
    for section in sections:
        spans = []
        pieces = []
        length = 0
        for text, page_number in section["parts"]:
            spans.append((length, length + len(text), page_number))
            pieces.append(text)
            length += len(text) + 2
        content = "\n\n".join(pieces)
        start = 0
        while start < len(content):
            end = min(start + chars, len(content))
            if end < len(content):
                boundary = max(content.rfind(delimiter, start + chars // 2, end) for delimiter in ("\n\n", "。", "；", ". ", "\n"))
                if boundary >= start + chars // 2:
                    end = boundary + 1
            text = content[start:end].strip()
            if text:
                pages = [page_number for lower, upper, page_number in spans if lower < end and upper > start]
                chunk_id = hashlib.sha256(f"{revision_id}:{len(chunks)}:{text}".encode("utf-8")).hexdigest()
                chunks.append({
                    "chunk_id": chunk_id, "revision_id": revision_id, "document_id": document_id,
                    "content": text, "title": section["title"][:512],
                    "parent_title": section["parent_title"][:512], "item_name": name[:512],
                    "page_start": min(pages), "page_end": max(pages),
                })
            if end == len(content):
                break
            start = max(start + 1, end - overlap)
    if not chunks:
        raise IngestionError("PDF_PARSE_FAILED")
    return chunks
