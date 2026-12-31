from datetime import datetime
from decimal import Decimal
from typing import Any

from sqlalchemy import CheckConstraint, DateTime, ForeignKey, ForeignKeyConstraint, Index, Integer, JSON, Numeric, String, UniqueConstraint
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


_TABLE_OPTIONS = {"mysql_charset": "utf8mb4", "mysql_collate": "utf8mb4_bin"}


class CommerceRound(Base):
    __tablename__ = "commerce_rounds"
    __table_args__ = (
        UniqueConstraint("current_slot", name="uq_commerce_current"),
        CheckConstraint("(current_slot IS NOT NULL AND current_slot = 1 AND ended_at IS NULL) OR (current_slot IS NULL AND ended_at IS NOT NULL)", name="ck_commerce_current"),
        _TABLE_OPTIONS,
    )

    round_id: Mapped[str] = mapped_column(String(36), primary_key=True)
    current_slot: Mapped[int | None] = mapped_column(Integer)
    created_at: Mapped[datetime] = mapped_column(DateTime)
    ended_at: Mapped[datetime | None] = mapped_column(DateTime)
    reset_by: Mapped[str | None] = mapped_column(String(191))


class CommerceInventory(Base):
    __tablename__ = "commerce_inventory"
    __table_args__ = (
        CheckConstraint("locked >= 0 AND reserved >= 0 AND on_hand >= locked + reserved", name="ck_commerce_balance"),
        _TABLE_OPTIONS,
    )

    round_id: Mapped[str] = mapped_column(String(36), ForeignKey("commerce_rounds.round_id"), primary_key=True)
    sku_id: Mapped[str] = mapped_column(String(64), primary_key=True)
    on_hand: Mapped[int] = mapped_column(Integer)
    locked: Mapped[int] = mapped_column(Integer)
    reserved: Mapped[int] = mapped_column(Integer)
    updated_at: Mapped[datetime] = mapped_column(DateTime)


class CommerceOrder(Base):
    __tablename__ = "commerce_orders"
    __table_args__ = (
        Index("ix_commerce_owner_page", "round_id", "owner_id", "created_at", "order_id"),
        Index("ix_commerce_page", "round_id", "created_at", "order_id"),
        Index("ix_commerce_expiry", "round_id", "order_status", "expires_at", "order_id"),
        _TABLE_OPTIONS,
    )

    order_id: Mapped[str] = mapped_column(String(50), primary_key=True)
    round_id: Mapped[str] = mapped_column(String(36), ForeignKey("commerce_rounds.round_id"))
    owner_id: Mapped[str] = mapped_column(String(191))
    source_type: Mapped[str] = mapped_column(String(32))
    source_plan_id: Mapped[str | None] = mapped_column(String(64))
    order_status: Mapped[str] = mapped_column(String(32))
    version: Mapped[int] = mapped_column(Integer)
    total_amount: Mapped[Decimal] = mapped_column(Numeric(18, 2))
    receiver_summary: Mapped[str] = mapped_column(String(255))
    destination_city: Mapped[str] = mapped_column(String(64))
    carrier_name: Mapped[str] = mapped_column(String(32))
    expires_at: Mapped[datetime | None] = mapped_column(DateTime)
    payment_time: Mapped[datetime | None] = mapped_column(DateTime)
    delivered_time: Mapped[datetime | None] = mapped_column(DateTime)
    complete_time: Mapped[datetime | None] = mapped_column(DateTime)
    cancelled_at: Mapped[datetime | None] = mapped_column(DateTime)
    cancel_reason: Mapped[str | None] = mapped_column(String(64))
    refund_amount: Mapped[Decimal | None] = mapped_column(Numeric(18, 2))
    created_at: Mapped[datetime] = mapped_column(DateTime)
    updated_at: Mapped[datetime] = mapped_column(DateTime)


class CommerceOrderLine(Base):
    __tablename__ = "commerce_order_lines"
    __table_args__ = (
        UniqueConstraint("order_id", "sku_id", name="uq_commerce_order_sku"),
        UniqueConstraint("order_detail_id", "sku_id", name="uq_commerce_line_sku"),
        CheckConstraint("quantity BETWEEN 1 AND 999 AND consumed_quantity BETWEEN 0 AND quantity", name="ck_commerce_quantity"),
        _TABLE_OPTIONS,
    )

    order_detail_id: Mapped[str] = mapped_column(String(50), primary_key=True)
    order_id: Mapped[str] = mapped_column(String(50), ForeignKey("commerce_orders.order_id"))
    sku_id: Mapped[str] = mapped_column(String(64))
    snapshot_json: Mapped[dict[str, Any]] = mapped_column(JSON)
    quantity: Mapped[int] = mapped_column(Integer)
    unit_price: Mapped[Decimal] = mapped_column(Numeric(18, 2))
    line_amount: Mapped[Decimal] = mapped_column(Numeric(18, 2))
    line_version: Mapped[int] = mapped_column(Integer)
    consumed_quantity: Mapped[int] = mapped_column(Integer)


