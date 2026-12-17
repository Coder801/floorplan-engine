"""Notes on sheets in the database viewer (docs/notes-mode.md; docs/service-api.md, «Заметки на
листах»): putting a pin and the redraw. A note is then a thread (api/viewer_threads.py: the list
with `?kind=note`, messages, accept, close); the rules of notes are db/notes.py.

- POST /notes (right `note`): the anchor is checked against the .epd of the latest build — the
  drawing the caller clicked on; a key that is not a point or a wall, a panel (off for now) or an
  element the build does not have — 422. A pin on an elevation also gets its place on the plan
  (anchor_at.plan, from the elevation's `face`).
- POST /notes/redraw (right `review`): one build of the latest model version after the response
  (202); the build itself resolves the applied notes (project_store.build → notes.resolve_applied),
  a build that did not come out leaves them applied with a system message. While the AI checks a
  thread of the project — 409: its edit would miss the redraw. GET /notes/redraw — how it goes:
  the run of this server (queued, running, its outcome), else the latest build from the database.

The elements of the latest build (NoteIndex) are read once per build and kept for CACHED_BUILDS
builds: the threads' list uses them too (anchor.present).
"""

from __future__ import annotations

import logging
import threading
import uuid
from collections import OrderedDict
from collections.abc import Callable
from dataclasses import dataclass
from typing import Annotated, Any

from fastapi import BackgroundTasks, Body, FastAPI, HTTPException, Request
from sqlalchemy.orm import Session

from floorplan_engine.pipeline import ARTIFACT_FILE
from floorplan_engine.service import project_store as ps
from floorplan_engine.service.api.auth import Auth
from floorplan_engine.service.api.viewer_common import request_side
from floorplan_engine.service.api.viewer_threads import Caller, body_text, thread_json
from floorplan_engine.service.db import notes as nt
from floorplan_engine.service.db import repositories as repo
from floorplan_engine.service.db.models import ModelVersion, Project
from floorplan_engine.service.objects import ObjectStore

CACHED_BUILDS = 16  # the anchors of so many builds stay in memory: a .epd is megabytes of JSON
# The states of a redraw: queued, running — this server's run is not over; built, insufficient,
# failed — the outcome (of the run or, without one, of the latest build of the latest version);
# idle — no run here and the latest version is not built
RUNNING = ("queued", "running")
log = logging.getLogger(__name__)


class NoteIndex:
    """The elements of a project's latest build (notes.epd_anchors), cached by build."""

    def __init__(self, store: ObjectStore) -> None:
        self.store = store
        self._drawn: OrderedDict[uuid.UUID, nt.Drawn] = OrderedDict()
        self._lock = threading.Lock()

    def latest(self, db: Session, project: Project) -> nt.Drawn | None:
        """None — the project has no build with sheets. A build whose .epd is lost — 404."""
        build = ps.latest_build(db, project)
        f = ps.build_file(db, build, ARTIFACT_FILE) if build is not None else None
        if build is None or f is None:
            return None
        with self._lock:
            found = self._drawn.get(build.id)
        if found is not None:
            return found
        try:
            data = self.store.get(f.object_key)
        except FileNotFoundError as exc:
            raise HTTPException(404, "файл сборки потерян, нужна пересборка") from exc
        found = nt.epd_anchors(data)
        with self._lock:
            self._drawn[build.id] = found
            while len(self._drawn) > CACHED_BUILDS:
                self._drawn.popitem(last=False)
        return found

    def drawn(self, db: Session, project_id: uuid.UUID) -> nt.Drawn | None:
        """viewer_threads.DrawnOf: by the project id."""
        project = db.get(Project, project_id)
        return self.latest(db, project) if project is not None else None


@dataclass
class Run:
    """A redraw of this server: its state, the model version it builds, the build and the error."""

    state: str
    version: int | None
    build: uuid.UUID | None = None
    error: str | None = None


class Redraws:
    """The redraws this server started, the last one per project."""

    def __init__(self) -> None:
        self._runs: dict[uuid.UUID, Run] = {}
        self._lock = threading.Lock()

    def set(self, project_id: uuid.UUID, run: Run) -> None:
        with self._lock:
            self._runs[project_id] = run

    def get(self, project_id: uuid.UUID) -> Run | None:
        with self._lock:
            run = self._runs.get(project_id)
            return Run(run.state, run.version, run.build, run.error) if run else None

    def running(self, project_id: uuid.UUID) -> bool:
        run = self.get(project_id)
        return run is not None and run.state in RUNNING


