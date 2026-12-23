from datetime import datetime

from sqlalchemy import DateTime, Float, Index, JSON, String
from sqlalchemy.orm import Mapped, mapped_column

from zhanggui.storage.models import Base, utc_now_naive


class McpApiKey(Base):
    __tablename__ = "mcp_api_keys"
    __table_args__ = (
        Index("uq_mcp_key_digest", "key_digest", unique=True),
        Index("ix_mcp_key_owner_validity", "owner_id", "revoked_at", "expires_at"),
        {"mysql_engine": "InnoDB", "mysql_charset": "utf8mb4", "mysql_collate": "utf8mb4_0900_bin"},
    )

    id: Mapped[str] = mapped_column(String(32), primary_key=True)
    owner_id: Mapped[str] = mapped_column(String(64))
    label: Mapped[str] = mapped_column(String(80))
    key_prefix: Mapped[str] = mapped_column(String(20))
    key_digest: Mapped[str] = mapped_column(String(64))
    scopes: Mapped[list[str]] = mapped_column(JSON)
    created_at: Mapped[datetime] = mapped_column(DateTime, default=utc_now_naive)
    expires_at: Mapped[datetime] = mapped_column(DateTime)
    revoked_at: Mapped[datetime | None] = mapped_column(DateTime)
    last_used_at: Mapped[datetime | None] = mapped_column(DateTime)


class McpAuditLog(Base):
    __tablename__ = "mcp_audit_logs"
    __table_args__ = (
        Index("ix_mcp_audit_owner_created", "owner_id", "created_at"),
        Index("ix_mcp_audit_credential_created", "credential_id", "created_at"),
        {"mysql_engine": "InnoDB", "mysql_charset": "utf8mb4", "mysql_collate": "utf8mb4_0900_bin"},
    )

    id: Mapped[str] = mapped_column(String(32), primary_key=True)
    owner_id: Mapped[str] = mapped_column(String(64))
    credential_id: Mapped[str] = mapped_column(String(32))
    tool_name: Mapped[str] = mapped_column(String(80))
    scope: Mapped[str] = mapped_column(String(48))
    outcome: Mapped[str] = mapped_column(String(24))
    error_code: Mapped[str | None] = mapped_column(String(64))
    duration_ms: Mapped[float] = mapped_column(Float, default=0.0)
    created_at: Mapped[datetime] = mapped_column(DateTime, default=utc_now_naive)
