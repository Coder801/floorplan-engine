"""guest upload: the contact of a project uploaded without an account

Revision ID: 0029
Revises: 0028
Create Date: 2026-12-17

Decision 2026-12-17 (docs/my-renovation-launch.md, «Загрузка без входа»): a person uploads a design
without logging in and gets an access code. project.contact_email — where the letters about the
project go (not verified, gives no access to anything); contact_lang — their language. NULL — the
project has an owner account or is a studio's.
"""

from __future__ import annotations

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "0029"
down_revision: str | None = "0028"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.add_column("project", sa.Column("contact_email", sa.String(length=320), nullable=True))
    op.add_column("project", sa.Column("contact_lang", sa.String(length=5), nullable=True))


def downgrade() -> None:
    op.drop_column("project", "contact_lang")
    op.drop_column("project", "contact_email")
