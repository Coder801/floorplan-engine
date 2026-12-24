"""Viewer API from the database (stage B, step B4; docs/database.md, "Переезд проектов из папок в
базу"): the same addresses as the folder viewer (viewer.py), but a project is a database row —
addressed by its id (an old link by name still opens) — its sheets and out/ files come from the
latest build in file storage, the model from the latest version. The sheets, the estimate and the
out/ files of an older revision are read with ?revision=N (db/revisions.py,
api/viewer_revisions.py); writes go to the latest version only.

Writes keep the core as it is: an answer or a wiring variant is applied by the same core
function (save_answer, save_wizard) in a temporary folder with the latest version (intake.yaml and
answers.yaml made from the question tables), the changed files become a new model version by the
user — its answers become answer revisions (db/questions.py) — and the project goes into the
background build queue (service/build_queue.py): the request answers at once, the card says
`building` until the build of the latest version is done.
Routes are not edited in the viewer. The studio price list is the caller's
studio row in price_list (text with comments).

Turned on by create_viewer(..., store=…): login (auth) is required.
"""

from __future__ import annotations

import mimetypes
import tempfile
import uuid
import zipfile
from collections.abc import Callable
from io import BytesIO
from pathlib import Path
from typing import Annotated, Any

from fastapi import Body, FastAPI, HTTPException, Request
from fastapi.responses import FileResponse, HTMLResponse, PlainTextResponse, Response
from sqlalchemy import select
from sqlalchemy.orm import Session

from floorplan_engine.electrical.price_list import CORE_PRICES_FILE, PRICES_FILE
from floorplan_engine.epd.thumbnail import PREVIEW_FILE
from floorplan_engine.model.intake import ANSWERS_FILE, INTAKE_FILE, AnswerNote
from floorplan_engine.pipeline import (
    ARTIFACT_FILE,
    PROJECT_FILE,
    AnswerSaved,
    price_page,
    reset_setup,
    review_answer,
    save_answer,
    save_prices,
    save_wizard,
)
from floorplan_engine.service import project_store as ps
from floorplan_engine.service import sync
from floorplan_engine.service.api.auth import Auth
from floorplan_engine.service.api.feedback import install_feedback_routes
from floorplan_engine.service.api.purchase import install_purchase_routes
from floorplan_engine.service.api.report import result_page, result_pdf, result_xlsx
from floorplan_engine.service.api.viewer_common import (
    Side,
    answer_body,
    answer_note,
    chat_side,
    check_manifest,
    client_side,
    installer_side,
    permitted,
    question_counts,
    refused_answer,
    request_side,
    reset_right,
    review_body,
    shown,
    wizard_body,
    wizard_talk,
)
from floorplan_engine.service.api.viewer_revisions import shown_build
from floorplan_engine.service.api.viewer_variants import install_db_variant_routes
from floorplan_engine.service.api.work import install_work_routes
from floorplan_engine.service.build_queue import BuildQueue
from floorplan_engine.service.db import access as acc
from floorplan_engine.service.db import intake_queue as iq
from floorplan_engine.service.db import notes, plans
from floorplan_engine.service.db import repositories as repo
from floorplan_engine.service.db.models import Build, ModelVersion, PriceList, Project, Source
from floorplan_engine.service.db.services import WORK, enabled, normalize
from floorplan_engine.service.db.setup_talk import set_setup_talk, setup_talk
from floorplan_engine.service.objects import ObjectStore
from floorplan_engine.validation.issues import Issue

SOURCE_DIR = ps.SOURCE_DIR


def _version_of(session: Session, build: Build | None) -> ModelVersion | None:
    return session.get(ModelVersion, build.model_version_id) if build is not None else None


def _answers_of(version: ModelVersion | None) -> dict[str, Any]:
    answers = version.data.get(ANSWERS_FILE) if version is not None else None
    found = answers.get("answers") if isinstance(answers, dict) else None
    return found if isinstance(found, dict) else {}


def revealed(project: Project, role: str | None) -> bool:
    """The caller sees the project's build and model: it is not waiting in the «Мой ремонт» queue
    (db/intake_queue.py), or the caller is the operator (superuser) or support."""
    return not iq.pending(project) or role in ("superuser", "support")