def redraw(
    auth: Auth, store: ObjectStore, project_id: uuid.UUID, runs: Redraws | None = None
) -> None:
    """Build the project's latest model version for the applied notes (after the 202): a build
    that came out resolves them by itself; one that did not leaves them applied with a system
    message why. runs — where its state is kept for GET /notes/redraw."""
    board = runs or Redraws()
    version = board.get(project_id)
    target = version.version if version is not None else None
    board.set(project_id, Run("running", target))
    with auth.db() as db:
        project = db.get(Project, project_id)
        if project is None:
            board.set(project_id, Run("failed", target, error="проекта больше нет"))
            return
        try:
            build = ps.build(db, store, project)
        except Exception as exc:
            log.exception("перерисовка по заметкам, проект %s", project_id)
            db.rollback()
            error = str(exc) or type(exc).__name__
            nt.redraw_failed(db, project_id, error)
            board.set(project_id, Run("failed", target, error=error))
            return
        built = db.get(ModelVersion, build.model_version_id)
        run = Run(build.status, built.version if built else target, build.id)
        if build.status != "built":
            said = build.report.get("error") if isinstance(build.report, dict) else None
            run.error = str(said or "сборка не дала листов")
            nt.redraw_failed(db, project_id, run.error)
    board.set(project_id, run)  # after the commit: «built» is read with the notes resolved


def _latest(db: Session, project: Project) -> Run:
    """Without a run of this server: the latest build if it is of the latest model version."""
    latest = repo.latest_model(db, project.id)
    build = ps.latest_build(db, project)
    version = latest.version if latest is not None else None
    if latest is None or build is None or build.model_version_id != latest.id:
        return Run("idle", version)
    error = build.report.get("error") if isinstance(build.report, dict) else None
    return Run(build.status, version, build.id, str(error) if error else None)


def install_note_routes(
    app: FastAPI,
    auth: Auth,
    store: ObjectStore,
    project_of: Callable[[Session, Request, str], Project],
    index: NoteIndex | None = None,
) -> None:
    """POST /notes, POST /notes/redraw and GET /notes/redraw; index — shared with the threads'
    list (create_viewer), a new one by default."""
    elements = index or NoteIndex(store)
    runs = Redraws()

    def status(db: Session, request: Request, project: Project, run: Run | None) -> dict[str, Any]:
        run = run or _latest(db, project)
        side = request_side(request)
        return {
            "state": run.state,
            "version": run.version,
            "build": str(run.build) if run.build is not None else None,
            "error": run.error,
            "applied": sum(1 for n in nt.applied(db, project.id) if side in ("studio", n.audience)),
        }

    @app.post("/api/projects/{key}/notes", status_code=201)
    def note(request: Request, key: str, data: Annotated[dict[str, Any], Body()]) -> dict[str, Any]:
        """{anchor_key, anchor_sheet, anchor_at, text} — a new note of the caller with its first
        message (right `note`): anchor_at in mm of the model, {plan: [x, y]} or {wall, x, y}."""
        text = body_text(data.get("text"), "text", required=True)
        try:
            anchor = nt.parse_anchor(
                data.get("anchor_key"), data.get("anchor_sheet"), data.get("anchor_at")
            )
        except nt.AnchorError as exc:
            raise HTTPException(422, str(exc)) from exc
        with auth.db() as db:
            project = project_of(db, request, key)
            caller = Caller(db, auth, request, project)
            drawn = elements.latest(db, project)
            if drawn is None:
                raise HTTPException(
                    422, "anchor_key: у проекта нет листов — заметку ставить не на что"
                )
            try:
                nt.check_anchor(anchor, drawn)
            except nt.AnchorError as exc:
                raise HTTPException(422, str(exc)) from exc
            version = repo.latest_model(db, project.id)
            thread = nt.create(
                db,
                project,
                caller.writer(),
                nt.with_plan(anchor, drawn),
                text,
                version.id if version else None,
            )
            return thread_json(db, thread, None, None, caller, drawn=drawn)

    @app.post("/api/projects/{key}/notes/redraw", status_code=202)
    def redraw_notes(request: Request, key: str, background: BackgroundTasks) -> dict[str, Any]:
        """The studio redraws the drawing for the applied notes (right `review`): one build of
        the latest model version after the response; the body — its state, as GET. 409 — the AI
        is checking a thread of the project, a redraw is under way, or no note waits for it."""
        with auth.db() as db:
            project = project_of(db, request, key)
            if nt.checks_pending(db, project.id):
                raise HTTPException(409, "дождитесь проверки заметок: ИИ ещё правит модель")
            if runs.running(project.id):
                raise HTTPException(409, "чертёж уже перерисовывается")
            if not nt.applied(db, project.id):
                raise HTTPException(409, "правок, которые ждут перерисовки, нет")
            latest = repo.latest_model(db, project.id)
            run = Run("queued", latest.version if latest is not None else None)
            runs.set(project.id, run)
            body = status(db, request, project, run)
            pid = project.id
        background.add_task(redraw, auth, store, pid, runs)
        return body

    @app.get("/api/projects/{key}/notes/redraw")
    def redraw_status(request: Request, key: str) -> dict[str, Any]:
        """How the redraw goes (right `view`): the run of this server, else the latest build of
        the latest model version (`idle` — it is not built)."""
        with auth.db() as db:
            project = project_of(db, request, key)
            return status(db, request, project, runs.get(project.id))
