from datetime import UTC, datetime
from typing import Any

from sqlalchemy import BigInteger, Boolean, DateTime, ForeignKey, Index, Integer, JSON, LargeBinary, String, Text, UniqueConstraint, and_, select
from sqlalchemy.dialects.mysql import LONGBLOB
from sqlalchemy.orm import DeclarativeBase, Mapped, mapped_column, relationship


def utc_now_naive() -> datetime:
    return datetime.now(UTC).replace(tzinfo=None)


class Base(DeclarativeBase):
    pass


class PlatformSession(Base):
    __tablename__ = "platform_sessions"
    __table_args__ = (
        Index("ix_platform_sessions_owner_created", "owner_id", "created_at", "id"),
        Index("ix_platform_sessions_owner_active_pin", "owner_id", "deleted_at", "is_pinned", "updated_at", "id"),
    )

    id: Mapped[str] = mapped_column(String(36), primary_key=True)
    owner_id: Mapped[str] = mapped_column(String(191), nullable=False)
    title: Mapped[str] = mapped_column(String(255), nullable=False)
    mode: Mapped[str] = mapped_column(String(32), nullable=False)
    version: Mapped[int] = mapped_column(BigInteger, nullable=False, default=1)
    state_json: Mapped[dict[str, Any]] = mapped_column(JSON, nullable=False, default=dict)
    is_pinned: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False)
    pinned_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    deleted_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False, default=utc_now_naive)
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False, default=utc_now_naive, onupdate=utc_now_naive)


class PlatformRun(Base):
    __tablename__ = "platform_runs"
    __table_args__ = (
        UniqueConstraint("owner_id", "idempotency_key", name="uq_platform_runs_owner_idempotency"),
        Index("ix_platform_runs_owner_created", "owner_id", "created_at", "id"),
        Index("ix_platform_runs_queue", "status", "created_at", "id"),
        Index("ix_platform_runs_lease", "status", "lease_expires_at"),
    )

    id: Mapped[str] = mapped_column(String(36), primary_key=True)
    owner_id: Mapped[str] = mapped_column(String(191), nullable=False)
    session_id: Mapped[str] = mapped_column(String(36), ForeignKey("platform_sessions.id"), nullable=False)
    mode: Mapped[str] = mapped_column(String(32), nullable=False)
    capability_id: Mapped[str] = mapped_column(String(96), nullable=False)
    status: Mapped[str] = mapped_column(String(24), nullable=False, default="queued")
    input_json: Mapped[dict[str, Any]] = mapped_column(JSON, nullable=False)
    result_json: Mapped[dict[str, Any] | None] = mapped_column(JSON, nullable=True)
    error_json: Mapped[dict[str, Any] | None] = mapped_column(JSON, nullable=True)
    idempotency_key: Mapped[str] = mapped_column(String(128), nullable=False)
    attempt: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    last_event_sequence: Mapped[int] = mapped_column(BigInteger, nullable=False, default=0)
    lease_owner: Mapped[str | None] = mapped_column(String(128), nullable=True)
    lease_expires_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False, default=utc_now_naive)
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False, default=utc_now_naive, onupdate=utc_now_naive)

    messages: Mapped[list["PlatformMessage"]] = relationship(back_populates="run")


def visible_run(owner_id: str):
    """面向用户的任务读取必须同时满足父会话可见。"""
    return and_(
        PlatformRun.owner_id == owner_id,
        PlatformRun.session_id.in_(select(PlatformSession.id).where(
            PlatformSession.owner_id == owner_id, PlatformSession.deleted_at.is_(None),
        ).correlate(None)),
    )


class PlatformRunEvent(Base):
    __tablename__ = "platform_run_events"
    __table_args__ = (
        UniqueConstraint("run_id", "sequence", name="uq_platform_run_events_sequence"),
        Index("ix_platform_run_events_created", "run_id", "created_at", "sequence"),
    )

    id: Mapped[int] = mapped_column(BigInteger().with_variant(Integer(), "sqlite"), primary_key=True, autoincrement=True)
    run_id: Mapped[str] = mapped_column(String(36), ForeignKey("platform_runs.id"), nullable=False)
    sequence: Mapped[int] = mapped_column(BigInteger, nullable=False)
    event_type: Mapped[str] = mapped_column(String(96), nullable=False)
    step_id: Mapped[str | None] = mapped_column(String(96), nullable=True)
    payload_json: Mapped[dict[str, Any]] = mapped_column(JSON, nullable=False, default=dict)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False, default=utc_now_naive)


class PlatformMessage(Base):
    __tablename__ = "platform_messages"
    __table_args__ = (Index("ix_platform_messages_session_created", "session_id", "created_at", "id"),)

    id: Mapped[str] = mapped_column(String(36), primary_key=True)
    session_id: Mapped[str] = mapped_column(String(36), ForeignKey("platform_sessions.id"), nullable=False)
    run_id: Mapped[str | None] = mapped_column(String(36), ForeignKey("platform_runs.id"), nullable=True)
    role: Mapped[str] = mapped_column(String(16), nullable=False)
    blocks_json: Mapped[list[dict[str, Any]]] = mapped_column(JSON, nullable=False)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False, default=utc_now_naive)

    run: Mapped["PlatformRun | None"] = relationship(back_populates="messages")


