import asyncio
import hashlib
import json
import re
from collections.abc import Awaitable, Callable
from importlib.metadata import PackageNotFoundError, version
from pathlib import Path
from typing import Any

from zhanggui.analytics.providers import SiliconFlowEmbeddings
from zhanggui.core.config import Settings, load_settings
from zhanggui.knowledge.ingestion.artifacts import Artifacts, file_hash, read_source
from zhanggui.knowledge.ingestion.chunking import chunk_pages
from zhanggui.knowledge.ingestion.embedding_reuse import PreviousEmbeddings
from zhanggui.knowledge.ingestion.errors import IngestionError
from zhanggui.knowledge.ingestion.ocr import LocalOcrParser
from zhanggui.knowledge.ingestion.parser import PARSER_VERSION, parse_pdf
from zhanggui.knowledge.ingestion.repository import Lease, Repository, Source
from zhanggui.knowledge.ingestion.vector_writer import VectorWriter, valid_vectors


ENGINE_VERSION = "knowledge-pdf-v3"
MARKDOWN_VERSION = "markdown-utf8-v1"


def pipeline_version(settings: Settings, parser_version: str) -> str:
    packages = {}
    for package in ("pypdf", "fonttools"):
        try:
            packages[package] = version(package)
        except PackageNotFoundError:
            packages[package] = "unavailable"
    contract = {
        "engine": ENGINE_VERSION, "parser": parser_version, **packages,
        "chunker": "hierarchical-paragraph-v1", "chars": min(settings.knowledge_chunk_chars, 1400),
        "overlap": settings.knowledge_chunk_overlap, "model": settings.knowledge_embedding_model,
        "dimensions": 1024, "vector_mode": "dense-only", "collection": settings.knowledge_ingest_collection,
        "batch_size": settings.embedding_batch_size,
    }
    return ENGINE_VERSION + ":" + hashlib.sha256(json.dumps(contract, sort_keys=True).encode("utf-8")).hexdigest()


