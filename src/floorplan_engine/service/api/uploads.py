"""Upload of a design project in «Мой ремонт» (decision 2026-12-05, docs/my-renovation-launch.md,
step 2; docs/service-api.md, «Просмотр: загрузка в «Мой ремонт»»). Only with projects in the
database (create_viewer with store).

POST /api/projects                 multipart: name, files (repeated), consent, consent_version, lang
POST /api/projects/{key}/sources   multipart: files — more files to a project waiting for data
POST /api/intake                   the same form and email, without logging in → an access code

/api/intake (decision 2026-12-17, db/guest_upload.py) is open to everyone: GUEST_TRIES requests per
address in GUEST_WINDOW seconds and a declared size up to GUEST_BODY_MAX, both refused before the
body is read. The answer shows the code and puts it into the session, as POST /api/auth/code does.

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
from floorplan_engine.service.api.auth_config import CodeLimiter, client_ip
from floorplan_engine.service.api.notify import Recipient, recipient
from floorplan_engine.service.api.viewer_db import revealed, summary
from floorplan_engine.service.db import access_codes
from floorplan_engine.service.db import guest_upload as gu
from floorplan_engine.service.db import intake_queue as iq
from floorplan_engine.service.db.models import AppUser, Project
from floorplan_engine.service.objects import ObjectStore

UPLOAD_PATH = "/api/projects"
GUEST_PATH = "/api/intake"
GUEST_TRIES, GUEST_WINDOW = 10, 3600.0
CONSENT_YES = {"true", "1", "on", "yes"}
# A request body above this is refused before it is read: every file at its limit and the form
BODY_MAX = iq.MAX_FILES * iq.MAX_FILE_BYTES + 1024 * 1024
GUEST_BODY_MAX = gu.UPLOAD_MAX_BYTES + 1024 * 1024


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


def _consent(value: str) -> None:
    if value.strip().lower() not in CONSENT_YES:
        raise iq.IntakeError("consent: нужно согласие с условиями загрузки", 422)


def _refuse_guest(request: Request, tries: CodeLimiter) -> Response | None:
    """An upload without an account that is not read at all: too often from one address, of an
    unknown size or over the limit."""
    ip = client_ip(request)
    if tries.blocked(ip):
        detail = "слишком много загрузок подряд — попробуйте через час"
        return JSONResponse({"detail": detail}, status_code=429)
    tries.fail(ip)  # every attempt counts
    length = request.headers.get("content-length", "")
    if not length.isdigit():
        return JSONResponse({"detail": "нужен размер загрузки (Content-Length)"}, status_code=411)
    if int(length) > GUEST_BODY_MAX:
        limit = gu.UPLOAD_MAX_BYTES // (1024 * 1024)
        detail = f"files: все файлы вместе — не больше {limit} МБ"
        return JSONResponse({"detail": detail}, status_code=413)
    return None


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
    """The upload routes; /api/auth/me reports them (Auth.uploads)."""
    auth.uploads = True
    guest_tries = CodeLimiter(GUEST_TRIES, GUEST_WINDOW)

    @app.middleware("http")
    async def body_limit(
        request: Request, call_next: Callable[[Request], Awaitable[Response]]
    ) -> Response:
        """An upload declared bigger than every file at its limit is not read at all."""
        if request.method == "POST" and request.url.path.rstrip("/") == GUEST_PATH:
            refused = _refuse_guest(request, guest_tries)
            if refused is not None:
                return refused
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
                _consent(consent)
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

    @app.post(GUEST_PATH, status_code=201)
    def guest_upload(
        request: Request,
        background: BackgroundTasks,
        email: Annotated[str, Form()] = "",
        name: Annotated[str, Form()] = "",
        consent: Annotated[str, Form()] = "",
        consent_version: Annotated[str, Form()] = "",
        lang: Annotated[str, Form()] = "",
        files: Annotated[list[UploadFile] | None, File()] = None,
    ) -> dict[str, Any]:
        """A project without an account: {project, code, email, mailed}; mailed — the server sends
        letters at all, the letter itself goes after the answer."""
        notifier = auth.notifier
        with auth.db() as db:
            who = auth.principal(db, request)
            if who is not None and who.user is not None:
                raise HTTPException(409, "вы уже вошли — загрузите проект в «Моём ремонте»")
            try:
                _consent(consent)
                checked = _checked(files)
                gu.check_total(checked)
                language = lang or request.headers.get("accept-language", "")
                project, code = gu.create(db, email, name, consent_version, language)
                added = iq.store_files(db, store, project, checked)
            except iq.IntakeError as exc:
                raise HTTPException(exc.status, str(exc)) from exc
            to = Recipient(project.contact_email, None, iq.lang_of(project.contact_lang))
            to_operator = notifier.new_project(project, len(added), f"{to.email} (без входа)")
            to_user = notifier.for_user("accepted", project, to.lang, code=code)
            row = access_codes.use_code(db, code)
            request.session["code"] = str(row.id)
            answer = {
                "project": project.slug,
                "code": code,
                "email": to.email,
                "mailed": notifier.mailer is not None,
            }
        background.add_task(notifier.operator, to_operator)
        background.add_task(notifier.user, to, to_user)
        return answer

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
            who = auth.principal(db, request)
            # By the code of an upload without an account: there is nobody but the contact
            by_code = who is not None and who.by_code
            user = None if by_code else _user(auth, db, request)
            label = f"{project.contact_email or 'по коду'}" if by_code else iq.who_label(user)
            try:
                if project.intake_status != "needs_input":
                    raise iq.IntakeError("файлы добавляют, только когда проект ждёт данных", 409)
                added = iq.add_files(db, store, user, project, _checked(files))
            except iq.IntakeError as exc:
                raise HTTPException(exc.status, str(exc)) from exc
            notice = notifier.files_added(project, len(added), label)
            role = getattr(request.state, "role", None)
            card = summary(db, project, "studio", revealed(project, role))
        background.add_task(notifier.operator, notice)
        return card
