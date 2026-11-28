"""Viewer API from the database (stage B, step B4; docs/database.md, "Переезд проектов из папок в
базу"): the same addresses as the folder viewer (viewer.py), but a project is a database row —
addressed by its id (an old link by name still opens) — its sheets and out/ files come from the
latest build in file storage, the model from the latest version. The sheets, the estimate and the
out/ files of an older revision are read with ?revision=N (db/revisions.py,
api/viewer_revisions.py); writes go to the latest version only.

Writes keep the core as it is: an answer or a wiring variant is applied by the same core
function (save_answer, save_wizard) in a temporary folder with the latest version (intake.yaml and
answers.yaml made from the question tables), the changed files become a new model version by the
user — its answers become answer revisions (db/questions.py) — and the project is rebuilt.
Routes are not edited in the viewer (decision 2026-11-16). The studio price list is the caller's
studio row in price_list (text with comments).

Turned on by create_viewer(..., store=…): login (auth) is required.
"""

from __future__ import annotations

import json
import mimetypes
import tempfile
import zipfile
from collections.abc import Callable
from datetime import UTC, datetime
from io import BytesIO
from pathlib import Path
from typing import Annotated, Any, Literal

from fastapi import Body, FastAPI, HTTPException, Request
from fastapi.responses import FileResponse, HTMLResponse, PlainTextResponse, Response
from sqlalchemy import select
from sqlalchemy.orm import Session

from floorplan_engine.electrical.price_list import PRICES_FILE
from floorplan_engine.epd.artifact import FORMAT_VERSION, MANIFEST
from floorplan_engine.epd.thumbnail import PREVIEW_FILE
from floorplan_engine.model.intake import ANSWERS_FILE, INTAKE_FILE, AnswerNote, Stage
from floorplan_engine.pipeline import (
    ARTIFACT_FILE,
    PROJECT_FILE,
    AnswerSaved,
    price_page,
    review_answer,
    save_answer,
    save_prices,
    save_wizard,
)
from floorplan_engine.service import project_store as ps
from floorplan_engine.service import sync
from floorplan_engine.service.api.auth import Auth
from floorplan_engine.service.api.feedback import install_feedback_routes
from floorplan_engine.service.api.report import result_page, result_pdf, result_xlsx
from floorplan_engine.service.api.viewer_revisions import shown_build
from floorplan_engine.service.api.work import install_work_routes
from floorplan_engine.service.db import access as acc
from floorplan_engine.service.db import notes
from floorplan_engine.service.db import repositories as repo
from floorplan_engine.service.db.models import (
    Build,
    ModelVersion,
    PriceList,
    Project,
    Source,
)
from floorplan_engine.service.db.services import normalize
from floorplan_engine.service.objects import ObjectStore
from floorplan_engine.validation.answers_file import build_digest, with_pending_text
from floorplan_engine.validation.issues import WIRING_FILE, Issue

SOURCE_DIR = ps.SOURCE_DIR


def check_manifest(zf: zipfile.ZipFile) -> dict[str, Any]:
    """The .epd manifest, if this server understands its format version (409 otherwise)."""
    data: dict[str, Any] = json.loads(zf.read(MANIFEST))
    if data.get("version") != FORMAT_VERSION:
        raise HTTPException(
            409, f"версия .epd {data.get('version')}, поддерживается {FORMAT_VERSION}"
        )
    return data


def refused_answer(saved: AnswerSaved) -> HTTPException:
    """422 of a refused answer: errors by field and the answers in the way of them, for the
    question card."""
    return HTTPException(
        422,
        {
            "issues": [
                {"file": i.file, "path": i.path, "message": i.message} for i in saved.issues
            ],
            "blocked_by": [{"id": q.id, "text": q.text} for q in saved.blocked_by],
        },
    )


def answer_note(who: acc.Principal | None) -> AnswerNote:
    """Who answered and when, for the log of answers.yaml: a user by name, a client code by its
    label ("код: Иван"); a guest has no name."""
    user = who.user if who is not None else None
    by = (user.name or user.email) if user is not None else None
    if who is not None and who.by_code:
        by = f"код: {who.code_label}" if who.code_label else "код доступа"
    return AnswerNote(at=datetime.now(UTC).isoformat(timespec="seconds"), by=by)


