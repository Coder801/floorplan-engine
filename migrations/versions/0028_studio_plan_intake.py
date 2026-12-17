"""studio plan, project intake status, user language

Revision ID: 0028
Revises: 0027
Create Date: 2026-12-05

Decisions 2026-12-05 (docs/free-plan.md, step 1; docs/my-renovation-launch.md):

- studio.plan — the plan of a workspace, free | pro; every existing studio becomes free (the admin
  sets pro by hand, one by one).
- project.intake_status — where a project uploaded in «Мой ремонт» is in the operator's queue:
  queued → in_progress → ready | needs_input. NULL — the project is not in the intake flow (every
  existing project, every studio project): it behaves exactly as before. intake_reason — why
  needs_input; intake_since — when the project entered its current status.
- app_user.lang — the language of the person's letters and bot messages (ru | uk | en), taken
  from the upload; NULL — Russian.
"""

from __future__ import annotations

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "0028"
down_revision: str | None = "0027"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.add_column(
        "studio", sa.Column("plan", sa.String(length=10), server_default="free", nullable=False)
    )
    op.create_check_constraint("studio_plan", "studio", "plan IN ('free', 'pro')")
    op.add_column("project", sa.Column("intake_status", sa.String(length=20), nullable=True))
    op.add_column("project", sa.Column("intake_reason", sa.Text(), nullable=True))
    op.add_column("project", sa.Column("intake_since", sa.DateTime(timezone=True), nullable=True))
    op.create_check_constraint(
        "project_intake_status",
        "project",
        "intake_status IN ('queued', 'in_progress', 'ready', 'needs_input')",
    )
    op.create_index(
        "ix_project_intake_queue",
        "project",
        ["intake_since"],
        postgresql_where=sa.text("intake_status IN ('queued', 'in_progress', 'needs_input')"),
    )
    op.add_column("app_user", sa.Column("lang", sa.String(length=5), nullable=True))


def downgrade() -> None:
    op.drop_column("app_user", "lang")
    op.drop_index("ix_project_intake_queue", table_name="project")
    op.drop_constraint("project_intake_status", "project", type_="check")
    op.drop_column("project", "intake_since")
    op.drop_column("project", "intake_reason")
    op.drop_column("project", "intake_status")
    op.drop_constraint("studio_plan", "studio", type_="check")
    op.drop_column("studio", "plan")
