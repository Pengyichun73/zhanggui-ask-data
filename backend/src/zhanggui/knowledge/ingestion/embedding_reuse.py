"""增量入库只复用同一来源、相同流水线、完全相同正文的向量。"""

import hashlib
from collections import defaultdict

from zhanggui.knowledge.ingestion.artifacts import Artifacts
from zhanggui.knowledge.ingestion.vector_writer import valid_vectors


class PreviousEmbeddings:
    def __init__(self, artifacts: Artifacts, document: str, revision: str, *, version: str, batch_size: int):
        self.artifacts = artifacts
        self.document = document
        self.revision = revision
        self.batch_size = batch_size
        self.positions: dict[str, int] = {}
        self.ids: list[str] = []
        self.last_batch: tuple[int, list[list[float]]] | None = None
        manifest = artifacts.read(document, revision, "manifest.json")
        if (not isinstance(manifest, dict) or manifest.get("document_id") != document
                or manifest.get("sha256") != document or manifest.get("vector_mode") != "dense-only"
                or manifest.get("revision_id") != revision or manifest.get("pipeline_version") != version):
            return
        chunks = artifacts.read(document, revision, "chunks.json")
        if not isinstance(chunks, list) or len(chunks) != manifest.get("chunk_count"):
            return
        ids: list[str] = []
        positions: dict[str, int] = {}
        for index, chunk in enumerate(chunks):
            if (not isinstance(chunk, dict) or chunk.get("document_id") != document
                    or chunk.get("revision_id") != revision or not isinstance(chunk.get("content"), str)):
                return
            text = chunk["content"]
            identifier = hashlib.sha256(f"{revision}:{index}:{text}".encode()).hexdigest()
            if chunk.get("chunk_id") != identifier:
                return
            ids.append(identifier)
            positions.setdefault(text, index)
        if ids == manifest.get("chunk_ids"):
            self.ids, self.positions = ids, positions

    def _batch(self, number: int) -> list[list[float]] | None:
        if self.last_batch is not None and self.last_batch[0] == number:
            return self.last_batch[1]
        cached = self.artifacts.read(self.document, self.revision, f"vectors/{number:08d}.json")
        start = number * self.batch_size
        ids = self.ids[start:start + self.batch_size]
        if (not isinstance(cached, dict) or cached.get("chunk_ids") != ids
                or cached.get("vector_mode") != "dense-only"
                or not valid_vectors(cached.get("dense_vectors"), len(ids))):
            return None
        vectors = cached["dense_vectors"]
        self.last_batch = (number, vectors)
        return vectors

    def lookup(self, texts: list[str]) -> dict[str, list[float]]:
        # 仅按需读相应批次，跨批只保留上一次读取的向量，避免整份手册向量常驻内存。
        groups: dict[int, list[tuple[str, int]]] = defaultdict(list)
        for text in texts:
            index = self.positions.get(text)
            if index is not None:
                number, offset = divmod(index, self.batch_size)
                groups[number].append((text, offset))
        result = {}
        for number, items in groups.items():
            batch = self._batch(number)
            if batch is not None:
                for text, offset in items:
                    result[text] = batch[offset]
        return result
