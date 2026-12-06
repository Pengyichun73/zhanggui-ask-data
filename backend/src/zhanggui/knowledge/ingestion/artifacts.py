import hashlib
import json
import os
import tempfile
from pathlib import Path, PurePosixPath
from typing import Any

from zhanggui.knowledge.ingestion.errors import IngestionError
from zhanggui.knowledge.ingestion.repository import Source


def source_path(root: Path, relative_path: str) -> Path:
    relative = PurePosixPath(relative_path)
    if relative.is_absolute() or ".." in relative.parts or "\\" in relative_path:
        raise IngestionError("SOURCE_UNAVAILABLE")
    try:
        resolved_root = root.resolve(strict=True)
        candidate = resolved_root.joinpath(*relative.parts)
        resolved = candidate.resolve(strict=True)
        if not resolved.is_relative_to(resolved_root) or candidate.is_symlink() or not resolved.is_file():
            raise IngestionError("SOURCE_UNAVAILABLE")
        return resolved
    except OSError:
        raise IngestionError("SOURCE_UNAVAILABLE") from None


def _signature(stat: os.stat_result) -> tuple[int, ...]:
    changed = getattr(stat, "st_birthtime_ns", stat.st_ctime_ns) if os.name == "nt" else stat.st_ctime_ns
    return stat.st_dev, stat.st_ino, stat.st_size, stat.st_mtime_ns, changed


def read_source(root: Path, source: Source, max_bytes: int, destination: Path | None = None) -> str:
    temporary: Path | None = None
    try:
        path = source_path(root, source.relative_path)
        before = path.stat()
        if (before.st_size, before.st_mtime_ns) != (source.size_bytes, source.mtime_ns):
            raise IngestionError("SOURCE_CHANGED")
        if before.st_size > max_bytes:
            raise IngestionError("PDF_TOO_LARGE")
        output = None
        if destination is not None:
            destination.parent.mkdir(parents=True, exist_ok=True)
            descriptor, name = tempfile.mkstemp(prefix=".original-", dir=destination.parent)
            temporary = Path(name)
            output = os.fdopen(descriptor, "wb")
        digest = hashlib.sha256()
        length = 0
        try:
            descriptor = os.open(path, os.O_RDONLY | getattr(os, "O_NOFOLLOW", 0) | getattr(os, "O_BINARY", 0))
            with os.fdopen(descriptor, "rb") as stream:
                if _signature(os.fstat(stream.fileno())) != _signature(before):
                    raise IngestionError("SOURCE_CHANGED")
                while block := stream.read(1024 * 1024):
                    length += len(block)
                    if length > max_bytes:
                        raise IngestionError("PDF_TOO_LARGE")
                    digest.update(block)
                    if output is not None:
                        output.write(block)
                after = os.fstat(stream.fileno())
            if (_signature(before) != _signature(after) or _signature(before) != _signature(path.stat())
                    or source_path(root, source.relative_path) != path or length != before.st_size):
                raise IngestionError("SOURCE_CHANGED")
            if output is not None:
                output.flush()
                os.fsync(output.fileno())
        finally:
            if output is not None:
                output.close()
        content_hash = digest.hexdigest()
        if destination is not None:
            if destination.parent.name != content_hash:
                raise IngestionError("SOURCE_CHANGED")
            os.replace(temporary, destination)
            temporary = None
        return content_hash
    except OSError:
        raise IngestionError("SOURCE_UNAVAILABLE") from None
    finally:
        if temporary is not None:
            temporary.unlink(missing_ok=True)


def file_hash(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as stream:
        while block := stream.read(1024 * 1024):
            digest.update(block)
    return digest.hexdigest()


def _json_bytes(value: Any) -> bytes:
    return json.dumps(value, ensure_ascii=False, sort_keys=True, separators=(",", ":"), allow_nan=False).encode("utf-8")


class Artifacts:
    def __init__(self, root: Path) -> None:
        self.root = root.resolve()

    def original(self, content_hash: str) -> Path:
        self._identifier(content_hash)
        return self.root / content_hash / "original.pdf"

    def path(self, content_hash: str, revision_id: str, name: str) -> Path:
        self._identifier(content_hash)
        self._identifier(revision_id)
        relative = PurePosixPath(name)
        if relative.is_absolute() or ".." in relative.parts or "\\" in name:
            raise IngestionError("CACHE_INVALID")
        return self.root / content_hash / revision_id / relative

    @staticmethod
    def _identifier(value: str) -> None:
        if len(value) != 64 or any(character not in "0123456789abcdef" for character in value):
            raise IngestionError("CACHE_INVALID")

    def read(self, content_hash: str, revision_id: str, name: str) -> Any | None:
        try:
            envelope = json.loads(self.path(content_hash, revision_id, name).read_text(encoding="utf-8"))
            data = envelope["data"]
            if envelope["sha256"] != hashlib.sha256(_json_bytes(data)).hexdigest():
                return None
            return data
        except (OSError, ValueError, KeyError, TypeError):
            return None

    def write(self, content_hash: str, revision_id: str, name: str, value: Any) -> None:
        destination = self.path(content_hash, revision_id, name)
        destination.parent.mkdir(parents=True, exist_ok=True)
        payload = _json_bytes({"sha256": hashlib.sha256(_json_bytes(value)).hexdigest(), "data": value})
        descriptor, temporary_name = tempfile.mkstemp(prefix=".stage-", dir=destination.parent)
        temporary = Path(temporary_name)
        try:
            with os.fdopen(descriptor, "wb") as stream:
                stream.write(payload)
                stream.flush()
                os.fsync(stream.fileno())
            os.replace(temporary, destination)
        finally:
            temporary.unlink(missing_ok=True)
