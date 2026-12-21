"""work plan digests

Revision ID: 0034
Revises: 0033
Create Date: 2026-12-21

Decision 2026-12-21 (docs/work-tasks.md, "Черновик после пересборки"): work_plan.draft_digest —
sha256 of the draft a plan was made from, work_plan.plan_digest — of the plan as made. A new build
remakes a draft plan the studio has not edited (its digest is still the one it was made with) and
marks the other plans not yet approved as outdated. Plans made before stay NULL: whether the
studio edited them is unknown, so they are never remade, only marked.
"""

from __future__ import annotations

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "0034"
down_revision: str | None = "0033"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.add_column("work_plan", sa.Column("draft_digest", sa.String(length=64), nullable=True))
    op.add_column("work_plan", sa.Column("plan_digest", sa.String(length=64), nullable=True))


def downgrade() -> None:
    op.drop_column("work_plan", "plan_digest")
    op.drop_column("work_plan", "draft_digest")
