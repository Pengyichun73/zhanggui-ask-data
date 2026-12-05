import hashlib
import json
import re
from datetime import UTC, datetime
from pathlib import Path, PurePosixPath

from zhanggui.knowledge.ingestion.errors import IngestionError


class Batch:
    def __init__(self, settings):
        self.marker = Path(settings.knowledge_artifacts_dir) / "ingestion-paused.json"
        if self.marker.exists():
            raise IngestionError("BATCH_PAUSED")
        try:
            self.manifest = json.loads(Path(settings.knowledge_ingest_manifest).read_text(encoding="utf-8"))
            if (not isinstance(self.manifest, dict) or type(self.manifest["version"]) is not int
                    or self.manifest["version"] != 1 or not isinstance(self.manifest["files"], list)):
                raise ValueError()
            preflight = self.manifest.get("preflight")
            expected = {
                "max_pdf_bytes": settings.knowledge_max_pdf_mb * 1024 * 1024,
                "chunk_chars": min(settings.knowledge_chunk_chars, 1400),
                "chunk_overlap": settings.knowledge_chunk_overlap,
            }
            if preflight is not None and (
                not isinstance(preflight, dict) or {key: preflight.get(key) for key in expected} != expected
                or set(preflight) - (set(expected) | {"ocr_enabled"})
                or ("ocr_enabled" in preflight and (type(preflight["ocr_enabled"]) is not bool
                    or preflight["ocr_enabled"] != settings.knowledge_ocr_enabled))
            ):
                raise ValueError()
            self.approved = {}
            for entry in self.manifest["files"]:
                if not isinstance(entry, dict) or entry.get("status") not in {"ready", "blocked", "deferred", "duplicate"}:
                    raise ValueError()
                if entry["status"] != "ready":
                    continue
                if (type(entry.get("requires_ocr", False)) is not bool
                        or (entry.get("requires_ocr") and not settings.knowledge_ocr_enabled)):
                    raise ValueError()
                if not isinstance(entry["path"], str) or not isinstance(entry["sha256"], str):
                    raise ValueError()
                relative = PurePosixPath(entry["path"])
                if (not relative.parts or relative.is_absolute() or ".." in relative.parts
                        or relative.as_posix() != entry["path"] or relative.suffix.lower() != ".pdf"
                        or any(character in entry["path"] for character in ("\\", "\x00", ":"))
                        or entry["path"] in self.approved
                        or not re.fullmatch(r"[a-f0-9]{64}", entry["sha256"])):
                    raise ValueError()
                self.approved[entry["path"]] = entry["sha256"]
            if not self.approved:
                raise ValueError()
        except (OSError, ValueError, KeyError, TypeError):
            raise IngestionError("BATCH_MANIFEST_INVALID") from None
        self.document_ids = sorted(set(self.approved.values()))

    def pause(self, code, revision_id=None):
        self.marker.parent.mkdir(parents=True, exist_ok=True)
        try:
            with self.marker.open("x", encoding="utf-8") as stream:
                json.dump({"code": code, "revision_id": revision_id,
                           "paused_at": datetime.now(UTC).isoformat(),
                           "manifest_sha256": hashlib.sha256(json.dumps(self.manifest, sort_keys=True).encode()).hexdigest()}, stream)
        except FileExistsError:
            pass
