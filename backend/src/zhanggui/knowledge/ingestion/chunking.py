import hashlib
import re
from typing import Any

from zhanggui.knowledge.ingestion.errors import IngestionError


_HEADING = re.compile(r"^(?:#{1,6}\s+|第[一二三四五六七八九十百千万\d]+[篇部章节条]\s*|[一二三四五六七八九十]+[、．.]|\d+(?:\.\d+)*[、.．)）\s]|[（(][一二三四五六七八九十\d]+[）)])")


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
    for page in parsed["pages"]:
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
