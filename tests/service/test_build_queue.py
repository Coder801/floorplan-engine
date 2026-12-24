"""Background builds (service/build_queue.py): one entry per project, edits during a build collapse
into one more build of the latest version, a failed build is kept and does not stop the worker,
a restart puts unbuilt user edits back. The core build is replaced by a fake one: the queue is
tested, not the build."""

from __future__ import annotations

import threading
import uuid
from pathlib import Path

import pytest
from sqlalchemy import select
from sqlalchemy.orm import Session, sessionmaker

from floorplan_engine.service import project_store as ps
from floorplan_engine.service.build_queue import BuildQueue, unbuilt_edits
from floorplan_engine.service.db import repositories as repo
from floorplan_engine.service.db.models import Build, ModelVersion, Project
from floorplan_engine.service.objects import LocalObjectStore, ObjectStore


class FakeBuild:
    """ps.build that records the versions it builds and can be held until released."""

    def __init__(self) -> None:
        self.built: list[tuple[uuid.UUID, int]] = []
        self.started = threading.Event()
        self.release = threading.Event()
        self.release.set()
        self.error: Exception | None = None

    def __call__(
        self,
        session: Session,
        store: ObjectStore,
        project: Project,
        version: ModelVersion | None = None,
    ) -> Build:
        assert version is not None
        self.built.append((project.id, version.version))
        self.started.set()
        assert self.release.wait(10)
        if self.error is not None:
            raise self.error
        row = Build(model_version_id=version.id, status="built", report={})
        session.add(row)
        session.flush()
        return row


@pytest.fixture
def fake(monkeypatch: pytest.MonkeyPatch) -> FakeBuild:
    found = FakeBuild()
    monkeypatch.setattr(ps, "build", found)
    return found


def _project(sessions: sessionmaker[Session], name: str = "Кв") -> uuid.UUID:
    with sessions() as db:
        project = repo.create_project(db, repo.create_studio(db, f"С {name}").id, name)
        db.commit()
        return project.id


def _edit(
    sessions: sessionmaker[Session], project_id: uuid.UUID, text: str, author: str = "user"
) -> None:
    with sessions() as db:
        repo.add_model_version(db, project_id, {"room.yaml": f"name: {text}\n"}, author)
        db.commit()


def _store(tmp_path: Path) -> LocalObjectStore:
    return LocalObjectStore(tmp_path / "store")


def test_edits_during_a_build_collapse(
    sessions: sessionmaker[Session], fake: FakeBuild, tmp_path: Path
) -> None:
    queue = BuildQueue(sessions, _store(tmp_path), workers=1)
    pid = _project(sessions)
    _edit(sessions, pid, "v1")
    fake.release.clear()
    try:
        assert queue.submit(pid) is True
        assert fake.started.wait(10)
        assert queue.building(pid)
        _edit(sessions, pid, "v2")
        assert queue.submit(pid) is True
        _edit(sessions, pid, "v3")
        assert queue.submit(pid) is True
        fake.release.set()
        queue.join()
    finally:
        fake.release.set()
        queue.stop()
    # v1, then the latest one: v2 is skipped
    assert fake.built == [(pid, 1), (pid, 3)]
    assert not queue.building(pid)


def test_without_workers_it_builds_in_submit(
    sessions: sessionmaker[Session], fake: FakeBuild, tmp_path: Path
) -> None:
    queue = BuildQueue(sessions, _store(tmp_path), workers=0)
    pid = _project(sessions)
    _edit(sessions, pid, "v1")
    assert queue.submit(pid) is False and fake.built == [(pid, 1)]
    assert queue.submit(pid) is False and fake.built == [(pid, 1)]  # built already: skipped
    assert not queue.building(pid)
    assert queue.submit(uuid.uuid4()) is False  # no such project: nothing


def test_a_failed_build_is_kept_and_the_worker_lives(
    sessions: sessionmaker[Session], fake: FakeBuild, tmp_path: Path
) -> None:
    queue = BuildQueue(sessions, _store(tmp_path), workers=1)
    pid = _project(sessions)
    _edit(sessions, pid, "v1")
    fake.error = RuntimeError("сломалось")
    try:
        queue.submit(pid)
        queue.join()
        with sessions() as db:
            [row] = db.scalars(select(Build)).all()
            assert row.status == "failed" and row.report == {"error": "сломалось"}
        fake.error = None
        _edit(sessions, pid, "v2")
        queue.submit(pid)
        queue.join()
    finally:
        queue.stop()
    assert fake.built == [(pid, 1), (pid, 2)]
    assert not queue.building(pid)


def test_recover_queues_unbuilt_user_edits(
    sessions: sessionmaker[Session], fake: FakeBuild, tmp_path: Path
) -> None:
    """After a restart: a user's edit without a build that changes the sheets is built again; an
    analyzer version (a note waiting for the redraw) and a built one are not."""
    edited, fresh, by_ai, built = (_project(sessions, n) for n in ("a", "b", "c", "d"))
    for pid in (edited, by_ai, built):
        _edit(sessions, pid, "v1", "operator")
    queue = BuildQueue(sessions, _store(tmp_path), workers=0)
    for pid in (edited, by_ai, built):
        queue.submit(pid)
    _edit(sessions, edited, "v2")  # the server stopped before its build
    _edit(sessions, fresh, "v1")  # never built
    _edit(sessions, by_ai, "v2", "analyzer")
    with sessions() as db:
        assert set(unbuilt_edits(db)) == {edited, fresh}
    fake.built.clear()
    found = BuildQueue(sessions, _store(tmp_path), workers=0).recover()
    assert set(found) == {edited, fresh}
    assert sorted(fake.built) == sorted([(edited, 2), (fresh, 1)])