def _hidden_card(session: Session, project: Project) -> dict[str, Any]:
    """The card of a project waiting in the queue: its name, status and plan, nothing built."""
    return {
        "id": str(project.id),
        "name": project.slug or str(project.id),
        "title": project.name,
        "built": None,
        "stale": False,
        "stages": [],
        "services": normalize(project.services),
        **question_counts([]),
        "preview": False,
        **iq.card(project),
        "plan": plans.plan_of(project.studio),
    }


def summary(
    session: Session, project: Project, side: Side = "studio", reveal: bool = True
) -> dict[str, Any]:
    """The project card: as the folder viewer's _summary, from the latest build and version;
    side — the counts of the caller's side (only its questions). reveal False (a «Мой ремонт»
    project still in the queue, revealed()) — only the name and the intake status."""
    if not reveal:
        return _hidden_card(session, project)
    build = ps.latest_build(session, project)
    latest = repo.latest_model(session, project.id)
    built_on = _version_of(session, build)
    report = build.report if build is not None else {}
    questions = (shown(report, _answers_of(latest), side)[0] or {}).get("questions", [])
    return {
        "id": str(project.id),
        "name": project.slug or str(project.id),
        "title": report.get("project") or project.name,
        "built": build.created_at.timestamp() if build is not None else None,
        # The model was changed after the build: the sheets show the old state
        "stale": built_on is not None and latest is not None and ps.stale(built_on, latest, report),
        "stages": report.get("stages", []),
        # Enabled services (db/services.py): the viewer hides the sections of the rest
        "services": normalize(project.services),
        **question_counts(questions),
        "preview": build is not None and ps.build_file(session, build, PREVIEW_FILE) is not None,
        # «Мой ремонт» queue (db/intake_queue.py): None — not in the flow; and the studio plan
        **iq.card(project),
        "plan": plans.plan_of(project.studio),
    }


def waiting_card(session: Session, project: Project) -> dict[str, Any]:
    """GET /api/projects/{key} of a project waiting in the queue: the card, the person's own
    files, nothing built and no rights to change anything yet."""
    return {
        **_hidden_card(session, project),
        "building": False,
        "report": None,
        "answers": {},
        "artifact": False,
        "dxf": None,
        "files": [],
        "sources": sorted(
            session.scalars(select(Source.file_name).where(Source.project_id == project.id))
        ),
        "parsed": [],
        "model": [],
        "work": False,
        "notes_applied": 0,
        "setup_talk": None,
        "can": {
            "choose_variant": False,
            "answer": False,
            "note": False,
            "review": False,
            "invite": False,
        },
    }


def _stored(store: ObjectStore, key: str) -> bytes:
    """A file of a build; a row in the database with no file is a lost build, not a server error."""
    try:
        return store.get(key)
    except FileNotFoundError as exc:
        raise HTTPException(404, f"файл сборки потерян, нужна пересборка: {key}") from exc


def _file_response(store: ObjectStore, key: str, name: str) -> Response:
    local = store.local_path(key)
    if local is not None:
        return FileResponse(local)
    media = mimetypes.guess_type(name)[0] or "application/octet-stream"
    return Response(_stored(store, key), media_type=media)


