"""Material purchase (docs/purchasing.md): the studio's product catalog and the purchase state of
a project. The need itself is not stored: it is the material lines of the work tasks."""

from __future__ import annotations

import uuid
from datetime import datetime
from typing import Any

from sqlalchemy import (
    Boolean,
    DateTime,
    Float,
    ForeignKey,
    Index,
    Integer,
    Numeric,
    String,
    Text,
    UniqueConstraint,
    text,
)
from sqlalchemy.orm import Mapped, mapped_column

from floorplan_engine.service.db.models.base import Base, _id, now


class StudioProduct(Base):
    """The product a studio buys for an estimate material (key with its parameter: cable.3x2.5):
    the core studio's rows are the base of every other studio's, field by field."""

    __tablename__ = "studio_product"
    __table_args__ = (UniqueConstraint("studio_id", "key", name="uq_studio_product_key"),)
    id: Mapped[uuid.UUID] = _id()
    studio_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("studio.id", ondelete="CASCADE"))
    key: Mapped[str] = mapped_column(String(80))
    # Product fields (db/purchase.PRODUCT_FIELDS): "" / None — not set, the base one is used
    title: Mapped[str] = mapped_column(Text, default="")
    brand: Mapped[str] = mapped_column(String(100), default="")
    article: Mapped[str] = mapped_column(String(100), default="")
    url: Mapped[str] = mapped_column(Text, default="")
    shop: Mapped[str] = mapped_column(String(100), default="")
    pack_qty: Mapped[int | None] = mapped_column(Integer)
    pack_label: Mapped[str] = mapped_column(String(40), default="")
    reserve: Mapped[float | None] = mapped_column(Float)  # share; None — the default group's
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=now, onupdate=now)


class PurchaseItem(Base):
    """The purchase state of one material of a project (key — as in the task lines), or an extra
    material outside the estimate (extra, key None). A row appears with its first edit."""

    __tablename__ = "purchase_item"
    __table_args__ = (
        Index(
            "uq_purchase_item_key",
            "project_id",
            "key",
            unique=True,
            postgresql_where=text("key IS NOT NULL"),
        ),
    )
    id: Mapped[uuid.UUID] = _id()
    project_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("project.id", ondelete="CASCADE"))
    key: Mapped[str | None] = mapped_column(String(300))
    extra: Mapped[bool] = mapped_column(Boolean, default=False)
    position: Mapped[int] = mapped_column(Integer, default=0)
    title: Mapped[str] = mapped_column(Text, default="")  # an extra material's name
    unit: Mapped[str] = mapped_column(String(20), default="")
    extra_qty: Mapped[float | None] = mapped_column(Float)
    # The project's product: only the fields it changes; {} — the catalog's
    product: Mapped[dict[str, Any]] = mapped_column(default=dict)
    reserve: Mapped[float | None] = mapped_column(Float)
    buyer: Mapped[str | None] = mapped_column(String(10))  # studio | client; None — by the tasks
    status: Mapped[str] = mapped_column(String(10), default="needed")
    bought_qty: Mapped[float | None] = mapped_column(Float)
    bought_price: Mapped[float | None] = mapped_column(Numeric(12, 2, asdecimal=False))
    note: Mapped[str] = mapped_column(Text, default="")
    updated_by: Mapped[uuid.UUID | None] = mapped_column(
        ForeignKey("app_user.id", ondelete="SET NULL")
    )
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=now, onupdate=now)
