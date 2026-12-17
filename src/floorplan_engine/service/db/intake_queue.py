"""The operator's queue of «Мой ремонт» (decision 2026-12-05, docs/my-renovation-launch.md): a
person uploads a design project, the operator parses it by hand and publishes it.

`project.intake_status`: queued (uploaded, waiting) → in_progress (the operator pulled it) →
ready (published: the person sees the sheets) | needs_input (nothing to parse from: the reason
goes to the person, who adds files → queued again). None — the project is not in the intake flow
(studio projects and everything made before the column): it behaves as always.

Here are the database rules, no network: creating the upload project, storing its files, the
consent in the journal, the status changes and the admin's queue. Letters and bot messages are
api/notify.py. Functions take an open Session and do not commit, like access.py.
"""

from __future__ import annotations

import hashlib
import secrets
from dataclasses import dataclass
from datetime import datetime
from pathlib import Path
from typing import Any, BinaryIO, Literal

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from floorplan_engine.service.db.access import (
    AccessError,
    audit,
    aware,
    client_projects,
    now,
    own_studio,
)
from floorplan_engine.service.db.models import (
    AppUser,
    Build,
    Membership,
    ModelVersion,
    Project,
    Source,
    Studio,
)
from floorplan_engine.service.objects import ObjectStore, safe_name, source_key

IntakeStatus = Literal["queued", "in_progress", "ready", "needs_input"]
STATUSES: tuple[IntakeStatus, ...] = ("queued", "in_progress", "ready", "needs_input")
# Waiting for the operator or the person: the person sees the card, not the sheets
PENDING: tuple[IntakeStatus, ...] = ("queued", "in_progress", "needs_input")
PENDING_CODE = "intake_pending"  # the code of the 409 on the sheets of a pending project

MAX_FILE_BYTES = 100 * 1024 * 1024  # decision 10: design PDFs are heavy
MAX_FILES = 20
# What is accepted (PDF, JPG, PNG) by extension, and the first bytes each kind starts with
FILE_TYPES: dict[str, tuple[str, tuple[bytes, ...]]] = {
    ".pdf": ("pdf", (b"%PDF",)),
    ".jpg": ("image", (b"\xff\xd8\xff",)),
    ".jpeg": ("image", (b"\xff\xd8\xff",)),
    ".png": ("image", (b"\x89PNG\r\n\x1a\n",)),
}
CHUNK = 1024 * 1024
NAME_MAX = 200
CONSENT_VERSION = "2026-12-05"  # the consent text of docs/my-renovation-launch.md
SLUG_PREFIX = "mr-"  # «мой ремонт»: the folder name of `project pull`, no personal data in it
LANGS = ("ru", "uk", "en")
DAY_SECONDS = 24 * 3600


class IntakeError(AccessError):
    """A rule of the intake flow is broken: the message for the person (Russian) and the HTTP
    status."""

    def __init__(self, message: str, status: int = 409) -> None:
        super().__init__(message)
        self.status = status


@dataclass
class Upload:
    """One file of an upload, read from a stream once (checked): its name, kind, size and hash.
    The stream stays open for storing (store_files)."""

    name: str
    kind: str
    size: int
    sha256: str
    stream: BinaryIO


def lang_of(value: str | None) -> str:
    """A language we write letters in; anything else — Russian."""
    short = (value or "").strip().lower()[:2]
    return short if short in LANGS else "ru"


def check_file(name: str, stream: BinaryIO) -> Upload:
    """Read a file once in chunks — its size and sha256 — without holding it in memory: an
    unknown type is 415, over MAX_FILE_BYTES 413, both naming the file. The stream is rewound."""
    clean = safe_name(name or "file")
    kind_magic = FILE_TYPES.get(Path(clean).suffix.lower())
    if kind_magic is None:
        raise IntakeError(f"{clean}: принимаем только PDF, JPG и PNG", 415)
    kind, magic = kind_magic
    digest, size, head = hashlib.sha256(), 0, b""
    while chunk := stream.read(CHUNK):
        if not head:
            head = chunk[:16]
        size += len(chunk)
        if size > MAX_FILE_BYTES:
            raise IntakeError(f"{clean}: больше {MAX_FILE_BYTES // (1024 * 1024)} МБ", 413)
        digest.update(chunk)
    if size == 0:
        raise IntakeError(f"{clean}: пустой файл", 422)
    if not head.startswith(magic):
        raise IntakeError(f"{clean}: это не {Path(clean).suffix.lstrip('.').upper()}", 415)
    stream.seek(0)
    return Upload(clean, kind, size, digest.hexdigest(), stream)


def check_count(count: int) -> None:
    if count == 0:
        raise IntakeError("files: выберите хотя бы один файл", 422)
    if count > MAX_FILES:
        raise IntakeError(f"files: не больше {MAX_FILES} файлов за раз, а их {count}", 413)


