from datetime import datetime
from decimal import Decimal

from sqlalchemy import Boolean, DateTime, ForeignKey, Integer, Numeric, String, Text, UniqueConstraint
from sqlalchemy.orm import Mapped, mapped_column

from zhanggui.storage.models import Base, utc_now_naive


class Category(Base):
    __tablename__ = "catalog_categories"
    id: Mapped[str] = mapped_column(String(64), primary_key=True)
    parent_id: Mapped[str | None] = mapped_column(ForeignKey("catalog_categories.id"))
    name: Mapped[str] = mapped_column(String(128))
    slug: Mapped[str] = mapped_column(String(64), unique=True)


class Product(Base):
    __tablename__ = "catalog_products"
    id: Mapped[str] = mapped_column(String(64), primary_key=True)
    category_id: Mapped[str] = mapped_column(ForeignKey("catalog_categories.id"), index=True)
    brand: Mapped[str] = mapped_column(String(128))
    name: Mapped[str] = mapped_column(String(255))
    series: Mapped[str | None] = mapped_column(String(128))
    description: Mapped[str] = mapped_column(Text)


class Sku(Base):
    __tablename__ = "catalog_skus"
    id: Mapped[str] = mapped_column(String(64), primary_key=True)
    product_id: Mapped[str] = mapped_column(ForeignKey("catalog_products.id"), index=True)
    model_code: Mapped[str] = mapped_column(String(191), index=True)
    variant_label: Mapped[str | None] = mapped_column(String(128))
    catalog_version: Mapped[int] = mapped_column(Integer, default=1)
    source_title: Mapped[str] = mapped_column(String(255))
    source_url: Mapped[str | None] = mapped_column(String(2048))
    source_note: Mapped[str] = mapped_column(Text)
    image_path: Mapped[str | None] = mapped_column(String(255))
    image_source_url: Mapped[str | None] = mapped_column(String(2048))
    image_license: Mapped[str | None] = mapped_column(String(512))


class SpecAttribute(Base):
    __tablename__ = "catalog_spec_attributes"
    __table_args__ = (UniqueConstraint("category_id", "key", name="uq_catalog_attribute_key"),)
    id: Mapped[str] = mapped_column(String(64), primary_key=True)
    category_id: Mapped[str] = mapped_column(ForeignKey("catalog_categories.id"), index=True)
    key: Mapped[str] = mapped_column(String(64))
    label: Mapped[str] = mapped_column(String(128))
    value_type: Mapped[str] = mapped_column(String(16))
    canonical_unit: Mapped[str | None] = mapped_column(String(32))
    filterable: Mapped[bool] = mapped_column(Boolean, default=True)
    comparable: Mapped[bool] = mapped_column(Boolean, default=True)
    display_order: Mapped[int] = mapped_column(Integer, default=0)


class SpecValue(Base):
    __tablename__ = "catalog_spec_values"
    sku_id: Mapped[str] = mapped_column(ForeignKey("catalog_skus.id"), primary_key=True)
    attribute_id: Mapped[str] = mapped_column(ForeignKey("catalog_spec_attributes.id"), primary_key=True)
    canonical_key: Mapped[str | None] = mapped_column(String(64))
    raw_key: Mapped[str | None] = mapped_column(String(128))
    match_method: Mapped[str | None] = mapped_column(String(32))
    confidence: Mapped[Decimal | None] = mapped_column(Numeric(4, 3))
    quality: Mapped[str] = mapped_column(String(20))
    numeric_value: Mapped[Decimal | None] = mapped_column(Numeric(24, 8))
    text_value: Mapped[str | None] = mapped_column(String(255))
    boolean_value: Mapped[bool | None] = mapped_column(Boolean)
    raw_value: Mapped[str | None] = mapped_column(String(512))
    raw_unit: Mapped[str | None] = mapped_column(String(32))
    source_title: Mapped[str | None] = mapped_column(String(255))
    source_url: Mapped[str | None] = mapped_column(String(2048))
    source_document_sha256: Mapped[str | None] = mapped_column(String(64))
    source_excerpt: Mapped[str | None] = mapped_column(String(2048))
    page_start: Mapped[int | None] = mapped_column(Integer)
    page_end: Mapped[int | None] = mapped_column(Integer)


class DocumentLink(Base):
    __tablename__ = "catalog_document_links"
    id: Mapped[str] = mapped_column(String(64), primary_key=True)
    sku_id: Mapped[str] = mapped_column(ForeignKey("catalog_skus.id"), index=True)
    title: Mapped[str] = mapped_column(String(255))
    document_id: Mapped[str | None] = mapped_column(String(64))
    revision_id: Mapped[str | None] = mapped_column(String(64))
    source_url: Mapped[str | None] = mapped_column(String(2048))
    source_document_sha256: Mapped[str | None] = mapped_column(String(64), index=True)
    basis: Mapped[str] = mapped_column(String(1024))
    confirmed: Mapped[bool] = mapped_column(Boolean, default=False)
    access_scope: Mapped[str] = mapped_column(String(24), default="owner_scoped")


class SpecEvidenceAnchor(Base):
    __tablename__ = "catalog_spec_evidence_anchors"
    id: Mapped[str] = mapped_column(String(64), primary_key=True)
    sku_id: Mapped[str] = mapped_column(String(64), index=True)
    attribute_id: Mapped[str] = mapped_column(String(64), index=True)
    document_sha256: Mapped[str] = mapped_column(String(64), index=True)
    revision_id: Mapped[str | None] = mapped_column(String(64))
    page_number: Mapped[int] = mapped_column(Integer)
    anchor_mode: Mapped[str] = mapped_column(String(16), default="bbox")
    bbox_x1: Mapped[Decimal | None] = mapped_column(Numeric(7, 6))
    bbox_y1: Mapped[Decimal | None] = mapped_column(Numeric(7, 6))
    bbox_x2: Mapped[Decimal | None] = mapped_column(Numeric(7, 6))
    bbox_y2: Mapped[Decimal | None] = mapped_column(Numeric(7, 6))
    matched_text: Mapped[str | None] = mapped_column(String(1024))
    confidence: Mapped[Decimal | None] = mapped_column(Numeric(4, 3))
    extractor_version: Mapped[str] = mapped_column(String(64), default="manual-v1")
    created_at: Mapped[datetime] = mapped_column(DateTime, default=utc_now_naive)
    updated_at: Mapped[datetime] = mapped_column(DateTime, default=utc_now_naive, onupdate=utc_now_naive)


class LegacySkuLink(Base):
    __tablename__ = "catalog_legacy_sku_links"
    source_system: Mapped[str] = mapped_column(String(32), primary_key=True)
    source_sku_id: Mapped[str] = mapped_column(String(50), primary_key=True)
    sku_id: Mapped[str] = mapped_column(ForeignKey("catalog_skus.id"), index=True)
    basis: Mapped[str] = mapped_column(String(1024))
    demo_mapping: Mapped[bool] = mapped_column(Boolean, default=True)


class ImportBatch(Base):
    __tablename__ = "catalog_import_batches"
    id: Mapped[str] = mapped_column(String(64), primary_key=True)
    fingerprint: Mapped[str] = mapped_column(String(64))
    imported_at: Mapped[datetime] = mapped_column(DateTime, default=utc_now_naive)


class RequirementRateLimit(Base):
    __tablename__ = "catalog_requirement_rate_limits"
    bucket: Mapped[str] = mapped_column(String(128), primary_key=True)
    attempts: Mapped[int] = mapped_column(Integer)
    expires_at: Mapped[datetime] = mapped_column(DateTime, index=True)
