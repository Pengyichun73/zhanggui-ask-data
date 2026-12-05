from collections.abc import Callable
from pathlib import Path
from typing import Any

from zhanggui.knowledge.ingestion.errors import IngestionError, NeedsOCR


PARSER_VERSION = "pypdf-text-v3"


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
            except Exception:
                if ocr_page is None:
                    raise
                extraction_failed = True
                text = ""
            meaningful = sum(character.isalnum() for character in text)
            requires_ocr = extraction_failed
            if meaningful < 30:
                has_images = _has_images(page.get("/Resources"), reader)
                if not has_images:
                    contents = page.get_contents()
                    has_images = contents is not None and any(
                        operator == b"INLINE IMAGE" for _, operator in contents.operations
                    )
                if has_images:
                    requires_ocr = True
            if requires_ocr:
                if ocr_page is None:
                    raise NeedsOCR()
                text = ocr_page(page, page_number).replace("\x00", "").strip()
                meaningful = sum(character.isalnum() for character in text)
                if not meaningful:
                    raise IngestionError("OCR_TEXT_UNRELIABLE")
            body_characters += meaningful
            pages.append({"page_number": page_number, "text": text})
        if not pages:
            raise IngestionError("PDF_PARSE_FAILED")
        if not body_characters:
            raise NeedsOCR()
        return {"parser": parser_version, "page_count": len(pages), "pages": pages}
    except IngestionError:
        raise
    except Exception:
        raise IngestionError("PDF_PARSE_FAILED") from None