class ServiceCheckpoint(Base):
    __tablename__ = "service_checkpoints"
    __table_args__ = {"mysql_engine": "InnoDB", "mysql_charset": "utf8mb4", "mysql_collate": "utf8mb4_0900_bin"}

    thread_id: Mapped[str] = mapped_column(String(191, collation="utf8mb4_0900_bin"), primary_key=True)
    namespace_hash: Mapped[str] = mapped_column(String(64, collation="utf8mb4_0900_bin"), primary_key=True)
    checkpoint_id: Mapped[str] = mapped_column(String(64, collation="utf8mb4_0900_bin"), primary_key=True)
    checkpoint_ns: Mapped[str] = mapped_column(Text, nullable=False)
    parent_checkpoint_id: Mapped[str | None] = mapped_column(String(64), nullable=True)
    checkpoint_type: Mapped[str] = mapped_column(String(32), nullable=False)
    checkpoint_blob: Mapped[bytes] = mapped_column(LargeBinary().with_variant(LONGBLOB(), "mysql"), nullable=False)
    metadata_type: Mapped[str] = mapped_column(String(32), nullable=False)
    metadata_blob: Mapped[bytes] = mapped_column(LargeBinary().with_variant(LONGBLOB(), "mysql"), nullable=False)


class ServiceCheckpointWrite(Base):
    __tablename__ = "service_checkpoint_writes"
    __table_args__ = {"mysql_engine": "InnoDB", "mysql_charset": "utf8mb4", "mysql_collate": "utf8mb4_0900_bin"}

    thread_id: Mapped[str] = mapped_column(String(191, collation="utf8mb4_0900_bin"), primary_key=True)
    namespace_hash: Mapped[str] = mapped_column(String(64, collation="utf8mb4_0900_bin"), primary_key=True)
    checkpoint_id: Mapped[str] = mapped_column(String(64, collation="utf8mb4_0900_bin"), primary_key=True)
    task_id: Mapped[str] = mapped_column(String(191, collation="utf8mb4_0900_bin"), primary_key=True)
    write_index: Mapped[int] = mapped_column(Integer, primary_key=True)
    task_path: Mapped[str] = mapped_column(Text, nullable=False)
    channel: Mapped[str] = mapped_column(Text, nullable=False)
    value_type: Mapped[str] = mapped_column(String(32), nullable=False)
    value_blob: Mapped[bytes] = mapped_column(LargeBinary().with_variant(LONGBLOB(), "mysql"), nullable=False)


class PlatformRunFeedback(Base):
    __tablename__ = "platform_run_feedback"
    __table_args__ = (
        UniqueConstraint("run_id", "owner_id", name="uq_run_feedback_run_owner"),
        Index("ix_run_feedback_stats", "capability_id", "rating", "created_at"),
    )

    id: Mapped[int] = mapped_column(BigInteger().with_variant(Integer(), "sqlite"), primary_key=True, autoincrement=True)
    run_id: Mapped[str] = mapped_column(String(36), ForeignKey("platform_runs.id"), nullable=False)
    session_id: Mapped[str] = mapped_column(String(36), nullable=False)
    owner_id: Mapped[str] = mapped_column(String(191), nullable=False)
    rating: Mapped[str] = mapped_column(String(16), nullable=False)
    reason_code: Mapped[str | None] = mapped_column(String(48), nullable=True)
    comment: Mapped[str | None] = mapped_column(Text, nullable=True)
    capability_id: Mapped[str] = mapped_column(String(96), nullable=False)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False, default=utc_now_naive)
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False, default=utc_now_naive, onupdate=utc_now_naive)


class PlatformRunSuggestion(Base):
    __tablename__ = "platform_run_suggestions"
    __table_args__ = (Index("ix_run_suggestions_session_created", "session_id", "created_at"),)

    run_id: Mapped[str] = mapped_column(String(36), ForeignKey("platform_runs.id"), primary_key=True)
    session_id: Mapped[str] = mapped_column(String(36), nullable=False)
    owner_id: Mapped[str] = mapped_column(String(191), nullable=False)
    status: Mapped[str] = mapped_column(String(24), nullable=False, default="pending")
    ghost_prompt: Mapped[str | None] = mapped_column(String(255), nullable=True)
    follow_ups_json: Mapped[list[str]] = mapped_column(JSON, nullable=False, default=list)
    model_name: Mapped[str | None] = mapped_column(String(96), nullable=True)
    latency_ms: Mapped[int | None] = mapped_column(Integer, nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False, default=utc_now_naive)
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False, default=utc_now_naive, onupdate=utc_now_naive)


class PlatformWorkspaceTelemetry(Base):
    __tablename__ = "platform_workspace_telemetry"
    __table_args__ = (
        Index("ix_ws_telemetry_type_created", "event_type", "created_at"),
        Index("ix_ws_telemetry_run", "run_id"),
    )

    id: Mapped[int] = mapped_column(BigInteger().with_variant(Integer(), "sqlite"), primary_key=True, autoincrement=True)
    owner_id: Mapped[str] = mapped_column(String(191), nullable=False)
    session_id: Mapped[str | None] = mapped_column(String(36), nullable=True)
    run_id: Mapped[str | None] = mapped_column(String(36), nullable=True)
    event_type: Mapped[str] = mapped_column(String(48), nullable=False)
    payload_json: Mapped[dict[str, Any] | None] = mapped_column(JSON, nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False, default=utc_now_naive)
