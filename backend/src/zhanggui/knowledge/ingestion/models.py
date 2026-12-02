from datetime import datetime

from sqlalchemy import BigInteger, Boolean, DateTime, ForeignKey, Index, Integer, String, Text, UniqueConstraint
from sqlalchemy.orm import Mapped, mapped_column

from zhanggui.storage.models import Base, utc_now_naive


TABLE_OPTIONS = {"mysql_engine": "InnoDB", "mysql_charset": "utf8mb4", "mysql_collate": "utf8mb4_0900_bin"}
ACTIVE_STATUSES = ("parsing", "chunking", "embedding", "indexing")
STATUSES = ("queued", *ACTIVE_STATUSES, "published", "failed", "needs_ocr")


class KnowledgeDocument(Base):
    __tablename__ = "knowledge_ingest_documents"
    __table_args__ = (
        UniqueConstraint("sha256", name="uq_knowledge_document_sha256"),
        Index("ix_knowledge_document_updated", "updated_at", "id"), TABLE_OPTIONS,
    )

    id: Mapped[str] = mapped_column(String(64), primary_key=True)
    sha256: Mapped[str] = mapped_column(String(64), nullable=False)
    title: Mapped[str] = mapped_column(String(512), nullable=False)
    size_bytes: Mapped[int] = mapped_column(BigInteger, nullable=False)
    latest_revision_id: Mapped[str | None] = mapped_column(String(64), nullable=True)
    published_revision_id: Mapped[str | None] = mapped_column(String(64), nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime, nullable=False, default=utc_now_naive)
    updated_at: Mapped[datetime] = mapped_column(DateTime, nullable=False, default=utc_now_naive, onupdate=utc_now_naive)


class KnowledgeRevision(Base):
    __tablename__ = "knowledge_ingest_revisions"
    __table_args__ = (
        Index("ix_knowledge_revision_queue", "status", "next_attempt_at", "created_at"),
        Index("ix_knowledge_revision_lease", "status", "lease_expires_at"),
        Index("ix_knowledge_revision_document", "document_id", "created_at"),
        TABLE_OPTIONS,
    )

    id: Mapped[str] = mapped_column(String(64), primary_key=True)
    document_id: Mapped[str] = mapped_column(String(64), ForeignKey(
        "knowledge_ingest_documents.id", name="fk_knowledge_revision_document",
    ), nullable=False)
    pipeline_version: Mapped[str] = mapped_column(String(128), nullable=False)
    collection_name: Mapped[str] = mapped_column(String(255), nullable=False)
    embedding_model: Mapped[str] = mapped_column(String(255), nullable=False)
    vector_mode: Mapped[str] = mapped_column(String(32), nullable=False, default="dense-only")
    status: Mapped[str] = mapped_column(String(24), nullable=False, default="queued")
    attempts: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    lease_token: Mapped[int] = mapped_column(BigInteger, nullable=False, default=0)
    lease_owner: Mapped[str | None] = mapped_column(String(64), nullable=True)
    lease_expires_at: Mapped[datetime | None] = mapped_column(DateTime, nullable=True)
    next_attempt_at: Mapped[datetime | None] = mapped_column(DateTime, nullable=True)
    error_code: Mapped[str | None] = mapped_column(String(64), nullable=True)
    page_count: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    chunk_count: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    embedded_chunks: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    indexed_chunks: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    published_at: Mapped[datetime | None] = mapped_column(DateTime, nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime, nullable=False, default=utc_now_naive)
    updated_at: Mapped[datetime] = mapped_column(DateTime, nullable=False, default=utc_now_naive, onupdate=utc_now_naive)


class KnowledgeSource(Base):
    __tablename__ = "knowledge_ingest_sources"
    __table_args__ = (
        Index("ix_knowledge_source_document", "sha256", "missing_since"),
        Index("ix_knowledge_source_published", "published_sha256"),
        Index("ix_knowledge_source_seen", "seen"),
        TABLE_OPTIONS,
    )

    id: Mapped[str] = mapped_column(String(64), primary_key=True)
    relative_path: Mapped[str] = mapped_column(Text, nullable=False)
    sha256: Mapped[str | None] = mapped_column(String(64), ForeignKey(
        "knowledge_ingest_documents.id", name="fk_knowledge_source_document",
    ), nullable=True)
    published_sha256: Mapped[str | None] = mapped_column(String(64), ForeignKey(
        "knowledge_ingest_documents.id", name="fk_knowledge_source_published",
    ), nullable=True)
    size_bytes: Mapped[int] = mapped_column(BigInteger, nullable=False)
    mtime_ns: Mapped[int] = mapped_column(BigInteger, nullable=False)
    seen: Mapped[int] = mapped_column(BigInteger, nullable=False)
    stable_since: Mapped[datetime] = mapped_column(DateTime, nullable=False)
    first_seen_at: Mapped[datetime] = mapped_column(DateTime, nullable=False, default=utc_now_naive)
    last_seen_at: Mapped[datetime] = mapped_column(DateTime, nullable=False, default=utc_now_naive)
    missing_since: Mapped[datetime | None] = mapped_column(DateTime, nullable=True)
    ready: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False)
    error_code: Mapped[str | None] = mapped_column(String(64), nullable=True)


class KnowledgeScan(Base):
    __tablename__ = "knowledge_ingest_scans"
    __table_args__ = (TABLE_OPTIONS,)

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    generation: Mapped[int] = mapped_column(BigInteger, nullable=False, default=0)
    lease_owner: Mapped[str | None] = mapped_column(String(64), nullable=True)
    lease_expires_at: Mapped[datetime | None] = mapped_column(DateTime, nullable=True)
    started_at: Mapped[datetime | None] = mapped_column(DateTime, nullable=True)
    completed_at: Mapped[datetime | None] = mapped_column(DateTime, nullable=True)
    scanned_files: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    failed_files: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    error_code: Mapped[str | None] = mapped_column(String(64), nullable=True)
    worker_heartbeat_at: Mapped[datetime | None] = mapped_column(DateTime, nullable=True)
    actual_enabled: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False)
