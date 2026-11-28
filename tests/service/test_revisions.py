"""Project revisions (service/db/revisions.py): the first model version is v1 by itself in the
project language, the studio fixes later versions as v2, v3… with a label, a version is one
revision at most, the build a revision opens by is the newest one with sheets of its version;
migration 0025 makes v1 of the earliest version of every project."""

from __future__ import annotations

import uuid
from pathlib import Path

import pytest
from sqlalchemy import Engine, text
from sqlalchemy.orm import Session

from floorplan_engine.service.db import repositories as repo
from floorplan_engine.service.db import revisions as rv
from floorplan_engine.service.db.models import Build, ModelVersion, Project
from tests.service import conftest

ROOM = "name: Кв\nlanguage: {lang}\n"


def _project(db: Session, lang: str = "ru") -> tuple[Project, ModelVersion]:
    studio = repo.create_studio(db, "Искра")
    project = repo.create_project(db, studio.id, "Кв")
    version = repo.add_model_version(db, project.id, {"room.yaml": ROOM.format(lang=lang)}, "user")
    return project, version


def _next(db: Session, project: Project, room: str) -> ModelVersion:
    return repo.add_model_version(db, project.id, {"room.yaml": room}, "user")


def test_first_version_is_v1_in_the_project_language(db: Session) -> None:
    project, first = _project(db, "uk")
    [v1] = rv.listed(db, project.id)
    assert (rv.name(v1), v1.label, v1.author, v1.model_version_id) == (
        "v1",
        "Після генерації",
        "system",
        first.id,
    )
    _next(db, project, "name: Кв2\n")  # a later version is no revision by itself
    assert len(rv.listed(db, project.id)) == 1
    ru, _ = _project(db)
    assert rv.listed(db, ru.id)[0].label == "После генерации"


def test_fix_numbers_labels_and_refuses_a_version_twice(db: Session) -> None:
    project, _ = _project(db)
    second = _next(db, project, "name: Кв2\n")
    v2 = rv.fix(db, second, "user", None, "Анна", "  Правки заказчика 28.11 ")
    assert (v2.number, v2.label, v2.author_label) == (2, "Правки заказчика 28.11", "Анна")
    assert rv.by_number(db, project.id, 2) is v2 and rv.of_version(db, second.id) is v2
    with pytest.raises(rv.AlreadyFixedError, match="версия модели 2 уже зафиксирована как v2"):
        rv.fix(db, second, "user")
    third = _next(db, project, "name: Кв3\n")
    with pytest.raises(rv.RevisionError, match="label: не длиннее 120"):
        rv.fix(db, third, "user", label="я" * 121)
    with pytest.raises(rv.RevisionError, match="label: нужна строка"):
        rv.fix(db, third, "user", label=5)
    assert rv.fix(db, third, "operator").number == 3  # no label — none
    assert rv.relabel(db, v2, None).label == ""
    assert [r.number for r in rv.listed(db, project.id)] == [1, 2, 3]
    assert rv.by_number(db, project.id, 9) is None


def test_build_of_is_the_newest_build_with_sheets(db: Session) -> None:
    project, first = _project(db)
    [v1] = rv.listed(db, project.id)
    assert rv.build_of(db, v1) is None and rv.kept_builds(db, project.id) == set()
    built = Build(model_version_id=first.id, status="built", report={})
    db.add(built)
    db.flush()
    db.add(Build(model_version_id=first.id, status="failed", report={}))  # newer, no sheets
    db.flush()
    assert rv.build_of(db, v1) is built and rv.kept_builds(db, project.id) == {built.id}
    assert rv.version_of(db, v1) is first


def test_migration_0025_makes_v1_of_the_earliest_version(pg: Engine, tmp_path: Path) -> None:
    with Session(pg) as db:
        uk, first = _project(db, "uk")
        _next(db, uk, "name: Кв2\n")
        ru, ru_first = _project(db)
        repo.create_project(db, uk.studio_id, "Пусто")
        db.commit()
        expected = {
            uk.id: (1, "Після генерації", first.id, "system"),
            ru.id: (1, "После генерации", ru_first.id, "system"),
        }
    conftest.migrate(pg, "0024", down=True)
    try:
        with pg.connect() as conn:
            assert not conn.scalar(text("SELECT to_regclass('revision') IS NOT NULL"))
    finally:
        conftest.migrate(pg, "head")
    with pg.connect() as conn:
        rows = conn.execute(
            text("SELECT project_id, number, label, model_version_id, author FROM revision")
        ).all()
    found: dict[uuid.UUID, tuple[int, str, uuid.UUID, str]] = {
        r[0]: (r[1], r[2], r[3], r[4]) for r in rows
    }
    assert found == expected  # a project without a model has none