def _read_routes(
    app: FastAPI,
    auth: Auth,
    store: ObjectStore,
    project_of: Callable[[Session, Request, str], Project],
    allowed: Callable[[Request, acc.Action], bool],
    builds: BuildQueue,
) -> None:
    """What the viewer shows, from the database and file storage."""

    @app.get("/api/projects")
    def projects(request: Request) -> list[dict[str, Any]]:
        with auth.db() as db:
            who = auth.principal(db, request)
            if who is None:
                return []
            rows = db.scalars(acc.visible_projects(db, who).order_by(Project.slug)).all()
            side = request_side(request)
            return [
                summary(db, p, side, not iq.pending(p) or revealed(p, acc.project_role(db, who, p)))
                for p in rows
            ]

    @app.get("/api/projects/{key}")
    def project(key: str, request: Request) -> dict[str, Any]:
        with auth.db() as db:
            p = project_of(db, request, key)
            side = request_side(request)
            if not revealed(p, getattr(request.state, "role", None)):
                return waiting_card(db, p)
            build = ps.latest_build(db, p)
            version = repo.latest_model(db, p.id)
            data = version.data if version is not None else {}
            names = [f.name for f in build.files] if build is not None else []
            report, answers = shown(
                build.report if build is not None and build.report else None,
                _answers_of(version),
                request_side(request),
            )
            intake = data.get(INTAKE_FILE)
            model = repo.model_files(version) if version is not None else {}
            own_prices = db.scalar(select(PriceList.id).where(PriceList.project_id == p.id))
            return {
                **summary(db, p, request_side(request)),
                # The build of the latest model version waits in the queue or runs
                "building": builds.building(p.id),
                "report": report,
                "answers": answers,
                "artifact": ARTIFACT_FILE in names,
                "dxf": PROJECT_FILE if PROJECT_FILE in names else None,
                "files": ps.shown_files(build),
                "sources": sorted(
                    db.scalars(select(Source.file_name).where(Source.project_id == p.id))
                ),
                "parsed": [
                    {
                        "file": str(s.get("file", "")).removeprefix(f"{SOURCE_DIR}/"),
                        "note": str(s.get("note", "")),
                    }
                    for s in (intake.get("sources") or [] if isinstance(intake, dict) else [])
                    if isinstance(s, dict)
                ],
                "model": [f for f in repo.MODEL_COLUMNS if f in model]
                + ([PRICES_FILE] if own_prices else []),
                # Installation by tasks (api/work.py): only with the database and when the
                # admin has not switched the function off (db/services.py, WORK)
                "work": enabled(p.services, WORK),
                # Notes on sheets whose edit waits for the redraw (docs/notes-mode.md), of the
                # caller's side
                "notes_applied": sum(
                    1 for n in notes.applied(db, p.id) if side in ("studio", n.audience)
                ),
                # Whose screen it is: the client has the chat button (widgets/ChatButton), the owner
                # of «Мой ремонт» too; personal — no studio there: the words say «специалист»
                "side": chat_side(getattr(request.state, "role", None), p),
                "personal": p.studio.kind == "personal",
                # The setup chat of the first visit (db/setup_talk.py): the chat history starts
                # with it; None — none was kept
                "setup_talk": setup_talk(p),
                "can": {
                    "choose_variant": allowed(request, "choose_variant"),
                    "answer": allowed(request, "answer"),
                    "note": allowed(request, "note"),
                    "review": allowed(request, "review"),
                    # Invite a client or an installer: not on the free plan (acc.withheld)
                    "invite": allowed(request, "invite"),
                },
            }

    def artifact(request: Request, key: str, revision: int | None) -> zipfile.ZipFile:
        """The .epd of the latest build or of revision N (read only)."""
        with auth.db() as db:
            p = project_of(db, request, key)
            build = shown_build(db, p, revision)
            f = ps.build_file(db, build, ARTIFACT_FILE) if build is not None else None
            if f is None:
                raise HTTPException(404, f"у проекта нет {ARTIFACT_FILE} — сначала сборка")
            return zipfile.ZipFile(BytesIO(_stored(store, f.object_key)))

    @app.get("/api/projects/{key}/sheets")
    def sheets(request: Request, key: str, revision: int | None = None) -> dict[str, Any]:
        with artifact(request, key, revision) as zf:
            return check_manifest(zf)

    @app.get("/api/projects/{key}/sheets/{index}")
    def sheet(request: Request, key: str, index: int, revision: int | None = None) -> Response:
        with artifact(request, key, revision) as zf:
            pages = check_manifest(zf)["pages"]
            page = next((p for p in pages if p["index"] == index), None)
            if page is None:
                raise HTTPException(404, f"листа {index} нет")
            return Response(zf.read(page["file"]), media_type="application/json")

    @app.get("/api/projects/{key}/result")
    def result(
        request: Request,
        key: str,
        parts: str | None = None,
        orientation: str = "portrait",
        revision: int | None = None,
    ) -> HTMLResponse:
        with artifact(request, key, revision) as zf:
            return result_page(zf, check_manifest(zf), parts, orientation)

    @app.get("/api/projects/{key}/result.pdf")
    def result_as_pdf(
        request: Request,
        key: str,
        parts: str | None = None,
        orientation: str = "portrait",
        revision: int | None = None,
    ) -> Response:
        with artifact(request, key, revision) as zf:
            return result_pdf(zf, check_manifest(zf), parts, orientation)

    @app.get("/api/projects/{key}/result.xlsx")
    def result_as_xlsx(
        request: Request,
        key: str,
        parts: str | None = None,
        stage: str = "wiring",
        revision: int | None = None,
    ) -> Response:
        with artifact(request, key, revision) as zf:
            return result_xlsx(zf, check_manifest(zf), parts, stage)

    @app.get("/api/projects/{key}/out/{rel:path}")
    def out_file(request: Request, key: str, rel: str, revision: int | None = None) -> Response:
        """A file of the build; a delivery file the build left out (rooms.zip, a room DXF, a
        sticker PDF) is made now and kept with the build (project_store.delivery_file)."""
        with auth.db() as db:
            p = project_of(db, request, key)
            build = shown_build(db, p, revision)
            f = ps.build_file(db, build, rel) if build is not None else None
            if f is None and build is not None:
                try:
                    f = ps.delivery_file(db, store, p, build, rel)
                except FileNotFoundError as exc:
                    raise HTTPException(
                        404, f"файл сборки потерян, нужна пересборка: {exc}"
                    ) from exc
            if f is None:
                raise HTTPException(404, f"файла {rel} нет")
            return _file_response(store, f.object_key, rel)

    @app.get("/api/projects/{key}/source/{rel:path}")
    def source_file(request: Request, key: str, rel: str) -> Response:
        with auth.db() as db:
            p = project_of(db, request, key)
            s = db.scalar(select(Source).where(Source.project_id == p.id, Source.file_name == rel))
            if s is None:
                raise HTTPException(404, f"файла {rel} нет")
            return _file_response(store, s.object_key, rel)

    @app.get("/api/projects/{key}/model/{filename}")
    def model(request: Request, key: str, filename: str) -> PlainTextResponse:
        with auth.db() as db:
            p = project_of(db, request, key)
            try:
                files = ps.project_files(db, p)
            except ps.NoModelError:
                files = {}
            if filename not in files:
                raise HTTPException(404, f"файла {filename} нет")
            return PlainTextResponse(files[filename], media_type="text/yaml")


