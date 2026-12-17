"""Upload of a design project in «Мой ремонт» (decision 2026-12-05, docs/my-renovation-launch.md,
step 2; docs/service-api.md, «Просмотр: загрузка в «Мой ремонт»»). Only with projects in the
database (create_viewer with store).

POST /api/projects                 multipart: name, files (repeated), consent, consent_version, lang
POST /api/projects/{key}/sources   multipart: files — more files to a project waiting for data

The rules are db/intake_queue.py: a client account only (403), the consent is required (422) and
goes into the journal, PDF, JPG and PNG (415), up to 100 МБ per file and 20 files (413, naming the
file), one project per personal space (409). A file is read in chunks from the spooled upload and
streamed into storage, never held in memory whole. The project goes into the operator's queue
(queued), nothing is built. Notices (api/notify.py) are sent after the answer, best effort.
"""

from __future__ import annotations

from collections.abc import Awaitable, Callable
from typing import Annotated, Any

from fastapi import BackgroundTasks, FastAPI, File, Form, HTTPException, Request, UploadFile
from fastapi.responses import JSONResponse, Response
from sqlalchemy.orm import Session

from floorplan_engine.service.api.auth import Auth
from floorplan_engine.service.api.notify import recipient
from floorplan_engine.service.api.viewer_db import revealed, summary
from floorplan_engine.service.db import intake_queue as iq
from floorplan_engine.service.db.models import AppUser, Project
from floorplan_engine.service.objects import ObjectStore

UPLOAD_PATH = "/api/projects"
CONSENT_YES = {"true", "1", "on", "yes"}
# A request body above this is refused before it is read: every file at its limit and the form
BODY_MAX = iq.MAX_FILES * iq.MAX_FILE_BYTES + 1024 * 1024


def _is_upload(request: Request) -> bool:
    path = request.url.path.rstrip("/")
    parts = path.split("/")  # ["", "api", "projects", key, "sources"]
    sources = len(parts) == 5 and parts[2] == "projects" and parts[4] == "sources"
    return request.method == "POST" and (path == UPLOAD_PATH or sources)


def _too_big(request: Request) -> bool:
    try:
        return int(request.headers.get("content-length") or 0) > BODY_MAX
    except ValueError:
        return False


def _user(auth: Auth, db: Session, request: Request) -> AppUser:
    """The logged-in person (Auth.check already refused a caller who is not logged in); an access
    code has no account to own a project."""
    who = auth.principal(db, request)
    if who is None or who.user is None:
        raise HTTPException(403, "загрузка проекта — только в «Моём ремонте»")
    return who.user


def _checked(files: list[UploadFile] | None) -> list[iq.Upload]:
    found = files or []
    iq.check_count(len(found))
    return [iq.check_file(f.filename or "file", f.file) for f in found]


def install_upload_routes(
    app: FastAPI,
    auth: Auth,
    store: ObjectStore,
    project_of: Callable[[Session, Request, str], Project],
) -> None:
    @app.middleware("http")
    async def body_limit(
        request: Request, call_next: Callable[[Request], Awaitable[Response]]
    ) -> Response:
        """An upload declared bigger than every file at its limit is not read at all."""
        if _is_upload(request) and _too_big(request):
            limit = f"{iq.MAX_FILES} файлов по {iq.MAX_FILE_BYTES // (1024 * 1024)} МБ"
            return JSONResponse({"detail": f"загрузка больше {limit}"}, status_code=413)
        return await call_next(request)

    @app.post(UPLOAD_PATH, status_code=201)
    def upload(
        request: Request,
        background: BackgroundTasks,
        name: Annotated[str, Form()] = "",
        consent: Annotated[str, Form()] = "",
        consent_version: Annotated[str, Form()] = "",
        lang: Annotated[str, Form()] = "",
        files: Annotated[list[UploadFile] | None, File()] = None,
    ) -> dict[str, Any]:
        """A new «Мой ремонт» project in the operator's queue; the answer is its card."""
        notifier = auth.notifier
        with auth.db() as db:
            user = _user(auth, db, request)
            try:
                iq.personal_space(db, user)
                if consent.strip().lower() not in CONSENT_YES:
                    raise iq.IntakeError("consent: нужно согласие с условиями загрузки", 422)
                language = lang or request.headers.get("accept-language", "")
                project = iq.create_upload(db, user, name, consent_version, language)
                added = iq.store_files(db, store, project, _checked(files))
            except iq.IntakeError as exc:
                raise HTTPException(exc.status, str(exc)) from exc
            to_operator = notifier.new_project(project, len(added), iq.who_label(user))
            to_user = notifier.for_user("accepted", project, iq.lang_of(user.lang))
            person = recipient(db, user)
            card = summary(db, project, "studio", reveal=False)
        background.add_task(notifier.operator, to_operator)
        background.add_task(notifier.user, person, to_user)
        return card

    @app.post("/api/projects/{key}/sources")
    def add_sources(
        request: Request,
        key: str,
        background: BackgroundTasks,
        files: Annotated[list[UploadFile] | None, File()] = None,
    ) -> dict[str, Any]:
        """More files to a project waiting for data (needs_input): back into the queue."""
        notifier = auth.notifier
        with auth.db() as db:
            project = project_of(db, request, key)
            user = _user(auth, db, request)
            try:
                if project.intake_status != "needs_input":
                    raise iq.IntakeError("файлы добавляют, только когда проект ждёт данных", 409)
                added = iq.add_files(db, store, user, project, _checked(files))
            except iq.IntakeError as exc:
                raise HTTPException(exc.status, str(exc)) from exc
            notice = notifier.files_added(project, len(added), iq.who_label(user))
            role = getattr(request.state, "role", None)
            card = summary(db, project, "studio", revealed(project, role))
        background.add_task(notifier.operator, notice)
        return card
