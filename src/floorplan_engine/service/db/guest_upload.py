"""Upload without an account (decision 2026-12-17, docs/my-renovation-launch.md, «Загрузка без
входа»): a person leaves an e-mail and files and gets a project access code (db/access_codes.py,
client_code) — with it they see the status and, once published, the drawing.

Every such project gets a «Мой ремонт» space of its own with no members: the e-mail is not verified,
so it never ties the project to somebody's account — it is only where the letters go
(project.contact_email). The queue, the statuses and the checks of files are db/intake_queue.py.

The page is open to everyone, so uploads are limited: EMAIL_DAILY per e-mail and TOTAL_DAILY over
the site in 24 hours, UPLOAD_MAX_BYTES per upload (the limit per address is in api/uploads.py).
Functions do not commit, like access/.
"""

from __future__ import annotations

from datetime import timedelta

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from floorplan_engine.service.db import access_codes
from floorplan_engine.service.db.access import AccessError, now
from floorplan_engine.service.db.email_codes import normalize_email
from floorplan_engine.service.db.intake_queue import IntakeError, Upload, lang_of, queue_project
from floorplan_engine.service.db.models import Project, Studio

EMAIL_DAILY = 3
TOTAL_DAILY = 50
UPLOAD_MAX_BYTES = 500 * 1024 * 1024
CODE_DAYS = 365  # the code is the only way in: it lives as long as a renovation
SPACE_NAME = "Мой ремонт"
# The code's label: the author of the answers made with it (viewer_threads)
CODE_LABELS = {"ru": "Заказчик", "uk": "Замовник", "en": "Client"}


def check_email(email: str) -> str:
    try:
        return normalize_email(email)
    except AccessError as exc:
        raise IntakeError(f"email: {exc}", 422) from exc


def check_total(files: list[Upload]) -> None:
    if sum(f.size for f in files) > UPLOAD_MAX_BYTES:
        raise IntakeError(
            f"files: все файлы вместе — не больше {UPLOAD_MAX_BYTES // (1024 * 1024)} МБ", 413
        )


def check_limits(session: Session, email: str) -> None:
    """Too many uploads in 24 hours, from this e-mail or over the whole site: 429."""
    recent = select(func.count()).where(
        Project.contact_email.is_not(None), Project.created_at > now() - timedelta(days=1)
    )
    if (session.scalar(recent.where(Project.contact_email == email)) or 0) >= EMAIL_DAILY:
        raise IntakeError(
            f"с этой почты уже загрузили {EMAIL_DAILY} проекта за сутки — попробуйте завтра", 429
        )
    if (session.scalar(recent) or 0) >= TOTAL_DAILY:
        raise IntakeError("сегодня загрузили слишком много проектов — попробуйте завтра", 429)


def create(
    session: Session, email: str, name: str, consent_version: str, lang: str
) -> tuple[Project, str]:
    """A project without an owner in the operator's queue and its code ("XXXX-XXXX")."""
    to = check_email(email)
    check_limits(session, to)
    studio = Studio(name=SPACE_NAME, kind="personal")
    session.add(studio)
    session.flush()
    project = queue_project(session, studio, None, name, consent_version)
    project.contact_email = to
    project.contact_lang = lang_of(lang)
    code = access_codes.issue_code(
        session,
        project,
        label=CODE_LABELS[project.contact_lang],
        days=CODE_DAYS,
        role="client_code",
    )
    return project, code


def live_code(session: Session, project: Project) -> str | None:
    """The client's code for a letter: the newest one that still opens the project."""
    for row in access_codes.list_codes(session, project):
        if row.code and access_codes.is_alive(row) and access_codes.code_role(row) == "client_code":
            return access_codes.format_code(row.code)
    return None
