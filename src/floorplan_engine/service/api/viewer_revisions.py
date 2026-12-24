"""Project revisions in the database viewer (db/revisions.py; docs/service-api.md, «Редакции»): the
version list of the viewer and the build an older revision is opened by.

- GET /revisions (right `view`): v1, v2… with label, who and when, the model version and its build.
- POST /revisions (right `review`): fix the latest model version as the next revision, with an
  optional label; a version without a build with sheets is built first (it is the latest one).
- POST /revisions/{n}/label (right `review`): a new label.
- POST /revisions/{n}/build (right `review`): rebuild the revision's model version with today's
  code — no new model version; for the backfilled v1 or a build in an outdated .epd format.
- The sheets, the estimate and out/ of a revision: the usual GET addresses with ?revision=N
  (shown_build, api/viewer_db.py), read only — every write goes to the latest version.
"""

from __future__ import annotations

from collections.abc import Callable
from datetime import datetime
from typing import Annotated, Any

from fastapi import Body, FastAPI, HTTPException, Request
from sqlalchemy.orm import Session

from floorplan_engine.pipeline import ARTIFACT_FILE, PROJECT_FILE
from floorplan_engine.service import project_store as ps
from floorplan_engine.service.api.auth import Auth
from floorplan_engine.service.api.viewer_common import permitted
from floorplan_engine.service.db import repositories as repo
from floorplan_engine.service.db import revisions as rv
from floorplan_engine.service.db.models import AppUser, Build, Project, Revision
from floorplan_engine.service.objects import ObjectStore


def shown_build(session: Session, project: Project, revision: int | None) -> Build | None:
    """The build the viewer shows: the latest one, or of revision N (?revision=N, read only):
    no such revision — 404; it has no build with sheets — 409, the studio rebuilds it
    (POST …/revisions/N/build)."""
    if revision is None:
        return ps.latest_build(session, project)
    found = rv.by_number(session, project.id, revision)
    if found is None:
        raise HTTPException(404, f"revision: редакции v{revision} нет")
    build = rv.build_of(session, found)
    if build is None:
        raise HTTPException(409, f"revision: у редакции v{revision} нет сборки — пересоберите её")
    return build


def _time(t: datetime | None) -> str | None:
    return t.isoformat() if t is not None else None


def _author(session: Session, revision: Revision) -> dict[str, str]:
    """{kind: system | user | operator, name}: a user by name or e-mail, else the label kept."""
    user = session.get(AppUser, revision.user_id) if revision.user_id is not None else None
    name = (user.name or user.email or "") if user is not None else revision.author_label
    return {"kind": revision.author, "name": name}


def revision_json(
    session: Session, revision: Revision, latest_version: int | None
) -> dict[str, Any]:
    version = rv.version_of(session, revision)
    build = rv.build_of(session, revision)
    names = [f.name for f in build.files] if build is not None else []
    return {
        "number": revision.number,
        "name": rv.name(revision),
        "label": revision.label,
        "created_at": _time(revision.created_at),
        "author": _author(session, revision),
        "version": version.version,
        # The latest model version is this revision: nothing changed since it was fixed
        "current": version.version == latest_version,
        "built": build is not None,
        "built_at": _time(build.created_at) if build is not None else None,
        "artifact": ARTIFACT_FILE in names,
        "dxf": PROJECT_FILE if PROJECT_FILE in names else None,
        "files": ps.shown_files(build),  # delivery files too, made by request
    }


def _number(session: Session, project: Project, number: int) -> Revision:
    found = rv.by_number(session, project.id, number)
    if found is None:
        raise HTTPException(404, f"редакции v{number} нет")
    return found


def install_revision_routes(
    app: FastAPI,
    auth: Auth,
    store: ObjectStore,
    project_of: Callable[[Session, Request, str], Project],
) -> None:
    """GET and POST /revisions, POST /revisions/{n}/label and /build (rights: api/auth.check)."""

    def latest_number(db: Session, project: Project) -> int | None:
        latest = repo.latest_model(db, project.id)
        return latest.version if latest is not None else None

    @app.get("/api/projects/{key}/revisions")
    def listed(request: Request, key: str) -> dict[str, Any]:
        with auth.db() as db:
            project = project_of(db, request, key)
            latest = repo.latest_model(db, project.id)
            number = latest.version if latest is not None else None
            return {
                "revisions": [revision_json(db, r, number) for r in rv.listed(db, project.id)],
                "latest_version": number,
                # The latest model version is a revision already: there is nothing new to fix
                "fixed": latest is not None and rv.of_version(db, latest.id) is not None,
                "can_fix": permitted(request, "review"),
            }

    @app.post("/api/projects/{key}/revisions", status_code=201)
    def fix(request: Request, key: str, data: Annotated[dict[str, Any], Body()]) -> dict[str, Any]:
        """{label?} — the latest model version as the next revision by the caller; 409 — it is a
        revision already, 422 — a wrong label."""
        with auth.db() as db:
            project = project_of(db, request, key)
            who = auth.principal(db, request)
            user = who.user if who is not None else None
            try:
                user_id = user.id if user is not None else None
                revision = ps.fix_revision(db, store, project, "user", user_id, data.get("label"))
            except ps.NoModelError as exc:
                raise HTTPException(409, "у проекта нет модели — фиксировать нечего") from exc
            except rv.AlreadyFixedError as exc:
                raise HTTPException(409, str(exc)) from exc
            except rv.RevisionError as exc:
                raise HTTPException(422, str(exc)) from exc
            return revision_json(db, revision, latest_number(db, project))

    @app.post("/api/projects/{key}/revisions/{number}/label")
    def relabel(
        request: Request, key: str, number: int, data: Annotated[dict[str, Any], Body()]
    ) -> dict[str, Any]:
        """{label} — a new label of revision N ("" — none)."""
        with auth.db() as db:
            project = project_of(db, request, key)
            revision = _number(db, project, number)
            try:
                rv.relabel(db, revision, data.get("label"))
            except rv.RevisionError as exc:
                raise HTTPException(422, str(exc)) from exc
            return revision_json(db, revision, latest_number(db, project))

    @app.post("/api/projects/{key}/revisions/{number}/build")
    def rebuild(request: Request, key: str, number: int) -> dict[str, Any]:
        """Rebuild revision N's model version with today's code and price list: a new build of
        that version, no new model version; the current build of the viewer stays. A build with
        no sheets — 422 with its error."""
        with auth.db() as db:
            project = project_of(db, request, key)
            revision = _number(db, project, number)
            build = ps.build(db, store, project, rv.version_of(db, revision))
            if build.status != "built":
                error = build.report.get("error") if isinstance(build.report, dict) else None
                db.commit()  # the failed build stays in the list of builds, as any other
                raise HTTPException(
                    422, f"сборка v{number} не дала листов: {error or build.status}"
                )
            return revision_json(db, revision, latest_number(db, project))
