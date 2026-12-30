from datetime import datetime
from typing import Any

from sqlalchemy import DateTime, Index, Integer, JSON, String, UniqueConstraint
from sqlalchemy.orm import Mapped, mapped_column

from zhanggui.storage.models import Base, utc_now_naive


class CommerceSandboxOrder(Base):
    __tablename__ = "commerce_sandbox_orders"
    __table_args__ = (
        UniqueConstraint("owner_id", "idempotency_key", name="uq_commerce_sandbox_idem"),
        Index("ix_commerce_sandbox_owner_time", "owner_id", "created_at"),
        Index("ix_commerce_sandbox_created", "created_at"),
    )

    order_id: Mapped[str] = mapped_column(String(50), primary_key=True)
    owner_id: Mapped[str] = mapped_column(String(191), nullable=False)
    customer_id: Mapped[str] = mapped_column(String(50), nullable=False)
    source_type: Mapped[str] = mapped_column(String(32), nullable=False, default="sku_detail")
    source_plan_id: Mapped[str | None] = mapped_column(String(64), nullable=True)
    idempotency_key: Mapped[str] = mapped_column(String(128), nullable=False)
    carrier_name: Mapped[str | None] = mapped_column(String(32), nullable=True)
    logistics_id: Mapped[str | None] = mapped_column(String(50), nullable=True)
    stage_index: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    anomaly_code: Mapped[str | None] = mapped_column(String(32), nullable=True)
    anomaly_note: Mapped[str | None] = mapped_column(String(255), nullable=True)
    receiver_summary: Mapped[str] = mapped_column(String(255), nullable=False)
    destination_city: Mapped[str] = mapped_column(String(64), nullable=False)
    nodes_json: Mapped[list[dict[str, Any]]] = mapped_column(JSON, nullable=False, default=list)
    items_json: Mapped[list[dict[str, Any]]] = mapped_column(JSON, nullable=False, default=list)
    created_at: Mapped[datetime] = mapped_column(DateTime, nullable=False, default=utc_now_naive)
    updated_at: Mapped[datetime] = mapped_column(DateTime, nullable=False, default=utc_now_naive)