def _edit_routes(
    app: FastAPI,
    auth: Auth,
    store: ObjectStore,
    project_of: Callable[[Session, Request, str], Project],
    allowed: Callable[[Request, acc.Action], bool],
    builds: BuildQueue,
) -> None:
    """What the viewer writes: a new model version and a rebuild in the background."""

    def rewrite(
        request: Request,
        key: str,
        apply: Callable[[Path], list[Issue]],
        rebuild: Callable[[], bool] = lambda: True,
        keep: Callable[[], bool] = lambda: True,
    ) -> dict[str, Any]:
        """A change by a core function in the latest version's folder → a new version by the user
        and a rebuild (unless rebuild() says the change does not need one, it is asked after
        apply); errors (with a field path) give 422 and change nothing. keep() false, asked after
        apply too: nothing changed, no new version. The check and the version are made here, the
        build goes into the queue once the version is committed: queued — built later (the card's
        `building`); a queue without workers (tests) builds at once and says how it went."""
        with auth.db() as db:
            p = project_of(db, request, key)
            ps.edit_lock(db, p)
            with ps.workdir(db, store, p) as folder:
                issues = apply(folder)
                if issues:
                    raise HTTPException(422, "; ".join(f"{i.path}: {i.message}" for i in issues))
                files = sync.model_files(folder)
            if not keep():
                return {"built": False, "notes": []}
            who = auth.principal(db, request)
            user_id = who.user.id if who is not None and who.user is not None else None
            label = answer_note(who).by or ""
            # Answers go into the question tables as revisions by this user (questions.ingest)
            version = repo.add_model_version(db, p.id, files, "user", user_id, label)
            if not rebuild():
                return {"built": False, "notes": []}
            project_id, version_id = p.id, version.id
        if builds.submit(project_id):
            return {"built": False, "notes": [], "queued": True}
        with auth.db() as db:
            build = db.scalar(
                select(Build)
                .where(Build.model_version_id == version_id)
                .order_by(Build.created_at.desc())
                .limit(1)
            )
            return {"built": build is not None and build.status == "built", "notes": []}

    def rewrite_answers(
        request: Request, key: str, save: Callable[[Path, AnswerNote], AnswerSaved]
    ) -> dict[str, Any]:
        """An answers.yaml change by save, noted with who and when: a refused change gives
        refused_answer; a rebuild only if save says the change needs one."""
        with auth.db() as db:
            note = answer_note(auth.principal(db, request))
        saved = AnswerSaved()

        def apply(folder: Path) -> list[Issue]:
            nonlocal saved
            saved = save(folder, note)
            if saved.issues:
                raise refused_answer(saved)
            return []

        result = rewrite(request, key, apply, lambda: saved.rebuild)
        return _rebuilt(result, saved.rebuild)

    @app.post("/api/projects/{key}/answers")
    def answer(
        request: Request, key: str, data: Annotated[dict[str, Any], Body()]
    ) -> dict[str, Any]:
        """One answer: {id, answer} → answers.yaml of a new model version; a rebuild unless the
        answer is text waiting for the analyzer."""
        qid, raw = answer_body(data)
        client, installer = client_side(request), installer_side(request)
        return rewrite_answers(
            request,
            key,
            lambda folder, note: save_answer(
                folder, qid, raw, note, client=client, installer=installer
            ),
        )

    @app.post("/api/projects/{key}/answers/review")
    def review(
        request: Request, key: str, data: Annotated[dict[str, Any], Body()]
    ) -> dict[str, Any]:
        """The developer reviews a client answer: {id, outcome: resolve | return, comment?} →
        answers.yaml of a new model version; a rebuild when it is taken into account."""
        qid, outcome, comment = review_body(data)
        return rewrite_answers(
            request, key, lambda folder, note: review_answer(folder, qid, outcome, comment, note)
        )

    @app.post("/api/projects/{key}/wizard")
    def wizard(
        request: Request, key: str, data: Annotated[dict[str, Any], Body()]
    ) -> dict[str, Any]:
        """The setup wizard: {variant?, answers?, talk?} → one new model version, one rebuild;
        talk — the setup chat, kept on the project once the save went through (db/setup_talk.py:
        no thread, no assistant, no notice)."""
        variant, items = wizard_body(data, lambda action: allowed(request, action))
        talk = wizard_talk(data, lambda action: allowed(request, action))
        if variant is None and not items:  # no new version for an empty call
            result: dict[str, Any] = {"built": False, "rebuilt": False}
        else:
            client, installer = client_side(request), installer_side(request)
            result = rewrite_answers(
                request,
                key,
                lambda folder, note: save_wizard(
                    folder, variant, items, note, client=client, installer=installer
                ),
            )
        if talk is not None:
            with auth.db() as db:
                set_setup_talk(db, project_of(db, request, key), talk)
        return result

    @app.post("/api/projects/{key}/wizard/reset")
    def reset(request: Request, key: str) -> dict[str, Any]:
        """The setup starts over: no chosen variant, panel answers or manual routes → one new model
        version, one rebuild; the state before stays in the older version. Nothing to reset — no
        version."""
        reset_right(lambda action: allowed(request, action))
        saved = AnswerSaved()

        def apply(folder: Path) -> list[Issue]:
            nonlocal saved
            saved = reset_setup(folder)
            if saved.issues:
                raise refused_answer(saved)
            return []

        result = rewrite(request, key, apply, keep=lambda: saved.rebuild)
        return _rebuilt(result, saved.rebuild)


