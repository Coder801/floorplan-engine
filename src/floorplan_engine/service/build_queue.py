"""Background builds of database projects: an edit in the viewer (an answer, the wizard, a reset)
saves its model version in the request and puts the project here; the build of the project's
latest model version (project_store.build, with everything it does after: the code questions,
the applied notes, the draft work plan) runs in a worker thread with a session of its own.

Collapsing: a project is in the queue once. An edit while its build waits changes nothing (the
build takes the latest version when it starts); an edit while it runs marks it for one more build
after this one, of the then latest version: the versions between are skipped. A build of a
version that already has one (another server built it) is skipped too. Builds of one project
across servers wait for each other on the build's advisory lock (project_store.lock).

The state of the queue lives in memory; after a restart recover() puts back the projects whose
latest model version is a user's edit with no build that would change the sheets (stale against
the latest build): one query and a short check per found project. An analyzer version without a
build (the AI's edit by a note waits for the studio's redraw) is not built here.

`workers=0` builds right in submit (tests, one-off scripts); a failed build does not kill the
worker: it is logged and kept as a build with status failed and the error in its report.
"""

from __future__ import annotations

import logging
import threading
import uuid

from sqlalchemy import exists, func, select
from sqlalchemy.orm import Session, sessionmaker

from floorplan_engine.service import project_store as ps
from floorplan_engine.service.db import repositories as repo
from floorplan_engine.service.db.models import Build, ModelVersion, Project
from floorplan_engine.service.objects import ObjectStore
from floorplan_engine.service.tasks import TaskQueue

BUILD_WORKERS = 2  # builds at once on this server: each is a core build of up to a minute
log = logging.getLogger(__name__)


class BuildQueue:
    """The background builds of this server, one entry per project (see the module)."""

    def __init__(
        self, sessions: sessionmaker[Session], store: ObjectStore, workers: int = BUILD_WORKERS
    ) -> None:
        self.sessions = sessions
        self.store = store
        self.background = workers > 0
        self._queue = TaskQueue(self._task, workers)
        self._lock = threading.Lock()
        self._active: set[uuid.UUID] = set()  # waiting or building
        self._running: set[uuid.UUID] = set()
        self._again: set[uuid.UUID] = set()  # edited while building: one more build after

    def submit(self, project_id: uuid.UUID) -> bool:
        """Build the project's latest model version (commit the version first). True — it is
        queued (or already was); False — built right here (workers=0)."""
        with self._lock:
            if project_id in self._active:
                if project_id in self._running:
                    self._again.add(project_id)
                return True
            self._active.add(project_id)
        if not self.background:
            self._task(str(project_id))
            return False
        self._queue.submit(str(project_id))
        return True

    def building(self, project_id: uuid.UUID) -> bool:
        """The project's build waits in the queue or runs on this server."""
        with self._lock:
            return project_id in self._active

    def recover(self) -> list[uuid.UUID]:
        """Queue the projects whose latest model version is a user's edit with no build and
        changes the sheets (project_store.stale against the latest build, or nothing built yet)."""
        with self.sessions() as db:
            found = [pid for pid in unbuilt_edits(db) if _needs_build(db, pid)]
        for pid in found:
            self.submit(pid)
        return found

    def start(self) -> None:
        """Start the workers and put back what a restart left unbuilt."""
        if self.background:
            self._queue.start()
        try:
            self.recover()
        except Exception:
            log.exception("сборки: восстановление очереди")

    def stop(self) -> None:
        self._queue.stop()

    def join(self) -> None:
        """Wait until every queued build is done (tests)."""
        self._queue.join()

    def _task(self, key: str) -> None:
        project_id = uuid.UUID(key)
        while True:
            with self._lock:
                self._running.add(project_id)
                self._again.discard(project_id)
            try:
                self._build(project_id)
            finally:
                with self._lock:
                    again = project_id in self._again
                    self._again.discard(project_id)
                    self._running.discard(project_id)
                    if not again:
                        self._active.discard(project_id)
            if not again:
                return

    def _build(self, project_id: uuid.UUID) -> None:
        """One build of the latest version, unless it has one; an error — a failed build."""
        version_id: uuid.UUID | None = None
        try:
            with self.sessions() as db:
                project = db.get(Project, project_id)
                if project is None:
                    return
                ps.lock(db, project)  # waits for a build of another server
                latest = repo.latest_model(db, project_id)
                if latest is None:
                    return
                version_id = latest.id
                has = db.scalar(select(exists().where(Build.model_version_id == latest.id)))
                if has:
                    return
                ps.build(db, self.store, project, latest)
                db.commit()
        except Exception as exc:
            log.exception("сборка проекта %s", project_id)
            if version_id is not None:
                _failed(self.sessions, version_id, str(exc) or type(exc).__name__)


def _failed(sessions: sessionmaker[Session], version_id: uuid.UUID, error: str) -> None:
    """A build that broke outside the core's checks: kept as failed with its error."""
    try:
        with sessions() as db:
            db.add(Build(model_version_id=version_id, status="failed", report={"error": error}))
            db.commit()
    except Exception:
        log.exception("сборка: не записана ошибка версии %s", version_id)


def unbuilt_edits(session: Session) -> list[uuid.UUID]:
    """Projects whose latest model version is by a user and has no build (one query)."""
    last = (
        select(ModelVersion.project_id, func.max(ModelVersion.version).label("version"))
        .group_by(ModelVersion.project_id)
        .subquery()
    )
    rows = session.scalars(
        select(ModelVersion.project_id)
        .join(
            last,
            (ModelVersion.project_id == last.c.project_id)
            & (ModelVersion.version == last.c.version),
        )
        .where(
            ModelVersion.author == "user",
            ~exists().where(Build.model_version_id == ModelVersion.id),
        )
    )
    return list(rows)


def _needs_build(session: Session, project_id: uuid.UUID) -> bool:
    """The latest version would change the sheets of the latest build (a text answer alone does
    not), or the project has no build yet."""
    project = session.get(Project, project_id)
    latest = repo.latest_model(session, project_id)
    if project is None or latest is None:
        return False
    build = ps.latest_build(session, project)
    if build is None:
        return True
    built_on = session.get(ModelVersion, build.model_version_id)
    report = build.report if isinstance(build.report, dict) else {}
    return built_on is not None and ps.stale(built_on, latest, report)
