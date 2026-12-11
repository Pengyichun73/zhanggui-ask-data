from datetime import datetime

from sqlalchemy import Boolean, CheckConstraint, DateTime, Index, Integer, JSON, String
from sqlalchemy.orm import Mapped, mapped_column

from zhanggui.storage.models import Base, utc_now_naive


class AdminRoleBinding(Base):
    __tablename__ = "admin_role_bindings"
    owner_id: Mapped[str] = mapped_column(String(128), primary_key=True)
    role: Mapped[str] = mapped_column(String(32), primary_key=True)
    active: Mapped[bool] = mapped_column(Boolean, default=True)
    version: Mapped[int] = mapped_column(Integer, default=1)
    granted_by: Mapped[str] = mapped_column(String(128))
    reason: Mapped[str] = mapped_column(String(255))
    created_at: Mapped[datetime] = mapped_column(DateTime, default=utc_now_naive)
    updated_at: Mapped[datetime] = mapped_column(DateTime, default=utc_now_naive)
    __table_args__ = (CheckConstraint("version >= 1", name="ck_admin_role_version"),)


class AiMutationProposal(Base):
    __tablename__ = "ai_mutation_proposals"
    id: Mapped[str] = mapped_column(String(32), primary_key=True)
    owner_id: Mapped[str] = mapped_column(String(128))
    idempotency_key: Mapped[str] = mapped_column(String(128))
    request_hash: Mapped[str] = mapped_column(String(64))
    command_type: Mapped[str] = mapped_column(String(64))
    status: Mapped[str] = mapped_column(String(24))
    target_count: Mapped[int] = mapped_column(Integer)
    command_json: Mapped[dict] = mapped_column(JSON)
    preview_json: Mapped[dict] = mapped_column(JSON)
    expected_versions_json: Mapped[dict] = mapped_column(JSON)
    result_json: Mapped[dict | None] = mapped_column(JSON, nullable=True)
    version: Mapped[int] = mapped_column(Integer, default=1)
    created_at: Mapped[datetime] = mapped_column(DateTime, default=utc_now_naive)
    expires_at: Mapped[datetime] = mapped_column(DateTime)
    resolved_at: Mapped[datetime | None] = mapped_column(DateTime, nullable=True)
    __table_args__ = (
        Index("uq_ai_proposal_owner_key", "owner_id", "idempotency_key", unique=True),
        Index("ix_ai_proposal_owner_page", "owner_id", "created_at", "id"),
        Index("ix_ai_proposal_pending", "status", "expires_at", "id"),
        CheckConstraint("target_count BETWEEN 1 AND 50", name="ck_ai_proposal_count"),
        CheckConstraint("version >= 1", name="ck_ai_proposal_version"),
        CheckConstraint("status IN ('pending','confirmed','rejected','expired','conflicted')", name="ck_ai_proposal_status"),
        CheckConstraint("expires_at > created_at", name="ck_ai_proposal_expiry"),
    )


class AdminAuditLog(Base):
    __tablename__ = "admin_audit_logs"
    id: Mapped[str] = mapped_column(String(32), primary_key=True)
    actor_owner_id: Mapped[str] = mapped_column(String(128))
    action: Mapped[str] = mapped_column(String(64))
    target_type: Mapped[str] = mapped_column(String(32))
    target_id: Mapped[str] = mapped_column(String(128))
    command_ref: Mapped[str] = mapped_column(String(128))
    request_hash: Mapped[str] = mapped_column(String(64))
    summary_json: Mapped[dict] = mapped_column(JSON)
    created_at: Mapped[datetime] = mapped_column(DateTime, default=utc_now_naive)
    __table_args__ = (
        Index("ix_admin_audit_page", "created_at", "id"),
        Index("ix_admin_audit_actor_page", "actor_owner_id", "created_at", "id"),
        Index("ix_admin_audit_target_page", "target_type", "target_id", "created_at", "id"),
    )