def _rebuilt(result: dict[str, Any], rebuilt: bool) -> dict[str, Any]:
    """{built, rebuilt} of an edit, and queued: true when its build went into the queue."""
    body = {"built": result["built"], "rebuilt": rebuilt}
    if result.get("queued"):
        body["queued"] = True
    return body


def _price_routes(app: FastAPI, auth: Auth, market_root: Path) -> None:
    """The studio price page: the studio's price_list row over the core studio's: a row shows the
    studio's own price and the core one as its base."""

    def list_text(db: Session, studio_id: uuid.UUID) -> str | None:
        row = db.scalar(select(PriceList).where(PriceList.studio_id == studio_id))
        return row.text if row is not None else None

    def page(db: Session, request: Request, editable: bool) -> dict[str, Any]:
        """The caller's studio list over the core one; a caller without a studio (a superuser,
        the guest) sees the core list itself, read only."""
        studio_id: uuid.UUID | None = getattr(request.state, "studio_id", None)
        core = acc.core_studio(db)
        own_id = studio_id if studio_id is not None else (core.id if core else None)
        is_core = core is not None and own_id == core.id
        text = list_text(db, own_id) if own_id is not None else None
        base = list_text(db, core.id) if core is not None and not is_core else None
        with tempfile.TemporaryDirectory(prefix="shtroba-prices-") as tmp:
            if text:
                (Path(tmp) / PRICES_FILE).write_text(text, "utf-8")
            if base:
                (Path(tmp) / CORE_PRICES_FILE).write_text(base, "utf-8")
            built = price_page(
                Path(tmp), market_root, core=is_core, core_name=core.name if core else ""
            )
        return {**built, "editable": editable and studio_id is not None}

    @app.get("/api/prices")
    def prices(request: Request) -> dict[str, Any]:
        """The price list of the caller's studio next to the shared market spread."""
        with auth.db() as db:
            return page(db, request, bool(getattr(request.state, "edit_prices", False)))

    @app.post("/api/prices")
    def save_price_list(
        request: Request, changes: Annotated[dict[str, Any], Body()]
    ) -> dict[str, Any]:
        """Price edits of the caller's studio (its own keys; None — back to the core price);
        projects are not rebuilt."""
        studio_id = getattr(request.state, "studio_id", None)
        if not getattr(request.state, "edit_prices", False) or studio_id is None:
            raise HTTPException(403, "прайс правит только студия")
        with auth.db() as db:
            with tempfile.TemporaryDirectory(prefix="shtroba-prices-") as tmp:
                text = list_text(db, studio_id)
                if text:
                    (Path(tmp) / PRICES_FILE).write_text(text, "utf-8")
                issues = save_prices(Path(tmp), changes)
                if issues:
                    raise HTTPException(422, "; ".join(f"{i.path}: {i.message}" for i in issues))
                text = (Path(tmp) / PRICES_FILE).read_text("utf-8")
            sync.put_price_list(db, {"studio_id": studio_id}, text)
            return page(db, request, True)


