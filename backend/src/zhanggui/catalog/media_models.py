from datetime import datetime

from sqlalchemy import DateTime, ForeignKey, ForeignKeyConstraint, Integer, JSON, String, UniqueConstraint
from sqlalchemy.orm import Mapped, mapped_column

from zhanggui.storage.models import Base, utc_now_naive


class CatalogImage(Base):
    __tablename__ = "catalog_images"
    __table_args__ = (UniqueConstraint("sku_id", "id", name="uq_catalog_image_sku_id"),)
    id: Mapped[str] = mapped_column(String(32), primary_key=True)
    sku_id: Mapped[str] = mapped_column(ForeignKey("catalog_skus.id"))
    sort_order: Mapped[int] = mapped_column(Integer)
    object_key: Mapped[str] = mapped_column(String(64), unique=True)
    sha256: Mapped[str] = mapped_column(String(64))
    size_bytes: Mapped[int] = mapped_column(Integer)
    width: Mapped[int] = mapped_column(Integer)
    height: Mapped[int] = mapped_column(Integer)
    alt: Mapped[str] = mapped_column(String(255))
    source_url: Mapped[str | None] = mapped_column(String(2048))
    source_note: Mapped[str] = mapped_column(String(1024))
    license: Mapped[str] = mapped_column(String(512))
    created_by: Mapped[str] = mapped_column(String(128))
    created_at: Mapped[datetime] = mapped_column(DateTime, default=utc_now_naive)


class CatalogGallery(Base):
    __tablename__ = "catalog_galleries"
    __table_args__ = (ForeignKeyConstraint(["sku_id", "default_image_id"], ["catalog_images.sku_id", "catalog_images.id"], name="fk_catalog_gallery_default"),)
    sku_id: Mapped[str] = mapped_column(ForeignKey("catalog_skus.id"), primary_key=True)
    default_image_id: Mapped[str] = mapped_column(String(32))


class CatalogAdminCommand(Base):
    __tablename__ = "catalog_admin_commands"
    owner_id: Mapped[str] = mapped_column(String(128), primary_key=True)
    idempotency_key: Mapped[str] = mapped_column(String(128), primary_key=True)
    operation: Mapped[str] = mapped_column(String(64))
    request_hash: Mapped[str] = mapped_column(String(64))
    result_json: Mapped[dict] = mapped_column(JSON)
    created_at: Mapped[datetime] = mapped_column(DateTime, default=utc_now_naive)
