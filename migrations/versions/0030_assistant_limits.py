"""assistant limits

Revision ID: 0030
Revises: 0027
Create Date: 2026-12-17

Spend limits of the chat assistant (docs/assistant-chat.md, docs/database.md, «Лимиты
ассистента»):

- usage.kind — what a call was for (analyze | check | assistant), thread_id, user_id and
  access_code_id — whose message it answered; indexes for the sums of a day and a month. Rows
  already there are AI checks of accepted answers, the only calls written so far.
- usage.cost_usd keeps six digits: a call of a small model costs less than 0.0001 $.
- studio.assistant_usd, project.assistant_usd — another limit per month set by the admin;
  project.assistant_on — the assistant answers the client by itself; off until the admin
  switches it on for the project (decision 2026-12-17).

0028 and 0029 are taken in develop (studio plan intake, guest upload): when this branch is merged
there, down_revision becomes "0029".
"""

from __future__ import annotations

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "0030"
down_revision: str | None = "0027"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

LINKS = (
    ("thread_id", "question_thread"),
    ("user_id", "app_user"),
    ("access_code_id", "access_code"),
)


def upgrade() -> None:
    op.add_column(
        "usage", sa.Column("kind", sa.String(length=20), nullable=False, server_default="check")
    )
    op.alter_column("usage", "kind", server_default=None)
    for column, table in LINKS:
        op.add_column("usage", sa.Column(column, sa.Uuid(), nullable=True))
        op.create_foreign_key(
            f"fk_usage_{column}", "usage", table, [column], ["id"], ondelete="SET NULL"
        )
    op.alter_column("usage", "cost_usd", type_=sa.Numeric(12, 6), existing_nullable=False)
    op.create_index("ix_usage_kind_created", "usage", ["kind", "created_at"])
    op.create_index("ix_usage_project_created", "usage", ["project_id", "created_at"])
    op.add_column("studio", sa.Column("assistant_usd", sa.Numeric(10, 2), nullable=True))
    op.add_column("project", sa.Column("assistant_usd", sa.Numeric(10, 2), nullable=True))
    op.add_column(
        "project",
        sa.Column("assistant_on", sa.Boolean(), nullable=False, server_default=sa.text("false")),
    )


def downgrade() -> None:
    op.drop_column("project", "assistant_on")
    op.drop_column("project", "assistant_usd")
    op.drop_column("studio", "assistant_usd")
    op.drop_index("ix_usage_project_created", table_name="usage")
    op.drop_index("ix_usage_kind_created", table_name="usage")
    op.alter_column("usage", "cost_usd", type_=sa.Numeric(10, 4), existing_nullable=False)
    for column, _ in LINKS:
        op.drop_constraint(f"fk_usage_{column}", "usage", type_="foreignkey")
        op.drop_column("usage", column)
    op.drop_column("usage", "kind")