Outcome = Literal["resolve", "return"]
OUTCOMES: dict[str, Outcome] = {"resolve": "resolve", "return": "return"}


Side = Literal["studio", "client", "installer"]


def side_of(role: str | None) -> Side:
    """Whose questions a project role sees and answers: the client side only the client ones
    (decision 2026-11-11), the installer only theirs (decision 2026-11-28), the rest — all, as
    the studio. Login off (no role) — the studio."""
    if role in acc.CLIENT_SIDE:
        return "client"
    if role in acc.INSTALLER_SIDE:
        return "installer"
    return "studio"


def request_side(request: Request) -> Side:
    return side_of(getattr(request.state, "role", None))


def client_side(request: Request) -> bool:
    """The caller is the client side: sees and answers only the client questions (decision
    2026-11-11). Login off (no role) — the studio."""
    return request_side(request) == "client"


def installer_side(request: Request) -> bool:
    """The caller is the installer: sees and answers only the installer questions."""
    return request_side(request) == "installer"


def sees(side: Side, audience: str | None, stage: str | None) -> bool:
    """A question this side sees: the studio all; the client those asked of them and the panel
    settings (pipeline.for_client), the installer those asked of them (pipeline.for_installer).
    An older build has no audience — its questions are the studio's."""
    if side == "client":
        return audience == "client" or stage == Stage.PANEL.value
    if side == "installer":
        return audience == "installer"
    return True


def shown(
    report: dict[str, Any] | None, answers: dict[str, Any], side: Side
) -> tuple[dict[str, Any] | None, dict[str, Any]]:
    """The report and the answers as the caller sees them: question states after text answers
    saved since the build; the client and installer sides get only their questions and their
    answers."""
    report = with_pending_text(report, answers)
    if report is None or side == "studio":
        return report, answers
    questions = [
        q for q in report.get("questions", []) if sees(side, q.get("audience"), q.get("stage"))
    ]
    ids = {q.get("id") for q in questions}
    return {**report, "questions": questions}, {k: v for k, v in answers.items() if k in ids}


def question_counts(questions: list[dict[str, Any]]) -> dict[str, int]:
    """Cards of the project list: questions without an answer (sent back ones too) and answers
    waiting for the developer."""
    return {
        "open_questions": sum(1 for q in questions if q.get("state") in ("open", "returned")),
        "waiting_answers": sum(1 for q in questions if q.get("state") == "text"),
    }


def review_body(data: dict[str, Any]) -> tuple[str, Outcome, str | None]:
    """{id, outcome: resolve | return, comment?} of POST /answers/review."""
    qid, comment = data.get("id"), data.get("comment")
    outcome = OUTCOMES.get(str(data.get("outcome")))
    if not isinstance(qid, str) or not qid:
        raise HTTPException(422, "id: нужен id вопроса")
    if outcome is None:
        raise HTTPException(422, "outcome: resolve или return")
    if comment is not None and not isinstance(comment, str):
        raise HTTPException(422, "comment: нужна строка")
    return qid, outcome, comment


def answer_body(data: dict[str, Any]) -> tuple[str, Any]:
    """{id, answer} of POST /answers; answer null removes it."""
    qid = data.get("id")
    if not isinstance(qid, str) or not qid:
        raise HTTPException(422, "id: нужен id вопроса")
    return qid, data.get("answer")


def wizard_body(
    data: dict[str, Any], allowed: Callable[[acc.Action], bool]
) -> tuple[dict[str, Any] | None, dict[str, Any]]:
    """{variant?, answers?} of POST /wizard. One call writes both, so each part needs its own
    right: a studio client answers, but does not choose the variant."""
    variant, answers = data.get("variant"), data.get("answers", {})
    if variant is not None and not isinstance(variant, dict):
        raise HTTPException(422, "variant: нужен объект")
    if not isinstance(answers, dict):
        raise HTTPException(422, "answers: нужен объект { id: ответ }")
    if (variant is not None and not allowed("choose_variant")) or (
        answers and not allowed("answer")
    ):
        raise HTTPException(403, "нет права на это действие")
    return variant, answers


