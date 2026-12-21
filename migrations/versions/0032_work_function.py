"""tasks as a function of the project

Revision ID: 0032
Revises: 0031
Create Date: 2026-12-21

Decision 2026-12-21 (docs/purchasing.md): installation by tasks with the material purchase is a
function of the project, the key `work` of project.services (service/db/services.py). A project
whose services the admin has already saved gets `work` appended, so the tasks it had stay on;
NULL is all services, it needs nothing. Downgrade takes the key out again.
"""

from __future__ import annotations

from collections.abc import Sequence

from alembic import op

revision: str = "0032"
down_revision: str | None = "0031"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.execute(
        """
        UPDATE project SET services = services || '["work"]'::jsonb
        WHERE services IS NOT NULL AND NOT services ? 'work'
        """
    )


def downgrade() -> None:
    op.execute(
        """
        UPDATE project SET services = services - 'work'
        WHERE services IS NOT NULL
        """
    )
