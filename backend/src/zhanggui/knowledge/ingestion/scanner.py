import asyncio
import os
from pathlib import Path
from typing import Any

from zhanggui.knowledge.ingestion.artifacts import read_source, source_path
from zhanggui.knowledge.ingestion.errors import IngestionError, LeaseLost
from zhanggui.knowledge.ingestion.repository import Repository


def _pdf_paths(root: Path) -> tuple[list[str], bool]:
    if not root.is_dir():
        raise IngestionError("SOURCE_DIRECTORY_UNAVAILABLE")
    complete = True

    def on_error(error: OSError) -> None:
        nonlocal complete
        complete = False

    paths = []
    for directory, directories, filenames in os.walk(root, followlinks=False, onerror=on_error):
        directories[:] = sorted(name for name in directories if not (Path(directory) / name).is_symlink())
        for filename in sorted(filenames):
            path = Path(directory) / filename
            if path.suffix.lower() == ".pdf" and not path.is_symlink():
                paths.append(path.relative_to(root).as_posix())
    return paths, complete


class Scanner:
    def __init__(self, repository: Repository, settings: Any, pipeline: Any, owner: str, batch: Any) -> None:
        self.repository = repository
        self.settings = settings
        self.pipeline = pipeline
        self.owner = owner
        self.batch = batch

    async def scan_once(self) -> None:
        seconds = self.settings.knowledge_ingest_lease_seconds
        generation = await self.repository.begin_scan(self.owner, seconds)
        if generation is None:
            return

        async def renew() -> None:
            while True:
                await asyncio.sleep(max(0.2, seconds / 3))
                await self.repository.renew_scan(self.owner, generation, seconds)

        async def scan() -> None:
            error = None
            root = Path(self.settings.knowledge_source_dir)
            try:
                paths, complete = await asyncio.to_thread(_pdf_paths, root)
                if not complete:
                    raise IngestionError("SOURCE_SCAN_FAILED")
                if not set(self.batch.approved).issubset(paths):
                    raise IngestionError("BATCH_SOURCE_MISSING")
                for relative_path in paths:
                    if relative_path not in self.batch.approved:
                        continue
                    source = None
                    try:
                        path = await asyncio.to_thread(source_path, root, relative_path)
                        stat = await asyncio.to_thread(path.stat)
                        source = await self.repository.observe_source(
                            self.owner, generation, relative_path, stat.st_size, stat.st_mtime_ns,
                            self.settings.knowledge_file_stable_seconds,
                        )
                        if not source.ready:
                            continue
                        content_hash = await asyncio.to_thread(
                            read_source, root, source, self.pipeline.max_pdf_bytes,
                        )
                        if content_hash != self.batch.approved[relative_path]:
                            raise IngestionError("BATCH_SOURCE_CHANGED")
                        revision_id = self.pipeline.revision_id(content_hash)
                        await self.repository.bind_source(
                            self.owner, generation, source, content_hash, title=Path(relative_path).stem,
                            revision_id=revision_id,
                            pipeline_version=self.pipeline.version,
                            collection_name=self.settings.knowledge_ingest_collection,
                            embedding_model=self.settings.knowledge_embedding_model,
                        )

                        async def confirm_content() -> str:
                            return await asyncio.to_thread(read_source, root, source, self.pipeline.max_pdf_bytes)

                        await self.repository.adopt_published_source(
                            self.owner, generation, source, content_hash, confirm_content,
                            revision_id=revision_id,
                        )
                    except LeaseLost:
                        raise
                    except Exception as exc:
                        if source is None:
                            error = "SOURCE_SCAN_FAILED"
                        code = exc.code if isinstance(exc, IngestionError) else "SOURCE_UNAVAILABLE"
                        await self.repository.source_error(
                            self.owner, generation, source.id if source else "", code,
                        )
                        raise IngestionError(code) from None
            except LeaseLost:
                raise
            except IngestionError as exc:
                error = exc.code
            except Exception:
                error = "SOURCE_SCAN_FAILED"
            await self.repository.finish_scan(self.owner, generation, error, partial=True)
            if error:
                raise IngestionError(error)

        work = asyncio.create_task(scan())
        heartbeat = asyncio.create_task(renew())
        try:
            done, _ = await asyncio.wait((work, heartbeat), return_when=asyncio.FIRST_COMPLETED)
            if work in done:
                await work
            else:
                await heartbeat
        finally:
            work.cancel()
            heartbeat.cancel()
            await asyncio.gather(work, heartbeat, return_exceptions=True)
