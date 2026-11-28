"""notes on sheets

Revision ID: 0024
Revises: 0023
Create Date: 2026-11-28

Decision 2026-11-28 (docs/notes-mode.md, step 1): a note on a sheet is a question thread without
a question (kind note) with an anchor on an element of the drawing — anchor_key (point:<id> or
wall:<room>.<wall>), anchor_sheet (the page stage), anchor_at (where it was clicked, mm of the
model) — a number in the project, the side of its author (audience) and the model version it was
left on. The threads already there become kind question (the server default). A new state
`applied` — the AI edit is in the model, the drawing not rebuilt yet — is allowed for notes only.
"""

from __future__ import annotations

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision: str = "0024"
down_revision: str | None = "0023"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.add_column(
        "question_thread",
        sa.Column("kind", sa.String(length=10), server_default="question", nullable=False),
    )
    op.add_column("question_thread", sa.Column("number", sa.Integer(), nullable=True))
    op.add_column("question_thread", sa.Column("audience", sa.String(length=12), nullable=True))
    op.add_column("question_thread", sa.Column("anchor_key", sa.String(length=200), nullable=True))
    op.add_column("question_thread", sa.Column("anchor_sheet", sa.String(length=40), nullable=True))
    op.add_column(
        "question_thread",
        sa.Column("anchor_at", postgresql.JSONB(astext_type=sa.Text()), nullable=True),
    )
    op.add_column("question_thread", sa.Column("model_version_id", sa.Uuid(), nullable=True))
    op.create_foreign_key(
        "fk_question_thread_model_version",
        "question_thread",
        "model_version",
        ["model_version_id"],
        ["id"],
        ondelete="SET NULL",
    )
    op.create_index(
        "uq_question_thread_note_number",
        "question_thread",
        ["project_id", "number"],
        unique=True,
        postgresql_where=sa.text("number IS NOT NULL"),
    )
    op.create_check_constraint(
        "question_thread_note_anchor",
        "question_thread",
        "(kind = 'note') = (question_id IS NULL AND anchor_key IS NOT NULL"
        " AND anchor_sheet IS NOT NULL AND anchor_at IS NOT NULL AND number IS NOT NULL"
        " AND audience IS NOT NULL)",
    )
    op.create_check_constraint(
        "question_thread_applied_note", "question_thread", "state <> 'applied' OR kind = 'note'"
    )


def downgrade() -> None:
    # The notes and their messages are lost: they have no question to stay with
    op.execute("DELETE FROM question_thread WHERE kind = 'note'")
    op.drop_constraint("question_thread_applied_note", "question_thread", type_="check")
    op.drop_constraint("question_thread_note_anchor", "question_thread", type_="check")
    op.drop_index("uq_question_thread_note_number", table_name="question_thread")
    op.drop_constraint("fk_question_thread_model_version", "question_thread", type_="foreignkey")
    for column in (
        "model_version_id",
        "anchor_at",
        "anchor_sheet",
        "anchor_key",
        "audience",
        "number",
        "kind",
    ):
        op.drop_column("question_thread", column)
