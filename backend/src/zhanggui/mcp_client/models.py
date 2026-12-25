from datetime import datetime

from sqlalchemy import Boolean, DateTime, Index, Integer, String, Text
from sqlalchemy.dialects.mysql import LONGTEXT
from sqlalchemy.orm import Mapped, mapped_column

from zhanggui.storage.models import Base, utc_now_naive


class ExternalMcpServer(Base):
    __tablename__ = 'external_mcp_servers'
    __table_args__ = (
        Index('uq_external_mcp_slug', 'slug', unique=True),
        Index('ix_external_mcp_enabled', 'enabled', 'health_status'),
        {'mysql_engine': 'InnoDB', 'mysql_charset': 'utf8mb4', 'mysql_collate': 'utf8mb4_0900_bin'},
    )
    id: Mapped[str] = mapped_column(String(36), primary_key=True)
    slug: Mapped[str] = mapped_column(String(48))
    display_name: Mapped[str] = mapped_column(String(120))
    transport: Mapped[str] = mapped_column(String(24), default='streamable_http')
    endpoint_url: Mapped[str] = mapped_column(String(1024))
    auth_type: Mapped[str] = mapped_column(String(32), default='bearer')
    auth_header_name: Mapped[str | None] = mapped_column(String(64))
    encrypted_secret: Mapped[str | None] = mapped_column(Text)
    allowed_roles_json: Mapped[str] = mapped_column(Text)
    readonly_only: Mapped[bool] = mapped_column(Boolean, default=True)
    timeout_ms: Mapped[int] = mapped_column(Integer, default=15000)
    enabled: Mapped[bool] = mapped_column(Boolean, default=False)
    health_status: Mapped[str] = mapped_column(String(24), default='unknown')
    last_synced_at: Mapped[datetime | None] = mapped_column(DateTime)
    last_error: Mapped[str | None] = mapped_column(String(512))
    cached_tools_json: Mapped[str | None] = mapped_column(LONGTEXT().with_variant(Text(), 'sqlite'))
    version: Mapped[int] = mapped_column(Integer, default=1)
    created_by: Mapped[str] = mapped_column(String(128))
    created_at: Mapped[datetime] = mapped_column(DateTime, default=utc_now_naive)
    updated_at: Mapped[datetime] = mapped_column(DateTime, default=utc_now_naive, onupdate=utc_now_naive)


class ExternalMcpAuditLog(Base):
    __tablename__ = 'external_mcp_audit_logs'
    __table_args__ = (
        Index('ix_external_mcp_audit_user_time', 'user_id', 'created_at'),
        Index('ix_external_mcp_audit_server_time', 'server_id', 'created_at'),
        {'mysql_engine': 'InnoDB', 'mysql_charset': 'utf8mb4', 'mysql_collate': 'utf8mb4_0900_bin'},
    )
    id: Mapped[str] = mapped_column(String(36), primary_key=True)
    run_id: Mapped[str | None] = mapped_column(String(36))
    user_id: Mapped[str] = mapped_column(String(128))
    server_id: Mapped[str] = mapped_column(String(36))
    server_slug: Mapped[str] = mapped_column(String(48))
    tool_name: Mapped[str] = mapped_column(String(128))
    namespaced_tool: Mapped[str] = mapped_column(String(192))
    outcome: Mapped[str] = mapped_column(String(24))
    duration_ms: Mapped[int] = mapped_column(Integer, default=0)
    error_code: Mapped[str | None] = mapped_column(String(64))
    args_digest: Mapped[str] = mapped_column(String(64))
    created_at: Mapped[datetime] = mapped_column(DateTime, default=utc_now_naive)