def check_name(name: str) -> str:
    clean = " ".join(name.split())
    if not clean:
        raise IntakeError("name: укажите название проекта", 422)
    if len(clean) > NAME_MAX:
        raise IntakeError(f"name: не длиннее {NAME_MAX} символов", 422)
    return clean


def personal_space(session: Session, user: AppUser) -> Studio:
    """The «Мой ремонт» of a client account; another account — 403."""
    studio = own_studio(session, user)
    if user.account_type != "client" or studio is None or studio.kind != "personal":
        raise IntakeError("загрузка проекта — только в «Моём ремонте»", 403)
    return studio


def _new_slug(session: Session) -> str:
    """A slug unique in the whole database: the operator pulls the project by it."""
    while True:
        slug = SLUG_PREFIX + secrets.token_hex(4)
        if session.scalar(select(Project.id).where(Project.slug == slug)) is None:
            return slug


def create_upload(
    session: Session, user: AppUser, name: str, consent_version: str, lang: str
) -> Project:
    """A new project of the person's «Мой ремонт» in the queue (queued), no model and no build;
    the consent goes into the journal (`upload_consent`, the text version and the time). One
    project per personal space: a second one is 409."""
    studio = personal_space(session, user)
    check_name(name)
    if client_projects(session, user) >= 1:
        raise IntakeError("в «Моём ремонте» уже есть проект — один проект на пространство", 409)
    user.lang = lang_of(lang)
    return queue_project(session, studio, user, name, consent_version)


def queue_project(
    session: Session, studio: Studio, user: AppUser | None, name: str, consent_version: str
) -> Project:
    """A project of this space in the queue, with the journal entries; user None — an upload
    without an account (db/guest_upload.py)."""
    project = Project(
        studio_id=studio.id,
        name=check_name(name),
        slug=_new_slug(session),
        intake_status="queued",
        intake_since=now(),
    )
    session.add(project)
    session.flush()
    audit(session, "project_create", user=user, project=project, payload={"upload": True})
    audit(
        session,
        "upload_consent",
        user=user,
        project=project,
        payload={
            "version": consent_version.strip()[:40] or CONSENT_VERSION,
            "at": now().isoformat(),
        },
    )
    return project


def _free_name(taken: set[str], name: str) -> str:
    """The file name inside source/, not taken yet: plan.pdf, plan (2).pdf…"""
    if name not in taken:
        return name
    stem, suffix = Path(name).stem, Path(name).suffix
    n = 2
    while f"{stem} ({n}){suffix}" in taken:
        n += 1
    return f"{stem} ({n}){suffix}"


def store_files(
    session: Session, store: ObjectStore, project: Project, files: list[Upload]
) -> list[Source]:
    """The files into storage (streamed, source_key) and the project's sources; a file already in
    the project (by hash) is not added twice. Returns the new rows."""
    taken = set(session.scalars(select(Source.file_name).where(Source.project_id == project.id)))
    hashes = set(session.scalars(select(Source.sha256).where(Source.project_id == project.id)))
    added: list[Source] = []
    for f in files:
        if f.sha256 in hashes:
            continue
        key = source_key(project.id, f.sha256, f.name)
        store.put_stream(key, f.stream)
        name = _free_name(taken, f.name)
        row = Source(
            project_id=project.id, file_name=name, sha256=f.sha256, kind=f.kind, object_key=key
        )
        session.add(row)
        taken.add(name)
        hashes.add(f.sha256)
        added.append(row)
    session.flush()
    return added


def add_files(
    session: Session,
    store: ObjectStore,
    user: AppUser | None,
    project: Project,
    files: list[Upload],
) -> list[Source]:
    """More files to a project that needs them (needs_input) → back to the queue (queued)."""
    if project.intake_status != "needs_input":
        raise IntakeError("файлы добавляют, только когда проект ждёт данных", 409)
    added = store_files(session, store, project, files)
    if not added:
        raise IntakeError("эти файлы уже загружены — добавьте новые", 409)
    set_status(session, project, "queued", user=user, action="intake_files")
    return added


def set_status(
    session: Session,
    project: Project,
    status: str,
    reason: str | None = None,
    user: AppUser | None = None,
    action: str = "intake_status",
) -> None:
    """Change the intake status (journal: from, to, reason). needs_input needs a reason; ready
    needs a successful build of the latest model version; a project outside the flow is 409."""
    if status not in STATUSES:
        raise IntakeError(f"status: {status!r} — одно из {', '.join(STATUSES)}", 422)
    if project.intake_status is None:
        raise IntakeError("проект не в очереди разбора «Моего ремонта»", 409)
    clean = " ".join((reason or "").split())[:1000] or None
    if status == "needs_input" and clean is None:
        raise IntakeError("reason: напишите, чего не хватает для разбора", 422)
    if status == "ready":
        check_ready(session, project)
    before = project.intake_status
    project.intake_status = status
    project.intake_reason = clean if status == "needs_input" else None
    project.intake_since = now()
    session.flush()
    audit(
        session,
        action,
        user=user,
        project=project,
        payload={"from": before, "to": status, **({"reason": clean} if clean else {})},
    )


