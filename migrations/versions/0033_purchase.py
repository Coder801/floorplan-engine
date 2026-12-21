"""material purchase

Revision ID: 0033
Revises: 0032
Create Date: 2026-12-21

Decision 2026-12-21 (docs/purchasing.md): studio_product — the product a studio buys for an
estimate material (title, brand, article, link, shop, pack, reserve), the core studio's rows are
the base of the others'; purchase_item — the purchase state of a project's material (its own
product, buyer, status, bought) and the extra materials outside the estimate.
"""

from __future__ import annotations

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision: str = "0033"
down_revision: str | None = "0032"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.create_table(
        "studio_product",
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("studio_id", sa.Uuid(), nullable=False),
        sa.Column("key", sa.String(length=80), nullable=False),
        sa.Column("title", sa.Text(), nullable=False),
        sa.Column("brand", sa.String(length=100), nullable=False),
        sa.Column("article", sa.String(length=100), nullable=False),
        sa.Column("url", sa.Text(), nullable=False),
        sa.Column("shop", sa.String(length=100), nullable=False),
        sa.Column("pack_qty", sa.Integer(), nullable=True),
        sa.Column("pack_label", sa.String(length=40), nullable=False),
        sa.Column("reserve", sa.Float(), nullable=True),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False),
        sa.ForeignKeyConstraint(["studio_id"], ["studio.id"], ondelete="CASCADE"),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint("studio_id", "key", name="uq_studio_product_key"),
    )
    op.create_table(
        "purchase_item",
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("project_id", sa.Uuid(), nullable=False),
        sa.Column("key", sa.String(length=300), nullable=True),
        sa.Column("extra", sa.Boolean(), nullable=False),
        sa.Column("position", sa.Integer(), nullable=False),
        sa.Column("title", sa.Text(), nullable=False),
        sa.Column("unit", sa.String(length=20), nullable=False),
        sa.Column("extra_qty", sa.Float(), nullable=True),
        sa.Column("product", postgresql.JSONB(astext_type=sa.Text()), nullable=False),
        sa.Column("reserve", sa.Float(), nullable=True),
        sa.Column("buyer", sa.String(length=10), nullable=True),
        sa.Column("status", sa.String(length=10), nullable=False),
        sa.Column("bought_qty", sa.Float(), nullable=True),
        sa.Column("bought_price", sa.Numeric(12, 2), nullable=True),
        sa.Column("note", sa.Text(), nullable=False),
        sa.Column("updated_by", sa.Uuid(), nullable=True),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False),
        sa.ForeignKeyConstraint(["project_id"], ["project.id"], ondelete="CASCADE"),
        sa.ForeignKeyConstraint(["updated_by"], ["app_user.id"], ondelete="SET NULL"),
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_index(
        "uq_purchase_item_key",
        "purchase_item",
        ["project_id", "key"],
        unique=True,
        postgresql_where=sa.text("key IS NOT NULL"),
    )


def downgrade() -> None:
    op.drop_index("uq_purchase_item_key", table_name="purchase_item")
    op.drop_table("purchase_item")
    op.drop_table("studio_product")
