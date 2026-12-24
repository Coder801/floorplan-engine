"""thread_message.studio_visible

Revision ID: 0036
Revises: 0035
Create Date: 2026-12-24

Decision 2026-12-24 (docs/assistant-conversation.md): the studio sees only what the client
sent it. The client's talk with the chat assistant in a general thread is kept with
studio_visible = false; a question sent with «Отправить» and a confirmed request are true. Every
message so far was seen by the studio: true.
"""

from __future__ import annotations

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "0036"
down_revision: str | None = "0035"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.add_column(
        "thread_message",
        sa.Column("studio_visible", sa.Boolean(), server_default=sa.text("true"), nullable=False),
    )


def downgrade() -> None:
    op.drop_column("thread_message", "studio_visible")
