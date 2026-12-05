from datetime import datetime
from typing import Any

from sqlalchemy import BigInteger, Boolean, DateTime, ForeignKey, Index, Integer, JSON, String, UniqueConstraint
from sqlalchemy.orm import Mapped, mapped_column

from zhanggui.storage.models import Base, utc_now_naive


class ServiceCase(Base):
    __tablename__ = "service_cases"
    __table_args__ = (
        UniqueConstraint("session_id", name="uq_service_case_session"),
        Index("ix_service_cases_owner_updated", "owner_id", "updated_at", "id"),
    )

    id: Mapped[str] = mapped_column(String(36), primary_key=True)
    session_id: Mapped[str] = mapped_column(ForeignKey("platform_sessions.id"), nullable=False)
    owner_id: Mapped[str] = mapped_column(String(191), nullable=False)
    status: Mapped[str] = mapped_column(String(24), nullable=False, default="open")
    version: Mapped[int] = mapped_column(BigInteger, nullable=False, default=1)
    context_json: Mapped[dict[str, Any]] = mapped_column(JSON, nullable=False, default=dict)
    answer_run_id: Mapped[str | None] = mapped_column(String(36), nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime, nullable=False, default=utc_now_naive)
    updated_at: Mapped[datetime] = mapped_column(DateTime, nullable=False, default=utc_now_naive)


class CaseEvent(Base):
    __tablename__ = "service_case_events"
    __table_args__ = (UniqueConstraint("case_id", "version", name="uq_service_case_event_version"),)

    id: Mapped[int] = mapped_column(BigInteger().with_variant(Integer, "sqlite"), primary_key=True, autoincrement=True)
    case_id: Mapped[str] = mapped_column(ForeignKey("service_cases.id"), nullable=False)
    version: Mapped[int] = mapped_column(BigInteger, nullable=False)
    status: Mapped[str] = mapped_column(String(24), nullable=False)
    reason: Mapped[str] = mapped_column(String(96), nullable=False)
    run_id: Mapped[str | None] = mapped_column(String(36), nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime, nullable=False, default=utc_now_naive)


class CaseCommand(Base):
    __tablename__ = "service_case_commands"

    owner_id: Mapped[str] = mapped_column(String(191), primary_key=True)
    idempotency_key: Mapped[str] = mapped_column(String(128), primary_key=True)
    request_hash: Mapped[str] = mapped_column(String(64), nullable=False)
    result_json: Mapped[dict[str, Any]] = mapped_column(JSON, nullable=False)


class CustomerGrant(Base):
    __tablename__ = "service_customer_grants"

    owner_id: Mapped[str] = mapped_column(String(191), primary_key=True)
    source_system: Mapped[str] = mapped_column(String(32), primary_key=True, default="ecs")
    customer_id: Mapped[str] = mapped_column(String(50), primary_key=True)
    active: Mapped[bool] = mapped_column(Boolean, nullable=False, default=True)
    demo: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False)


class ProductModel(Base):
    __tablename__ = "service_product_models"

    id: Mapped[str] = mapped_column(String(64), primary_key=True)
    model_code: Mapped[str] = mapped_column(String(191), nullable=False, unique=True)
    display_name: Mapped[str] = mapped_column(String(255), nullable=False)


class SkuModelMapping(Base):
    __tablename__ = "service_sku_models"

    source_system: Mapped[str] = mapped_column(String(32), primary_key=True)
    sku_id: Mapped[str] = mapped_column(String(50), primary_key=True)
    product_id: Mapped[str] = mapped_column(ForeignKey("service_product_models.id"), nullable=False)
    basis: Mapped[str] = mapped_column(String(512), nullable=False)
    confirmed: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False)


class KnowledgeApplicability(Base):
    __tablename__ = "service_knowledge_applicability"

    product_id: Mapped[str] = mapped_column(ForeignKey("service_product_models.id"), primary_key=True)
    document_id: Mapped[str] = mapped_column(String(64), primary_key=True)
    revision_id: Mapped[str] = mapped_column(String(64), primary_key=True)
    basis: Mapped[str] = mapped_column(String(512), nullable=False)
    confirmed: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False)
