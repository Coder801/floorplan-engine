"""assistant on by default, setup talk

Revision ID: 0035
Revises: 0034
Create Date: 2026-12-22

Decision 2026-12-22 (docs/assistant-chat.md): the chat assistant answers the client by default —
project.assistant_on defaults to true and is switched on for every existing project; the admin
switches it off per project. Downgrade puts the default back and leaves the values.

Decision 2026-12-22 (docs/service-api.md, POST /wizard): project.setup_talk keeps the client's
setup chat of the first visit, [{who, text, at}]; NULL — none was kept.
"""

from __future__ import annotations

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision: str = "0035"
down_revision: str | None = "0034"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.alter_column("project", "assistant_on", server_default=sa.text("true"))
    op.execute("UPDATE project SET assistant_on = true")
    op.add_column(
        "project",
        sa.Column("setup_talk", postgresql.JSONB(astext_type=sa.Text()), nullable=True),
    )


def downgrade() -> None:
    op.drop_column("project", "setup_talk")
    op.alter_column("project", "assistant_on", server_default=sa.text("false"))