class CommercePostsale(Base):
    __tablename__ = "commerce_postsales"
    __table_args__ = (
        UniqueConstraint("order_detail_id", "active_slot", name="uq_commerce_active_claim"),
        UniqueConstraint("postsale_id", "order_detail_id", name="uq_commerce_claim_line"),
        CheckConstraint("active_slot IS NULL OR active_slot = 1", name="ck_commerce_active_claim"),
        CheckConstraint("quantity > 0 AND (accepted_quantity IS NULL OR accepted_quantity BETWEEN 0 AND quantity)", name="ck_commerce_accepted"),
        _TABLE_OPTIONS,
    )

    postsale_id: Mapped[str] = mapped_column(String(50), primary_key=True)
    order_detail_id: Mapped[str] = mapped_column(String(50), ForeignKey("commerce_order_lines.order_detail_id"))
    active_slot: Mapped[int | None] = mapped_column(Integer)
    postsale_type: Mapped[str] = mapped_column(String(32))
    status: Mapped[str] = mapped_column(String(32))
    version: Mapped[int] = mapped_column(Integer)
    quantity: Mapped[int] = mapped_column(Integer)
    reason: Mapped[str] = mapped_column(String(255))
    review_note: Mapped[str | None] = mapped_column(String(255))
    accepted_quantity: Mapped[int | None] = mapped_column(Integer)
    refund_amount: Mapped[Decimal | None] = mapped_column(Numeric(18, 2))
    created_at: Mapped[datetime] = mapped_column(DateTime)
    updated_at: Mapped[datetime] = mapped_column(DateTime)


class CommercePackage(Base):
    __tablename__ = "commerce_packages"
    __table_args__ = (
        Index("ix_commerce_packages_order", "order_id", "leg"),
        UniqueConstraint("postsale_id", "leg", name="uq_commerce_claim_leg"),
        CheckConstraint("(leg = 'forward' AND postsale_id IS NULL) OR "
                        "(leg IN ('return', 'replacement') AND postsale_id IS NOT NULL)",
                        name="ck_commerce_package_leg"),
        _TABLE_OPTIONS,
    )

    logistics_id: Mapped[str] = mapped_column(String(50), primary_key=True)
    order_id: Mapped[str] = mapped_column(String(50), ForeignKey("commerce_orders.order_id"))
    postsale_id: Mapped[str | None] = mapped_column(String(50), ForeignKey("commerce_postsales.postsale_id"))
    leg: Mapped[str] = mapped_column(String(32))
    carrier_name: Mapped[str] = mapped_column(String(32))
    stage_index: Mapped[int] = mapped_column(Integer)
    anomaly_code: Mapped[str | None] = mapped_column(String(32))
    anomaly_note: Mapped[str | None] = mapped_column(String(255))
    nodes_json: Mapped[list[dict[str, Any]]] = mapped_column(JSON)
    created_at: Mapped[datetime] = mapped_column(DateTime)
    updated_at: Mapped[datetime] = mapped_column(DateTime)


class CommerceOperation(Base):
    __tablename__ = "commerce_operations"
    __table_args__ = (
        UniqueConstraint("operation_id", "round_id", name="uq_commerce_operation_round"),
        CheckConstraint("outcome IN ('in_progress', 'succeeded', 'rejected', 'closed')", name="ck_commerce_outcome"),
        UniqueConstraint("round_id", "actor_id", "idempotency_key", name="uq_commerce_operation"),
        Index("ix_commerce_operation_order", "round_id", "order_id", "created_at"),
        _TABLE_OPTIONS,
    )

    operation_id: Mapped[str] = mapped_column(String(36), primary_key=True)
    round_id: Mapped[str] = mapped_column(String(36), ForeignKey("commerce_rounds.round_id"))
    actor_id: Mapped[str] = mapped_column(String(191))
    idempotency_key: Mapped[str] = mapped_column(String(128))
    action: Mapped[str] = mapped_column(String(64))
    request_hash: Mapped[str | None] = mapped_column(String(64))
    outcome: Mapped[str] = mapped_column(String(32))
    order_id: Mapped[str | None] = mapped_column(String(50))
    order_detail_id: Mapped[str | None] = mapped_column(String(50))
    postsale_id: Mapped[str | None] = mapped_column(String(50))
    result_json: Mapped[dict[str, Any] | None] = mapped_column(JSON)
    created_at: Mapped[datetime] = mapped_column(DateTime)
    updated_at: Mapped[datetime] = mapped_column(DateTime)