def project_finder(auth: Auth) -> Callable[[Session, Request, str], Project]:
    """The project of an address, found as auth.check found it: by id, or by name among the
    projects the caller sees; 404 otherwise."""

    def project_of(db: Session, request: Request, key: str) -> Project:
        project = acc.project_by_key(db, key, auth.principal(db, request))
        if project is None:
            raise HTTPException(404, f"проекта {key} нет")
        return project

    return project_of


def install_db_routes(
    app: FastAPI,
    auth: Auth,
    store: ObjectStore,
    market_root: Path,
    builds: BuildQueue | None = None,
) -> None:
    """The viewer's project and price routes on the database; market.yaml (the shared market
    sample) stays a file in market_root. The question threads are api/viewer_threads.py
    (create_viewer installs them next to these). builds — the background build queue; None —
    one without workers: an edit is built inside its request."""
    project_of = project_finder(auth)
    queue = builds or BuildQueue(auth.sessions, store, workers=0)

    def allowed(request: Request, action: acc.Action) -> bool:
        return permitted(request, action)

    _read_routes(app, auth, store, project_of, allowed, queue)
    _edit_routes(app, auth, store, project_of, allowed, queue)
    install_work_routes(app, auth, store, project_of)
    install_db_variant_routes(app, auth, store, project_of)
    install_purchase_routes(app, auth, project_of)
    install_feedback_routes(app, auth, store)
    _price_routes(app, auth, market_root)
