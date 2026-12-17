"""question object, general threads

Revision ID: 0027
Revises: 0026
Create Date: 2026-12-15

Decision 2026-12-15 (docs/database.md, «Вопросы и ответы», «Общие треды»):

- question.object — the element of the drawing a question is about (point:<id> or
  wall:<room>.<wall>, as a note's anchor), part of its definition like target; empty for the
  questions already there.
- A general thread (question_thread.kind = general): a message to the studio with neither a
  question nor an anchor, from anyone who may leave notes. Who opened it — author_user_id or
  author_code_id; one live (open, checking) general thread per person and project, by two partial
  unique indexes. Like a note, an accepted general thread may become applied.

Downgrade deletes the general threads with their messages (they have no question to stay with)
and drops the columns.
"""

from __future__ import annotations

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "0027"
down_revision: str | None = "0026"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

LIVE_GENERAL = "kind = 'general' AND state IN ('open', 'checking')"


def upgrade() -> None:
    op.add_column("question", sa.Column("object", sa.String(length=200), nullable=True))
    op.add_column("question_thread", sa.Column("author_user_id", sa.Uuid(), nullable=True))
    op.add_column("question_thread", sa.Column("author_code_id", sa.Uuid(), nullable=True))
    op.create_foreign_key(
        "fk_question_thread_author_user",
        "question_thread",
        "app_user",
        ["author_user_id"],
        ["id"],
        ondelete="SET NULL",
    )
    op.create_foreign_key(
        "fk_question_thread_author_code",
        "question_thread",
        "access_code",
        ["author_code_id"],
        ["id"],
        ondelete="SET NULL",
    )
    op.drop_constraint("question_thread_applied_note", "question_thread", type_="check")
    op.create_check_constraint(
        "question_thread_applied_note",
        "question_thread",
        "state <> 'applied' OR kind IN ('note', 'general')",
    )
    op.create_check_constraint(
        "question_thread_general",
        "question_thread",
        "kind <> 'general' OR (question_id IS NULL AND anchor_key IS NULL AND number IS NULL"
        " AND audience IS NOT NULL)",
    )
    for who in ("user", "code"):
        op.create_index(
            f"uq_question_thread_general_{who}",
            "question_thread",
            ["project_id", f"author_{who}_id"],
            unique=True,
            postgresql_where=sa.text(f"{LIVE_GENERAL} AND author_{who}_id IS NOT NULL"),
        )


def downgrade() -> None:
    op.execute("DELETE FROM question_thread WHERE kind = 'general'")
    for who in ("user", "code"):
        op.drop_index(f"uq_question_thread_general_{who}", table_name="question_thread")
    op.drop_constraint("question_thread_general", "question_thread", type_="check")
    op.drop_constraint("question_thread_applied_note", "question_thread", type_="check")
    op.create_check_constraint(
        "question_thread_applied_note", "question_thread", "state <> 'applied' OR kind = 'note'"
    )
    op.drop_constraint("fk_question_thread_author_code", "question_thread", type_="foreignkey")
    op.drop_constraint("fk_question_thread_author_user", "question_thread", type_="foreignkey")
    op.drop_column("question_thread", "author_code_id")
    op.drop_column("question_thread", "author_user_id")
    op.drop_column("question", "object")