class Pipeline:
    def __init__(
        self, repository: Repository, settings: Settings | None = None, *,
        parser: Callable[[Path], dict[str, Any]] | None = None, parser_version: str = PARSER_VERSION,
    ) -> None:
        self.settings = settings if settings is not None else load_settings()
        self.repository = repository
        if parser is None and self.settings.knowledge_ocr_enabled:
            parser = LocalOcrParser(self.settings)
            parser_version = parser.version
        self.parser = parser if parser is not None else parse_pdf
        self.parser_version = parser_version
        self.chars = min(self.settings.knowledge_chunk_chars, 1400)
        self.overlap = self.settings.knowledge_chunk_overlap
        self.batch_size = self.settings.embedding_batch_size
        self.max_pdf_bytes = int(self.settings.knowledge_max_pdf_mb * 1024 * 1024)
        if (not 64 <= self.chars <= 1400 or not 0 <= self.overlap < self.chars
                or self.settings.embedding_dimensions != 1024 or self.max_pdf_bytes <= 0
                or self.settings.knowledge_ingest_lease_seconds <= 0
                or self.settings.knowledge_scan_interval_seconds <= 0
                or self.settings.knowledge_file_stable_seconds < 0
                or self.settings.knowledge_ingest_max_attempts < 1
                or self.settings.knowledge_ingest_retry_seconds <= 0
                or not 1 <= self.batch_size <= 64):
            raise ValueError("知识入库参数不符合长度、维度、重试或租约约束")
        collection = self.settings.knowledge_ingest_collection
        if not re.fullmatch(r"[A-Za-z_][A-Za-z_0-9]{0,254}", collection) or collection in {
            self.settings.knowledge_chunks_collection, self.settings.knowledge_item_collection,
            self.settings.milvus_column_collection, self.settings.milvus_metric_collection,
        }:
            raise ValueError("知识入库必须使用独立的合法集合名称")
        source_root = Path(self.settings.knowledge_source_dir).resolve()
        artifact_root = Path(self.settings.knowledge_artifacts_dir).resolve()
        if artifact_root.is_relative_to(source_root) or source_root.is_relative_to(artifact_root):
            raise ValueError("来源目录与产物目录不能相互包含")
        self.version = pipeline_version(self.settings, self.parser_version)
        self.artifacts = Artifacts(artifact_root)
        self.embeddings = SiliconFlowEmbeddings(self.settings.model_copy(
            update={"embedding_model": self.settings.knowledge_embedding_model},
        ))
        self.writer = VectorWriter(self.settings)

    def revision_id(self, content_hash: str) -> str:
        return hashlib.sha256(f"{content_hash}:{self.version}".encode("utf-8")).hexdigest()

    async def _write(self, lease: Lease, name: str, data: Any) -> None:
        await self.repository.renew(lease, self.settings.knowledge_ingest_lease_seconds)
        await asyncio.to_thread(self.artifacts.write, lease.document_id, lease.revision_id, name, data)

    async def _read(self, lease: Lease, name: str) -> Any:
        return await asyncio.to_thread(self.artifacts.read, lease.document_id, lease.revision_id, name)

    async def _snapshot(self, lease: Lease) -> Source:
        sources = await self.repository.sources(lease.document_id)
        error = "SOURCE_UNAVAILABLE"
        for source in sources:
            try:
                original = self.artifacts.original(lease.document_id)
                cached_original = original.is_file() and await asyncio.to_thread(file_hash, original) == lease.document_id
                content_hash = await asyncio.to_thread(
                    read_source, Path(self.settings.knowledge_source_dir), source, self.max_pdf_bytes,
                    None if cached_original else original,
                )
                if content_hash != lease.document_id:
                    raise IngestionError("SOURCE_CHANGED")
                return source
            except IngestionError as exc:
                error = exc.code
        raise IngestionError(error)

    async def process(self, lease: Lease, *, source: Source | None = None, original: Path | None = None,
                      previous_document: str | None = None,
                      publish: Callable[[Lease, Source, int, Callable[[], Awaitable[str]]], Awaitable[None]] | None = None) -> None:
        document = await self.repository.get_document(lease.document_id)
        if document["revision_id"] != lease.revision_id:
            raise IngestionError("REVISION_SUPERSEDED")
        await self.repository.advance(lease, "parsing", page_count=0, chunk_count=0, embedded_chunks=0, indexed_chunks=0)
        if source is None:
            source = await self._snapshot(lease)
            previous_document = next((item.get("published_sha256") for item in document.get("sources", [])
                                      if item["relative_path"] == source.relative_path), None)
        if original is None:
            original = self.artifacts.original(lease.document_id)
        parsed = await self._read(lease, "parsed.json")
        if not self._valid_parsed(parsed, lease):
            parsed = (await self.parser.parse_async(original) if isinstance(self.parser, LocalOcrParser)
                      else await asyncio.to_thread(self.parser, original))
            parsed.update(document_id=lease.document_id, revision_id=lease.revision_id)
            if await asyncio.to_thread(file_hash, original) != lease.document_id:
                raise IngestionError("CACHE_INVALID")
            await self._write(lease, "parsed.json", parsed)
        await self.repository.advance(lease, "chunking", page_count=parsed["page_count"])
        chunks = await self._read(lease, "chunks.json")
        if not self._valid_chunks(chunks, lease, parsed["page_count"]):
            chunks = await asyncio.to_thread(
                chunk_pages, parsed, lease.revision_id, lease.document_id, document["name"],
                chars=self.chars, overlap=self.overlap,
            )
            if original is not None and original.is_file() and original.suffix.lower() == ".pdf":
                try:
                    from zhanggui.knowledge.visual_evidence import enrich_chunks_with_bboxes
                    chunks, _ = await asyncio.to_thread(enrich_chunks_with_bboxes, original, chunks)
                except Exception:
                    pass
            await self._write(lease, "chunks.json", chunks)
        await self.repository.advance(lease, "embedding", chunk_count=len(chunks))
        await asyncio.to_thread(self.writer.ensure_collection)
        previous = None
        reused = embedded = 0
        for start in range(0, len(chunks), self.batch_size):
            batch = chunks[start:start + self.batch_size]
            chunk_ids = [chunk["chunk_id"] for chunk in batch]
            name = f"vectors/{start // self.batch_size:08d}.json"
            cached = await self._read(lease, name)
            if (not isinstance(cached, dict) or cached.get("vector_mode") != "dense-only"
                    or cached.get("chunk_ids") != chunk_ids
                    or not valid_vectors(cached.get("dense_vectors"), len(batch))):
                await self.repository.advance(lease, "embedding")
                if (previous is None and previous_document and previous_document != lease.document_id
                        and re.fullmatch(r"[0-9a-f]{64}", previous_document)):
                    previous = await asyncio.to_thread(
                        PreviousEmbeddings, self.artifacts, previous_document, self.revision_id(previous_document),
                        version=self.version, batch_size=self.batch_size,
                    )
                texts = list(dict.fromkeys(chunk["content"] for chunk in batch))
                available = await asyncio.to_thread(previous.lookup, texts) if previous else {}
                missing = [text for text in texts if text not in available]
                reused += len(available)
                if missing:
                    try:
                        fresh = await self.embeddings.embed(missing)
                    except Exception:
                        raise IngestionError("EMBEDDING_FAILED") from None
                    if not valid_vectors(fresh, len(missing)):
                        raise IngestionError("EMBEDDING_FAILED")
                    embedded += len(missing)
                    available.update(zip(missing, fresh, strict=True))
                vectors = [available[chunk["content"]] for chunk in batch]
                cached = {"chunk_ids": chunk_ids, "dense_vectors": vectors, "vector_mode": "dense-only"}
                await self._write(lease, name, cached)
            completed = start + len(batch)
            await self.repository.advance(lease, "indexing", embedded_chunks=completed)
            await asyncio.to_thread(self.writer.upsert, batch, cached["dense_vectors"])
            await self.repository.advance(lease, "indexing", indexed_chunks=completed)
        await asyncio.to_thread(
            self.writer.finish, lease.revision_id, [chunk["chunk_id"] for chunk in chunks],
            expected_chunks={chunk["chunk_id"]: chunk for chunk in chunks},
        )
        if await asyncio.to_thread(file_hash, original) != lease.document_id:
            raise IngestionError("CACHE_INVALID")
        manifest = {
            "document_id": lease.document_id, "revision_id": lease.revision_id, "sha256": lease.document_id,
            "pipeline_version": self.version, "collection_name": self.writer.collection,
            "embedding_model": self.settings.knowledge_embedding_model, "vector_mode": "dense-only",
            "page_count": parsed["page_count"], "chunk_count": len(chunks),
            "chunk_ids": [chunk["chunk_id"] for chunk in chunks],
            "embedding_work": {"reused_texts": reused, "embedded_texts": embedded},
            "ocr_summary": {
                "accepted_pages": sum(page.get("ocr_status") == "accepted" for page in parsed["pages"]),
                "skipped_pages": [page["page_number"] for page in parsed["pages"]
                                  if page.get("ocr_status") in {"skipped", "no_usable_text", "not_requested"}],
                "discarded_lines": sum(page.get("ocr_quality", {}).get("discarded_lines", 0)
                                       for page in parsed["pages"]),
            },
        }
        await self._write(lease, "manifest.json", manifest)

        async def confirm_content() -> str:
            return await asyncio.to_thread(
                read_source, Path(self.settings.knowledge_source_dir), source, self.max_pdf_bytes,
            )

        await (publish or self.repository.publish)(lease, source, len(chunks), confirm_content)

    def _valid_parsed(self, value: Any, lease: Lease) -> bool:
        if (not isinstance(value, dict) or value.get("document_id") != lease.document_id
                or value.get("revision_id") != lease.revision_id or value.get("parser") != self.parser_version
                or not isinstance(value.get("pages"), list) or not value["pages"]
                or value.get("page_count") != len(value["pages"])):
            return False
        return all(
            isinstance(page, dict) and page.get("page_number") == number
            and isinstance(page.get("text"), str)
            for number, page in enumerate(value["pages"], start=1)
        ) and any(page["text"].strip() for page in value["pages"])

    def _valid_chunks(self, value: Any, lease: Lease, page_count: int) -> bool:
        if not isinstance(value, list) or not value:
            return False
        ids = set()
        for chunk in value:
            if (not isinstance(chunk, dict) or chunk.get("document_id") != lease.document_id
                    or chunk.get("revision_id") != lease.revision_id
                    or not isinstance(chunk.get("content"), str) or not 0 < len(chunk["content"]) <= self.chars
                    or not isinstance(chunk.get("page_start"), int) or not isinstance(chunk.get("page_end"), int)
                    or not 1 <= chunk["page_start"] <= chunk["page_end"] <= page_count
                    or not all(isinstance(chunk.get(field), str) and len(chunk[field]) <= 512 for field in ("title", "parent_title", "item_name"))):
                return False
            expected_id = hashlib.sha256(f"{lease.revision_id}:{len(ids)}:{chunk['content']}".encode("utf-8")).hexdigest()
            if chunk.get("chunk_id") != expected_id or expected_id in ids:
                return False
            ids.add(expected_id)
        return True