def _version_of(session: Session, build: Build | None) -> ModelVersion | None:
    return session.get(ModelVersion, build.model_version_id) if build is not None else None


def _answers_of(version: ModelVersion | None) -> dict[str, Any]:
    answers = version.data.get(ANSWERS_FILE) if version is not None else None
    found = answers.get("answers") if isinstance(answers, dict) else None
    return found if isinstance(found, dict) else {}


def _stale(built_on: ModelVersion, latest: ModelVersion, report: dict[str, Any]) -> bool:
    """The model was changed after the build; a pending text answer alone changes nothing in it."""
    if latest.version <= built_on.version:
        return False
    old, new = repo.model_files(built_on), repo.model_files(latest)
    others = (new | old).keys() - {ANSWERS_FILE}
    if any(old.get(f) != new.get(f) for f in others):
        return True
    return report.get("answers_digest") != build_digest(new.get(ANSWERS_FILE))


def summary(session: Session, project: Project, side: Side = "studio") -> dict[str, Any]:
    """The project card: as the folder viewer's _summary, from the latest build and version;
    side — the counts of the caller's side (only its questions)."""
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
        "stale": built_on is not None and latest is not None and _stale(built_on, latest, report),
        "stages": report.get("stages", []),
        # Enabled services (db/services.py): the viewer hides the sections of the rest
        "services": normalize(project.services),
        **question_counts(questions),
        "preview": build is not None and ps.build_file(session, build, PREVIEW_FILE) is not None,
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
) -> None:
    """What the viewer shows, from the database and file storage."""

    @app.get("/api/projects")
    def projects(request: Request) -> list[dict[str, Any]]:
        with auth.db() as db:
            who = auth.principal(db, request)
            if who is None:
                return []
            rows = db.scalars(acc.visible_projects(db, who).order_by(Project.slug)).all()
            return [summary(db, p, request_side(request)) for p in rows]

    @app.get("/api/projects/{key}")
    def project(key: str, request: Request) -> dict[str, Any]:
        with auth.db() as db:
            p = project_of(db, request, key)
            side = request_side(request)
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
                "report": report,
                "answers": answers,
                "artifact": ARTIFACT_FILE in names,
                "dxf": PROJECT_FILE if PROJECT_FILE in names else None,
                "files": sorted(n for n in names if "/" not in n),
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
                "work": True,  # installation by tasks (api/work.py): only with the database
                # Notes on sheets whose edit waits for the redraw (docs/notes-mode.md), of the
                # caller's side
                "notes_applied": sum(
                    1 for n in notes.applied(db, p.id) if side in ("studio", n.audience)
                ),
                "can": {
                    "choose_variant": allowed(request, "choose_variant"),
                    "answer": allowed(request, "answer"),
                    "note": allowed(request, "note"),
                    "review": allowed(request, "review"),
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
        with auth.db() as db:
            build = shown_build(db, project_of(db, request, key), revision)
            f = ps.build_file(db, build, rel) if build is not None else None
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
) -> None:
    """What the viewer writes: a new model version and a rebuild."""

    def rewrite(
        request: Request,
        key: str,
        apply: Callable[[Path], list[Issue]],
        rebuild: Callable[[], bool] = lambda: True,
    ) -> dict[str, Any]:
        """A change by a core function in the latest version's folder → a new version by the user
        and a rebuild (unless rebuild() says the change does not need one, it is asked after
        apply); errors (with a field path) give 422 and change nothing."""
        with auth.db() as db:
            p = project_of(db, request, key)
            ps.lock(db, p)
            with ps.workdir(db, store, p) as folder:
                issues = apply(folder)
                if issues:
                    raise HTTPException(422, "; ".join(f"{i.path}: {i.message}" for i in issues))
                files = sync.model_files(folder)
            who = auth.principal(db, request)
            user_id = who.user.id if who is not None and who.user is not None else None
            label = answer_note(who).by or ""
            # Answers go into the question tables as revisions by this user (questions.ingest)
            version = repo.add_model_version(db, p.id, files, "user", user_id, label)
            if not rebuild():
                return {"built": False, "notes": []}
            build = ps.build(db, store, p, version)
            notes = [
                f"{i.get('path')}: {i.get('message')}"
                for i in build.report.get("issues", [])
                if i.get("file") == WIRING_FILE
            ]
            return {"built": build.status == "built", "notes": notes}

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
        return {"built": result["built"], "rebuilt": saved.rebuild}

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
        """The setup wizard: {variant?, answers?} → one new model version, one rebuild."""
        variant, items = wizard_body(data, lambda action: allowed(request, action))
        if variant is None and not items:  # no new version for an empty call
            return {"built": False, "rebuilt": False}
        client, installer = client_side(request), installer_side(request)
        return rewrite_answers(
            request,
            key,
            lambda folder, note: save_wizard(
                folder, variant, items, note, client=client, installer=installer
            ),
        )


