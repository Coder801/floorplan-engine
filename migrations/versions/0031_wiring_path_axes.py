"""wiring path along the axes

Revision ID: 0031
Revises: 0030
Create Date: 2026-12-18

Decision 2026-12-18 (docs/wiring-variants.md, «по осям» — по умолчанию): all builds run along the
room axes. A project whose latest model version keeps the path chosen as right angles
(variant.yaml `path: right`) gets a new model version, a copy of the latest with `path: axes`, by
the operator; the older versions stay as they were. The rebuild after the release builds it.
Downgrade changes nothing: the version before is still there.
"""

from __future__ import annotations

from collections.abc import Sequence

from alembic import op

revision: str = "0031"
down_revision: str | None = "0030"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.execute(
        """
        INSERT INTO model_version
            (id, project_id, version, room_yaml, electrical_yaml, intake_yaml, answers_yaml,
             wiring_yaml, plumbing_yaml, variant_yaml, furniture_yaml, data, author, user_id,
             created_at)
        SELECT gen_random_uuid(), mv.project_id, mv.version + 1, mv.room_yaml,
               mv.electrical_yaml, mv.intake_yaml, mv.answers_yaml, mv.wiring_yaml,
               mv.plumbing_yaml,
               regexp_replace(mv.variant_yaml, '^path:\\s*right\\s*$', 'path: axes', 'n'),
               mv.furniture_yaml,
               jsonb_set(mv.data, '{variant.yaml,path}', '"axes"'),
               'operator', NULL, now()
        FROM model_version mv
        WHERE mv.version = (
            SELECT max(m.version) FROM model_version m WHERE m.project_id = mv.project_id
        )
          AND mv.data -> 'variant.yaml' ->> 'path' = 'right'
        """
    )


def downgrade() -> None:
    pass
