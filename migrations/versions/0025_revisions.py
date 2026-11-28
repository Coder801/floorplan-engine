"""project revisions

Revision ID: 0025
Revises: 0024
Create Date: 2026-11-28

Decision 2026-11-28 (docs/database.md, «Редакции»): the viewer's version list shows revisions —
named points the studio fixes on a model version (v1, v2…, an optional label, who and when), not
every model version. Backfill: the earliest model version of every project becomes v1 «После
генерации» (by the system), the label in the language of its room.yaml (uk — «Після генерації»),
at the time of that version. Downgrade drops the table.
"""

from __future__ import annotations

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "0025"
down_revision: str | None = "0024"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.create_table(
        "revision",
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("project_id", sa.Uuid(), nullable=False),
        sa.Column("number", sa.Integer(), nullable=False),
        sa.Column("label", sa.Text(), nullable=False),
        sa.Column("model_version_id", sa.Uuid(), nullable=False),
        sa.Column("author", sa.String(length=20), nullable=False),
        sa.Column("user_id", sa.Uuid(), nullable=True),
        sa.Column("author_label", sa.String(length=200), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.ForeignKeyConstraint(["project_id"], ["project.id"], ondelete="CASCADE"),
        sa.ForeignKeyConstraint(["model_version_id"], ["model_version.id"], ondelete="CASCADE"),
        sa.ForeignKeyConstraint(["user_id"], ["app_user.id"], ondelete="SET NULL"),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint("project_id", "number"),
        sa.UniqueConstraint("model_version_id"),
    )
    # The labels as db/revisions.FIRST_LABEL (a migration does not import the code)
    op.execute(
        """
        INSERT INTO revision
            (id, project_id, number, label, model_version_id, author, user_id, author_label,
             created_at)
        SELECT gen_random_uuid(), mv.project_id, 1,
               CASE WHEN mv.data -> 'room.yaml' ->> 'language' = 'uk'
                    THEN 'Після генерації' ELSE 'После генерации' END,
               mv.id, 'system', NULL, '', mv.created_at
        FROM model_version mv
        WHERE mv.version = (
            SELECT min(m.version) FROM model_version m WHERE m.project_id = mv.project_id
        )
        """
    )


def downgrade() -> None:
    op.drop_table("revision")
