"""Project revisions (decision 2026-11-28; docs/database.md, «Редакции»): the short list of named
points in the viewer's version list — v1 after generation, v2 after the client's edits… A model
version appears on every answer, variant and push; a revision is fixed on one of them explicitly
by the studio (API, CLI), except v1: the first model version of a project is v1 by itself
(repositories.add_model_version → fix_first).

A revision is opened read only: the sheets and the estimate of a build of its model version. That
build is kept when old builds go (kept_builds, project_store.prune_builds); a revision without one
(the backfilled v1, a build in an outdated .epd format) is rebuilt by the studio — the same model
version with today's code, no new model version.

Functions take an open Session and do not commit, like repositories.py.
"""

from __future__ import annotations

import uuid

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from floorplan_engine.service.db.models import Build, ModelVersion, Revision

# v1 of the first model version, by the language of its room.yaml (as migration 0025)
FIRST_LABEL = {"ru": "После генерации", "uk": "Після генерації"}
LABEL_MAX = 120
SYSTEM = "system"


class RevisionError(ValueError):
    """The revision cannot be fixed or changed: the message is for the user, in Russian, with the
    field."""


class AlreadyFixedError(RevisionError):
    """The model version is a revision already."""


def name(revision: Revision) -> str:
    return f"v{revision.number}"


def clean_label(label: object) -> str:
    """The label as given: a string up to LABEL_MAX characters, spaces at the ends removed."""
    if label is None:
        return ""
    if not isinstance(label, str):
        raise RevisionError("label: нужна строка")
    label = label.strip()
    if len(label) > LABEL_MAX:
        raise RevisionError(f"label: не длиннее {LABEL_MAX} символов")
    return label


def first_label(version: ModelVersion) -> str:
    room = version.data.get("room.yaml") if isinstance(version.data, dict) else None
    language = room.get("language") if isinstance(room, dict) else None
    return FIRST_LABEL.get(str(language), FIRST_LABEL["ru"])


def listed(session: Session, project_id: uuid.UUID) -> list[Revision]:
    """The revisions of a project, v1 first."""
    return list(
        session.scalars(
            select(Revision).where(Revision.project_id == project_id).order_by(Revision.number)
        )
    )


def by_number(session: Session, project_id: uuid.UUID, number: int) -> Revision | None:
    return session.scalar(
        select(Revision).where(Revision.project_id == project_id, Revision.number == number)
    )


def of_version(session: Session, version_id: uuid.UUID) -> Revision | None:
    return session.scalar(select(Revision).where(Revision.model_version_id == version_id))


def fix(
    session: Session,
    version: ModelVersion,
    author: str,
    user_id: uuid.UUID | None = None,
    author_label: str = "",
    label: object = "",
) -> Revision:
    """Fix a model version as the next revision of its project. A version is one revision at most:
    fixed already — AlreadyFixedError; a wrong label — RevisionError."""
    text = clean_label(label)
    same = of_version(session, version.id)
    if same is not None:
        fixed = f"версия модели {version.version} уже зафиксирована как {name(same)}"
        raise AlreadyFixedError(fixed)
    last = session.scalar(
        select(func.max(Revision.number)).where(Revision.project_id == version.project_id)
    )
    revision = Revision(
        project_id=version.project_id,
        number=(last or 0) + 1,
        label=text,
        model_version_id=version.id,
        author=author,
        user_id=user_id,
        author_label=author_label,
    )
    session.add(revision)
    session.flush()
    return revision


def fix_first(session: Session, version: ModelVersion) -> Revision | None:
    """The first model version of a project is v1 by itself, labelled in the project language;
    a later version, or a project with revisions already, gets none."""
    if version.version != 1 or listed(session, version.project_id):
        return None
    return fix(session, version, SYSTEM, label=first_label(version))


def relabel(session: Session, revision: Revision, label: object) -> Revision:
    revision.label = clean_label(label)
    session.flush()
    return revision


def build_of(session: Session, revision: Revision) -> Build | None:
    """The newest build of the revision's model version that has sheets (status built)."""
    return session.scalar(
        select(Build)
        .where(Build.model_version_id == revision.model_version_id, Build.status == "built")
        .order_by(Build.created_at.desc())
        .limit(1)
    )


def kept_builds(session: Session, project_id: uuid.UUID) -> set[uuid.UUID]:
    """The builds the revisions of a project are opened by: they stay when old builds go."""
    kept = set()
    for revision in listed(session, project_id):
        build = build_of(session, revision)
        if build is not None:
            kept.add(build.id)
    return kept


def version_of(session: Session, revision: Revision) -> ModelVersion:
    version = session.get(ModelVersion, revision.model_version_id)
    assert version is not None  # the foreign key cascades
    return version
