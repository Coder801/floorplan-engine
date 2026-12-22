"""Deleting personal data (decisions 6 and 11 of docs/my-renovation-launch.md, «Личные данные»):
the admin deletes a project's sources, a person deletes their own account.

- `delete_sources` — the source files of a project from storage and their rows (the cached PDF
  digests go with them by cascade); model versions, builds and the journal stay: the project is
  rebuilt, not parsed again. Journal: `admin_sources_delete` with the file count.
- `delete_account` — the person, after typing their e-mail or phone (`confirm`): their sessions,
  login accounts, «Мой ремонт» with its projects and every file of those under
  `projects/<id>/` (project_store.delete_project), their login codes and Telegram tickets, the
  setup chat (`project.setup_talk`) of the projects where they are the client. A
  firm owner whose firm has other people or projects is refused: that is the admin's work.
  What other rows say about them loses the link by the schema (`ON DELETE SET NULL`: the
  journal, thread messages and answers in other studios' projects, product feedback), and the
  name or address kept next to such a row (`author_label`) is blanked. Journal: `account_delete`,
  with no e-mail or phone in it.

Functions take an open Session and do not commit, like project_store; the storage is changed
before the commit, as in project_store.delete_project.
"""

from __future__ import annotations

from dataclasses import dataclass

from sqlalchemy import ColumnElement, delete, func, or_, select, update
from sqlalchemy.orm import Session

from floorplan_engine.service import project_store as ps
from floorplan_engine.service.db import access as acc
from floorplan_engine.service.db import telegram_login as tg
from floorplan_engine.service.db.models import (
    AppUser,
    EmailCode,
    LoginTicket,
    Membership,
    OAuthAccount,
    Project,
    ProjectMember,
    Source,
    Studio,
)
from floorplan_engine.service.db.models.base import Base
from floorplan_engine.service.objects import ObjectStore, sources_prefix

# What stays in place of the author's name or address on rows that outlive the account
DELETED_LABEL = "аккаунт удалён"
FIRM_BUSY = "Удалите студию в админке или напишите нам"


class ErasureError(acc.AccessError):
    """The deletion is refused: the message for the person (Russian) and the HTTP status."""

    def __init__(self, message: str, status: int = 409) -> None:
        super().__init__(message)
        self.status = status


@dataclass(frozen=True)
class Erased:
    """What an account deletion took: its projects and their source files."""

    projects: int
    files: int


def delete_sources(session: Session, store: ObjectStore, admin: AppUser, project: Project) -> int:
    """The project's source files and rows; returns how many files there were."""
    rows = session.scalars(select(Source).where(Source.project_id == project.id)).all()
    keys = [row.object_key for row in rows]
    session.execute(delete(Source).where(Source.project_id == project.id))  # facts_page: cascade
    session.expire(project, ["sources"])
    audit_payload = {"files": len(keys)}
    acc.audit(session, "admin_sources_delete", user=admin, project=project, payload=audit_payload)
    session.flush()
    for key in keys:  # a key outside sources/ (an older layout) too
        store.delete_prefix(key)
    store.delete_prefix(sources_prefix(project.id))
    return len(keys)


def confirmed(user: AppUser, confirm: str) -> bool:
    """The person typed their own e-mail (any letter case) or phone, as the account has it."""
    typed = confirm.strip()
    if not typed:
        return False
    if user.email and typed.lower() == user.email.lower():
        return True
    return bool(user.phone) and typed == user.phone


def _own_space(session: Session, user: AppUser) -> Studio | None:
    """The workspace the account deletion takes with it: «Мой ремонт», or a firm of one owner
    with no projects; a firm employee leaves theirs (None). A busy firm — ErasureError."""
    space = acc.user_space(session, user)
    if space is None:
        return None
    mine = session.get(Membership, (space.id, user.id))
    if mine is None or mine.role != "owner":
        return None
    if space.kind == "personal":
        return space
    others = session.scalar(
        select(func.count())
        .select_from(Membership)
        .where(Membership.studio_id == space.id, Membership.user_id != user.id)
    )
    projects = session.scalar(
        select(func.count()).select_from(Project).where(Project.studio_id == space.id)
    )
    if others or projects:
        raise ErasureError(FIRM_BUSY, 409)
    return space


def _forget_login(session: Session, user: AppUser) -> None:
    """Login codes by the e-mail and Telegram tickets by the phone or Telegram id: they hold the
    address without a key to the user, so the cascade does not take them."""
    if user.email:
        session.execute(delete(EmailCode).where(func.lower(EmailCode.email) == user.email.lower()))
    telegram_ids = session.scalars(
        select(OAuthAccount.provider_user_id).where(
            OAuthAccount.user_id == user.id, OAuthAccount.provider == tg.PROVIDER
        )
    ).all()
    found: list[ColumnElement[bool]] = [LoginTicket.telegram_user_id.in_(telegram_ids)]
    if user.phone:
        found.append(LoginTicket.phone == user.phone)
    session.execute(delete(LoginTicket).where(or_(*found)))


def _blank_labels(session: Session, user: AppUser) -> None:
    """Rows that outlive the account and keep the author's name or address next to the link
    (`user_id` and `author_label`): the label is replaced, the link goes by SET NULL."""
    for table in Base.metadata.sorted_tables:
        if "user_id" in table.c and "author_label" in table.c:
            session.execute(
                update(table).where(table.c.user_id == user.id).values(author_label=DELETED_LABEL)
            )


def _forget_setup_talk(session: Session, user: AppUser) -> None:
    """The setup chat (project.setup_talk, db/setup_talk.py) of the projects where the person is
    the client: their words, with no link to them to lose — so it goes."""
    clients = select(ProjectMember.project_id).where(
        ProjectMember.user_id == user.id, ProjectMember.role == "client"
    )
    session.execute(update(Project).where(Project.id.in_(clients)).values(setup_talk=None))


def delete_account(session: Session, store: ObjectStore, user: AppUser, confirm: str) -> Erased:
    """Delete the person's account and what is theirs (module docstring). confirm is not their
    e-mail or phone — ErasureError 422; a superuser — 409 (the platform's own accounts go by
    hand); a firm with other people or projects — 409."""
    if not confirmed(user, confirm):
        raise ErasureError("confirm: введите почту или телефон своего аккаунта", 422)
    if user.is_superuser:
        raise ErasureError("аккаунт владельца платформы удаляют вручную", 409)
    space = _own_space(session, user)
    projects = (
        session.scalars(select(Project).where(Project.studio_id == space.id)).all()
        if space is not None
        else []
    )
    files = sum(
        int(session.scalar(select(func.count()).where(Source.project_id == p.id)) or 0)
        for p in projects
    )
    acc.audit(
        session,
        "account_delete",
        payload={
            "user_id": str(user.id),
            "space": space.kind if space is not None else None,
            "projects": len(projects),
            "files": files,
        },
    )
    _forget_login(session, user)
    _blank_labels(session, user)
    _forget_setup_talk(session, user)
    for project in projects:
        ps.delete_project(session, store, project)
    if space is not None:
        session.execute(delete(Studio).where(Studio.id == space.id))  # membership: cascade
    # Sessions, login accounts, memberships: cascade; the journal and messages: SET NULL
    session.execute(delete(AppUser).where(AppUser.id == user.id))
    session.expire_all()
    session.flush()
    return Erased(len(projects), files)
