import argparse
import json
from pathlib import Path

from zhanggui.knowledge.ingestion.artifacts import read_source, source_path
from zhanggui.knowledge.ingestion.chunking import chunk_pages
from zhanggui.knowledge.ingestion.errors import IngestionError, NeedsOCR
from zhanggui.knowledge.ingestion.parser import parse_pdf
from zhanggui.knowledge.ingestion.repository import Source
from zhanggui.knowledge.ingestion.scanner import _pdf_paths


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--source", default="/source")
    parser.add_argument("--limit", type=int, default=0)
    parser.add_argument("--max-pdf-mb", type=int, default=200)
    parser.add_argument("--chunk-chars", type=int, default=1400)
    parser.add_argument("--chunk-overlap", type=int, default=120)
    parser.add_argument("--allow-ocr", action="store_true")
    arguments = parser.parse_args()
    root = Path(arguments.source)
    chars = min(arguments.chunk_chars, 1400)
    if (not root.is_dir() or arguments.limit < 0 or not 1 <= arguments.max_pdf_mb <= 1000
            or not 64 <= chars <= 1400 or not 0 <= arguments.chunk_overlap < chars):
        raise SystemExit("Invalid source, limit or chunk configuration")
    paths, complete = _pdf_paths(root)
    if not complete:
        raise SystemExit("Source scan incomplete; no manifest generated")
    entries = []
    seen = {}
    for relative_path in sorted(paths):
        entry = {"path": relative_path}
        try:
            path = source_path(root, relative_path)
            stat = path.stat()
            entry["bytes"] = stat.st_size
            source = Source("", relative_path, stat.st_size, stat.st_mtime_ns, True)
            digest = read_source(root, source, arguments.max_pdf_mb * 1024 * 1024)
            entry["sha256"] = digest
            if digest in seen:
                entry.update(status="duplicate", duplicate_of=seen[digest])
            else:
                seen[digest] = entry["path"]
                try:
                    parsed = parse_pdf(path)
                except NeedsOCR:
                    if not arguments.allow_ocr:
                        raise
                    from pypdf import PdfReader

                    entry.update(status="ready", requires_ocr=True, pages=len(PdfReader(path).pages),
                                 chunks=None, characters=None)
                else:
                    chunks = chunk_pages(parsed, "0" * 64, digest, path.stem,
                                         chars=chars, overlap=arguments.chunk_overlap)
                    optional_ocr = arguments.allow_ocr and any(
                        page.get("ocr_status") == "not_requested" for page in parsed["pages"]
                    )
                    entry.update(status="ready", requires_ocr=False, pages=parsed["page_count"], chunks=len(chunks),
                                 characters=sum(len(chunk["content"]) for chunk in chunks))
                    if optional_ocr:
                        entry.update(optional_ocr=True, chunks=None, characters=None)
                if read_source(root, source, arguments.max_pdf_mb * 1024 * 1024) != digest:
                    raise IngestionError("SOURCE_CHANGED")
        except Exception as exc:
            entry.update(status="blocked", code=getattr(exc, "code", "PREFLIGHT_FAILED"))
        entries.append(entry)
    ready = sorted((entry for entry in entries if entry["status"] == "ready"),
                   key=lambda entry: (entry["pages"], entry["chunks"] if entry["chunks"] is not None else float("inf"), entry["path"])
                   if arguments.allow_ocr else (entry["chunks"], entry["path"]))
    if arguments.limit:
        approved = {entry["sha256"] for entry in ready[:arguments.limit]}
        for entry in ready:
            if entry["sha256"] not in approved:
                entry["status"] = "deferred"
    print(json.dumps({"version": 1, "preflight": {
        "max_pdf_bytes": arguments.max_pdf_mb * 1024 * 1024,
        "chunk_chars": chars, "chunk_overlap": arguments.chunk_overlap,
        "ocr_enabled": arguments.allow_ocr,
    }, "files": entries}, ensure_ascii=False))


if __name__ == "__main__":
    main()
