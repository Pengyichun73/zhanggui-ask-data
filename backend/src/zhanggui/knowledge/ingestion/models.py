from datetime import datetime

from sqlalchemy import BigInteger, Boolean, CheckConstraint, DateTime, ForeignKey, Index, Integer, String, Text, UniqueConstraint, false
from sqlalchemy.orm import Mapped, mapped_column

from zhanggui.catalog.models import Sku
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


class KnowledgeVisibility(Base):
    __tablename__ = "knowledge_document_visibility"
    __table_args__ = (
        CheckConstraint("visibility IN ('public', 'private')", name="ck_kb_visibility_value"),
        CheckConstraint("version > 0", name="ck_kb_visibility_version"), TABLE_OPTIONS,
    )
    document_id: Mapped[str] = mapped_column(ForeignKey(KnowledgeDocument.id, name="fk_kb_visibility_document"), primary_key=True)
    visibility: Mapped[str] = mapped_column(String(16), nullable=False)
    version: Mapped[int] = mapped_column(BigInteger, nullable=False)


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


class KnowledgeDocumentRelation(Base):
    __tablename__ = "knowledge_document_relations"
    __table_args__ = (
        UniqueConstraint("source_doc_id", "target_doc_id", "relation_type", name="uq_kb_rel_pair"),
        Index("ix_kb_rel_target_active", "target_doc_id", "status", "relation_type", "priority"),
        Index("ix_kb_rel_source_active", "source_doc_id", "status"),
        CheckConstraint("source_doc_id <> target_doc_id", name="chk_kb_rel_no_self"),
        CheckConstraint("relation_type IN ('supplements','errata','supersedes')", name="chk_kb_rel_type"),
        CheckConstraint("status IN ('active','revoked')", name="chk_kb_rel_status"), TABLE_OPTIONS,
    )

    id: Mapped[str] = mapped_column(String(64), primary_key=True)
    source_doc_id: Mapped[str] = mapped_column(ForeignKey(KnowledgeDocument.id, name="fk_kb_rel_source"))
    target_doc_id: Mapped[str] = mapped_column(ForeignKey(KnowledgeDocument.id, name="fk_kb_rel_target"))
    relation_type: Mapped[str] = mapped_column(String(24))
    priority: Mapped[int] = mapped_column(Integer)
    effective_scope: Mapped[str | None] = mapped_column(String(255))
    summary: Mapped[str | None] = mapped_column(String(512))
    status: Mapped[str] = mapped_column(String(16), server_default="active")
    created_by: Mapped[str] = mapped_column(String(64))
    created_at: Mapped[datetime] = mapped_column(DateTime, default=utc_now_naive)
    updated_at: Mapped[datetime] = mapped_column(DateTime, default=utc_now_naive, onupdate=utc_now_naive)


class KnowledgeFigureAsset(Base):
    __tablename__ = "knowledge_figure_assets"
    __table_args__ = (
        UniqueConstraint("revision_id", "page_number", "figure_index", name="uq_kb_fig_rev_page_idx"),
        Index("ix_kb_fig_doc_page", "document_id", "revision_id", "page_number", "status"),
        CheckConstraint("page_number >= 1 AND figure_index >= 1", name="chk_kb_fig_page"),
        CheckConstraint("status IN ('active','archived')", name="chk_kb_fig_status"), TABLE_OPTIONS,
    )

    id: Mapped[str] = mapped_column(String(64), primary_key=True)
    document_id: Mapped[str] = mapped_column(ForeignKey(KnowledgeDocument.id, name="fk_kb_fig_doc"))
    revision_id: Mapped[str] = mapped_column(ForeignKey(KnowledgeRevision.id, name="fk_kb_fig_rev"))
    page_number: Mapped[int] = mapped_column(Integer)
    figure_index: Mapped[int] = mapped_column(Integer, server_default="1")
    caption: Mapped[str] = mapped_column(String(512))
    minio_bucket: Mapped[str] = mapped_column(String(128))
    minio_object_key: Mapped[str] = mapped_column(String(512))
    mime_type: Mapped[str] = mapped_column(String(64), server_default="image/png")
    width: Mapped[int | None] = mapped_column(Integer)
    height: Mapped[int | None] = mapped_column(Integer)
    sha256: Mapped[str] = mapped_column(String(64))
    status: Mapped[str] = mapped_column(String(16), server_default="active")
    created_at: Mapped[datetime] = mapped_column(DateTime, default=utc_now_naive)


class KnowledgeUploadJob(Base):
    __tablename__ = "knowledge_upload_jobs"
    __table_args__ = (
        Index("ix_kb_upload_sha256", "content_sha256"), Index("ix_kb_upload_status", "status", "created_at"),
        CheckConstraint("status IN ('accepted','deduplicated','queued','published','failed')", name="chk_kb_upload_status"),
        CheckConstraint(
            "(upload_mode = 'new' AND target_doc_id IS NULL AND target_source_id IS NULL AND relation_type IS NULL) OR "
            "(upload_mode = 'supplement' AND target_source_id IS NULL AND target_doc_id IS NOT NULL AND relation_type IS NOT NULL AND relation_type IN ('supplements','errata')) OR "
            "(upload_mode = 'supersede' AND target_source_id IS NOT NULL AND target_doc_id IS NOT NULL AND relation_type IS NOT NULL AND relation_type = 'supersedes')",
            name="chk_kb_upload_mode"), TABLE_OPTIONS,
    )

    id: Mapped[str] = mapped_column(String(64), primary_key=True)
    upload_mode: Mapped[str] = mapped_column(String(16))
    filename: Mapped[str] = mapped_column(String(512))
    content_sha256: Mapped[str] = mapped_column(String(64))
    size_bytes: Mapped[int] = mapped_column(BigInteger)
    local_raw_key: Mapped[str | None] = mapped_column(String(512))
    target_source_id: Mapped[str | None] = mapped_column(ForeignKey(KnowledgeSource.id, name="fk_kb_upload_source"))
    target_doc_id: Mapped[str | None] = mapped_column(ForeignKey(KnowledgeDocument.id, name="fk_kb_upload_target"))
    relation_type: Mapped[str | None] = mapped_column(String(24))
    effective_scope: Mapped[str | None] = mapped_column(String(255))
    summary: Mapped[str | None] = mapped_column(String(512))
    linked_sku_id: Mapped[str | None] = mapped_column(ForeignKey(Sku.id, name="fk_kb_upload_sku"))
    deduplicated: Mapped[bool] = mapped_column(Boolean, server_default=false())
    result_doc_id: Mapped[str | None] = mapped_column(ForeignKey(KnowledgeDocument.id, name="fk_kb_upload_result"))
    status: Mapped[str] = mapped_column(String(24), server_default="accepted")
    error_code: Mapped[str | None] = mapped_column(String(64))
    created_by: Mapped[str] = mapped_column(String(64))
    created_at: Mapped[datetime] = mapped_column(DateTime, default=utc_now_naive)
    updated_at: Mapped[datetime] = mapped_column(DateTime, default=utc_now_naive, onupdate=utc_now_naive)
