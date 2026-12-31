import unicodedata
from collections.abc import Callable
from pathlib import Path
from typing import Any

from zhanggui.knowledge.ingestion.errors import IngestionError, NeedsOCR


PARSER_VERSION = "pypdf-text-v4-auxiliary-ocr"


def _merge_text(primary: str, auxiliary: str) -> tuple[str, list[str]]:
    def normalize(value: str) -> str:
        return "".join(unicodedata.normalize("NFKC", value).casefold().split())

    known = normalize(primary)
    seen = set()
    additions = []
    for line in auxiliary.splitlines():
        line = line.strip()
        normalized = normalize(line)
        if normalized and normalized not in known and normalized not in seen:
            additions.append(line)
            seen.add(normalized)
    sources = ["pdf_text"] if primary else []
    if not additions:
        return primary, sources
    sources.append("ocr")
    supplement = "【OCR 辅助文字】\n" + "\n".join(additions)
    return (primary + "\n\n" + supplement if primary else supplement), sources


def _has_images(resources: Any, pdf: Any, visited: set[int] | None = None) -> bool:
    if not resources:
        return False
    from pypdf.generic import ContentStream

    visited = visited if visited is not None else set()
    resources = resources.get_object()
    objects = resources.get("/XObject", {})
    objects = objects.get_object() if hasattr(objects, "get_object") else objects
    for reference in objects.values():
        value = reference.get_object()
        if value is None:
            continue
        identity = id(value)
        if identity in visited:
            continue
        visited.add(identity)
        if value.get("/Subtype") == "/Image":
            return True
        if value.get("/Subtype") == "/Form":
            if any(operator == b"INLINE IMAGE" for _, operator in ContentStream(value, pdf).operations):
                return True
            if _has_images(value.get("/Resources"), pdf, visited):
                return True
    return False


def parse_pdf(
    path: Path, *, ocr_page: Callable[[Any, int], str] | None = None, parser_version: str = PARSER_VERSION,
) -> dict[str, Any]:
    try:
        from pypdf import PdfReader
    except ImportError:
        raise IngestionError("DEPENDENCY_UNAVAILABLE") from None
    try:
        reader = PdfReader(path, strict=False)
        if reader.is_encrypted and not reader.decrypt(""):
            raise IngestionError("PDF_PARSE_FAILED")
        pages = []
        body_characters = 0
        for page_number, page in enumerate(reader.pages, start=1):
            extraction_failed = False
            try:
                text = (page.extract_text() or "").replace("\x00", "").strip()
                # 部分 PDF 字体映射会返回孤立代理码，保留可读文本并请求本页 OCR。
                try:
                    text.encode("utf-8")
                except UnicodeEncodeError:
                    text = text.encode("utf-16-le", "surrogatepass").decode("utf-16-le", "replace")
                    extraction_failed = True
            except Exception:
                extraction_failed = True
                text = ""
            meaningful = sum(character.isalnum() for character in text)
            ocr_candidate = extraction_failed
            if meaningful < 30:
                has_images = _has_images(page.get("/Resources"), reader)
                if not has_images:
                    contents = page.get_contents()
                    if contents is not None:
                        # 转曲文字仅含绘图指令，空白页无需送入 OCR。
                        for _, operator in contents.operations:
                            if operator == b"INLINE IMAGE" or (
                                ocr_page is not None and not meaningful
                                and operator in {b"f", b"F", b"f*", b"B", b"B*", b"b", b"b*"}
                            ):
                                ocr_candidate = True
                                break
                if has_images:
                    ocr_candidate = True
            record = {"page_number": page_number, "text": text,
                      "text_sources": ["pdf_text"] if text else [], "ocr_status": "not_needed"}
            if extraction_failed:
                record["text_layer_error"] = "TEXT_EXTRACTION_FAILED"
            if ocr_candidate:
                record["ocr_status"] = "not_requested"
                if ocr_page is not None:
                    try:
                        auxiliary = ocr_page(page, page_number).replace("\x00", "").strip()
                    except IngestionError as exc:
                        if not exc.code.startswith("OCR_"):
                            raise
                        record.update(ocr_status="skipped", ocr_error_code=exc.code)
                    else:
                        record["text"], record["text_sources"] = _merge_text(text, auxiliary)
                        record["ocr_status"] = "accepted" if auxiliary else "no_usable_text"
                        meaningful += sum(character.isalnum() for character in auxiliary)
            body_characters += meaningful
            pages.append(record)
        if not pages:
            raise IngestionError("PDF_PARSE_FAILED")
        if not body_characters:
            raise NeedsOCR()
        return {"parser": parser_version, "page_count": len(pages), "pages": pages}
    except IngestionError:
        raise
    except Exception:
        raise IngestionError("PDF_PARSE_FAILED") from None