class CommerceStockMovement(Base):
    __tablename__ = "commerce_stock_movements"
    __table_args__ = (
        UniqueConstraint("operation_id", "order_detail_id", name="uq_commerce_movement_line"),
        ForeignKeyConstraint(["operation_id", "round_id"], ["commerce_operations.operation_id", "commerce_operations.round_id"]),
        ForeignKeyConstraint(["round_id", "sku_id"], ["commerce_inventory.round_id", "commerce_inventory.sku_id"]),
        ForeignKeyConstraint(["order_detail_id", "sku_id"],
                             ["commerce_order_lines.order_detail_id", "commerce_order_lines.sku_id"]),
        ForeignKeyConstraint(["postsale_id", "order_detail_id"],
                             ["commerce_postsales.postsale_id", "commerce_postsales.order_detail_id"]),
        Index("ix_commerce_stock_log", "round_id", "sku_id", "created_at"),
        Index("ix_commerce_line_log", "order_detail_id", "created_at"),
        _TABLE_OPTIONS,
    )

    movement_id: Mapped[str] = mapped_column(String(36), primary_key=True)
    operation_id: Mapped[str] = mapped_column(String(36))
    round_id: Mapped[str] = mapped_column(String(36))
    sku_id: Mapped[str] = mapped_column(String(64))
    order_detail_id: Mapped[str] = mapped_column(String(50))
    postsale_id: Mapped[str | None] = mapped_column(String(50))
    on_hand_delta: Mapped[int] = mapped_column(Integer)
    locked_delta: Mapped[int] = mapped_column(Integer)
    reserved_delta: Mapped[int] = mapped_column(Integer)
    created_at: Mapped[datetime] = mapped_column(DateTime)


class CommerceArchive(Base):
    __tablename__ = "commerce_archives"
    __table_args__ = (
        CheckConstraint("CHAR_LENGTH(TRIM(verified_by)) > 0 AND CHAR_LENGTH(TRIM(owner_id)) > 0", name="ck_commerce_verified_archive"),
        Index("ix_commerce_archive_page", "owner_id", "created_at", "order_id"),
        _TABLE_OPTIONS,
    )

    order_id: Mapped[str] = mapped_column(String(50), primary_key=True)
    owner_id: Mapped[str] = mapped_column(String(191))
    order_status: Mapped[str | None] = mapped_column(String(32))
    created_at: Mapped[datetime | None] = mapped_column(DateTime)
    snapshot_json: Mapped[dict[str, Any]] = mapped_column(JSON)
    verified_at: Mapped[datetime] = mapped_column(DateTime)
    verified_by: Mapped[str] = mapped_column(String(191))


class CommerceRegion(Base):
    __tablename__ = "commerce_regions"
    __table_args__ = (_TABLE_OPTIONS,)

    province: Mapped[str] = mapped_column(String(64), primary_key=True)
    city: Mapped[str] = mapped_column(String(64), primary_key=True)
    district: Mapped[str] = mapped_column(String(64), primary_key=True)


class CommerceCarrier(Base):
    __tablename__ = "commerce_carriers"
    __table_args__ = (
        UniqueConstraint("default_slot", name="uq_commerce_default_carrier"),
        CheckConstraint("default_slot IS NULL OR default_slot = 1", name="ck_commerce_default"),
        _TABLE_OPTIONS,
    )

    carrier_name: Mapped[str] = mapped_column(String(32), primary_key=True)
    default_slot: Mapped[int | None] = mapped_column(Integer)


class CommerceLegacyReview(Base):
    __tablename__ = "commerce_legacy_reviews"
    __table_args__ = (
        Index("ix_commerce_review_reference", "kind", "reference_id"),
        CheckConstraint(
            "kind IN ('real_order', 'grant', 'sku', 'manual') "
            "AND CHAR_LENGTH(TRIM(subject_id)) > 0 AND CHAR_LENGTH(TRIM(reference_id)) > 0 "
            "AND CHAR_LENGTH(TRIM(evidence_ref)) > 0 AND CHAR_LENGTH(TRIM(verified_by)) > 0 "
            "AND ((kind = 'manual' AND CHAR_LENGTH(TRIM(revision_id)) > 0) OR (kind <> 'manual' AND revision_id = ''))",
            name="ck_commerce_review",
        ),
        _TABLE_OPTIONS,
    )

    kind: Mapped[str] = mapped_column(String(16), primary_key=True)
    subject_id: Mapped[str] = mapped_column(String(191), primary_key=True)
    reference_id: Mapped[str] = mapped_column(String(64), primary_key=True)
    revision_id: Mapped[str] = mapped_column(String(64), primary_key=True)
    evidence_ref: Mapped[str] = mapped_column(String(255))
    verified_by: Mapped[str] = mapped_column(String(191))
    verified_at: Mapped[datetime] = mapped_column(DateTime)