def _price_routes(app: FastAPI, auth: Auth, market_root: Path) -> None:
    """The studio price page: the studio's price_list row."""

    def studio_prices(db: Session, request: Request) -> str | None:
        studio_id = getattr(request.state, "studio_id", None)
        if studio_id is None:
            return None
        row = db.scalar(select(PriceList).where(PriceList.studio_id == studio_id))
        return row.text if row is not None else None

    def page(text: str | None, editable: bool) -> dict[str, Any]:
        with tempfile.TemporaryDirectory(prefix="shtroba-prices-") as tmp:
            if text:
                (Path(tmp) / PRICES_FILE).write_text(text, "utf-8")
            return {**price_page(Path(tmp), market_root), "editable": editable}

    @app.get("/api/prices")
    def prices(request: Request) -> dict[str, Any]:
        """The price list of the caller's studio next to the shared market spread."""
        with auth.db() as db:
            editable = bool(getattr(request.state, "edit_prices", False))
            has_studio = getattr(request.state, "studio_id", None) is not None
            return page(studio_prices(db, request), editable and has_studio)

    @app.post("/api/prices")
    def save_price_list(
        request: Request, changes: Annotated[dict[str, Any], Body()]
    ) -> dict[str, Any]:
        """Price edits of the caller's studio; projects are not rebuilt."""
        studio_id = getattr(request.state, "studio_id", None)
        if not getattr(request.state, "edit_prices", False) or studio_id is None:
            raise HTTPException(403, "прайс правит только студия")
        with auth.db() as db:
            with tempfile.TemporaryDirectory(prefix="shtroba-prices-") as tmp:
                text = studio_prices(db, request)
                if text:
                    (Path(tmp) / PRICES_FILE).write_text(text, "utf-8")
                issues = save_prices(Path(tmp), changes)
                if issues:
                    raise HTTPException(422, "; ".join(f"{i.path}: {i.message}" for i in issues))
                text = (Path(tmp) / PRICES_FILE).read_text("utf-8")
            sync.put_price_list(db, {"studio_id": studio_id}, text)
            return page(text, True)


def project_finder(auth: Auth) -> Callable[[Session, Request, str], Project]:
    """The project of an address, found as auth.check found it: by id, or by name among the
    projects the caller sees; 404 otherwise."""

    def project_of(db: Session, request: Request, key: str) -> Project:
        project = acc.project_by_key(db, key, auth.principal(db, request))
        if project is None:
            raise HTTPException(404, f"проекта {key} нет")
        return project

    return project_of


def install_db_routes(app: FastAPI, auth: Auth, store: ObjectStore, market_root: Path) -> None:
    """The viewer's project and price routes on the database; market.yaml (the shared market
    sample) stays a file in market_root. The question threads are api/viewer_threads.py
    (create_viewer installs them next to these)."""
    project_of = project_finder(auth)

    def allowed(request: Request, action: acc.Action) -> bool:
        return acc.can(getattr(request.state, "role", None), action)

    _read_routes(app, auth, store, project_of, allowed)
    _edit_routes(app, auth, store, project_of, allowed)
    install_work_routes(app, auth, store, project_of)
    install_feedback_routes(app, auth, store)
    _price_routes(app, auth, market_root)
