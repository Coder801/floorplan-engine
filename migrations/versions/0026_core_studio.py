"""core studio: its price list is the base of every other one

Revision ID: 0026
Revises: 0025
Create Date: 2026-12-05

Decision 2026-12-05 (docs/database.md, «Главная студия»): one studio is the core one, the
operator's. Its price list is the bottom layer of every other studio's list (a key a studio does
not name comes from it) and the only list of "Мой ремонт". At most one core studio: a partial
unique index. Backfill: the one firm a superuser owns becomes core; if there is not exactly one,
the one studio that owns the viewer root (folder '', kind studio; access.claim_root).
Downgrade drops the column.
"""

from __future__ import annotations

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "0026"
down_revision: str | None = "0025"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.add_column(
        "studio", sa.Column("core", sa.Boolean(), nullable=False, server_default=sa.false())
    )
    op.create_index(
        "uq_studio_one_core",
        "studio",
        ["core"],
        unique=True,
        postgresql_where=sa.text("core"),
    )
    # The firm a superuser owns (the platform owner's "Shtroba"; its folder may be NULL, not the
    # root); none or several — the root studio; still none — `access core --owner` by hand
    owned = (
        "SELECT s.id FROM studio s JOIN membership m ON m.studio_id = s.id "
        "JOIN app_user u ON u.id = m.user_id "
        "WHERE s.kind = 'studio' AND m.role = 'owner' AND u.is_superuser"
    )
    root = "SELECT id FROM studio WHERE folder = '' AND kind = 'studio'"
    op.execute(
        f"UPDATE studio SET core = true WHERE id IN ({owned}) "
        f"AND (SELECT count(*) FROM ({owned}) o) = 1"
    )
    op.execute(
        f"UPDATE studio SET core = true WHERE id IN ({root}) "
        f"AND (SELECT count(*) FROM ({root}) r) = 1 "
        "AND NOT EXISTS (SELECT 1 FROM studio WHERE core)"
    )


def downgrade() -> None:
    op.drop_index("uq_studio_one_core", table_name="studio")
    op.drop_column("studio", "core")