def publish(session: Session, project: Project, reason: str | None = None) -> IntakeStatus:
    """`project publish`: ready — the person sees the drawing (needs a successful build of the
    latest version); with a reason — needs_input, the person is asked for more files. Returns the
    new status."""
    status: IntakeStatus = "needs_input" if reason else "ready"
    set_status(session, project, status, reason, action="intake_publish")
    return status


def check_ready(session: Session, project: Project) -> None:
    """The latest model version has a successful build (status built): otherwise the person
    would see nothing or an old drawing."""
    latest = session.scalar(
        select(ModelVersion)
        .where(ModelVersion.project_id == project.id)
        .order_by(ModelVersion.version.desc())
        .limit(1)
    )
    if latest is None:
        raise IntakeError(
            f"у проекта {project.slug} нет модели — сначала разбор и project push", 409
        )
    built = session.scalar(
        select(Build.id).where(Build.model_version_id == latest.id, Build.status == "built")
    )
    if built is None:
        raise IntakeError(
            f"версия {latest.version} проекта {project.slug} не собрана успешно — "
            f"проверьте сборку (project build {project.slug})",
            409,
        )


def mark_pulled(session: Session, project: Project) -> bool:
    """The operator pulled a queued project: in_progress (the person sees «Разбираем»). True if
    the status changed."""
    if project.intake_status != "queued":
        return False
    set_status(session, project, "in_progress", action="intake_pull")
    return True


def pending(project: Project) -> bool:
    """The project waits in the flow: the person sees its card, not its sheets."""
    return project.intake_status in PENDING


def card(project: Project) -> dict[str, Any]:
    """The intake fields of a project card (viewer and admin)."""
    since = project.intake_since
    return {
        "intake_status": project.intake_status,
        "intake_reason": project.intake_reason if project.intake_status == "needs_input" else None,
        "intake_since": aware(since).isoformat() if since is not None else None,
    }


def owner_of(session: Session, project: Project) -> AppUser | None:
    """The person whose «Мой ремонт» holds the project (its owner)."""
    return session.scalar(
        select(AppUser)
        .join(Membership, Membership.user_id == AppUser.id)
        .where(Membership.studio_id == project.studio_id, Membership.role == "owner")
        .order_by(Membership.created_at)
        .limit(1)
    )


def who_label(user: AppUser | None) -> str:
    """Who uploaded, for the operator: the e-mail or the phone."""
    if user is None:
        return "без владельца"
    return user.email or user.phone or user.name or str(user.id)


def _time(t: datetime | None) -> str | None:
    return aware(t).isoformat() if t is not None else None


def queue(session: Session) -> list[dict[str, Any]]:
    """The admin's queue: projects queued, in progress or waiting for data, the oldest first, with
    their files, owner and how long they wait in the current status (over a day — `late`)."""
    rows = session.scalars(
        select(Project)
        .where(Project.intake_status.in_(PENDING))
        .order_by(Project.intake_since.asc().nulls_first(), Project.created_at)
    ).all()
    counts = dict(
        session.execute(
            select(Source.project_id, func.count())
            .where(Source.project_id.in_([p.id for p in rows]))
            .group_by(Source.project_id)
        ).all()
    )
    t = now()
    out = []
    for p in rows:
        owner = owner_of(session, p)
        since = aware(p.intake_since or p.created_at)
        waiting = int((t - since).total_seconds())
        files = session.scalars(
            select(Source).where(Source.project_id == p.id).order_by(Source.created_at)
        ).all()
        out.append(
            {
                "id": str(p.id),
                "name": p.name,
                "slug": p.slug,
                **card(p),
                "created": _time(p.created_at),
                "owner": None
                if owner is None
                else {
                    "id": str(owner.id),
                    "email": owner.email,
                    "phone": owner.phone,
                    "lang": lang_of(owner.lang),
                },
                # Uploaded without an account (db/guest_upload.py): no owner, only where to write
                "contact_email": p.contact_email,
                "files": [{"name": s.file_name, "kind": s.kind} for s in files],
                "file_count": int(counts.get(p.id, 0)),
                "waiting_seconds": waiting,
                "late": waiting > DAY_SECONDS,
                "pull": f"uv run floorplan-engine project pull {p.slug}",
            }
        )
    return out
