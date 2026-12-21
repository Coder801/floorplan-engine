"""Roles and rights: who sees which project and what they may do (`project_role`, `CAN`),
the caller (`Principal`), visible projects, projects by name or id; time and token
helpers shared by the access modules."""

from __future__ import annotations

import hashlib
import secrets
import uuid
from collections.abc import Collection
from dataclasses import dataclass
from datetime import UTC, datetime
from typing import Literal

from sqlalchemy import ColumnElement, Select, false, or_, select
from sqlalchemy.orm import Session

from floorplan_engine.service.db.models import (
    AppUser,
    Membership,
    Project,
    ProjectMember,
    Studio,
    SupportGrant,
)

AccountType = Literal["client", "pro"]
# Project role: from the studio (owner, designer, installer), from the project (client, installer),
# support via support_grant, superuser, debug guest (visitor), login by an access code to one
# project (db/access_codes.py): a view code (viewer) or a client code (client_code) — the client
# sets the flat up without an account: answers and the variant, nothing else
Role = Literal[
    "owner",
    "designer",
    "installer",
    "client",
    "support",
    "superuser",
    "visitor",
    "viewer",
    "client_code",
]
CodeRole = Literal["viewer", "client_code"]
CODE_ROLES: tuple[CodeRole, ...] = ("viewer", "client_code")
Action = Literal[
    "view",
    "answer",
    "note",
    "review",
    "choose_variant",
    "invite",
    "manage",
    "work_do",
    "work_accept",
    "work_manage",
    "purchase_manage",
    "purchase_mark",
    "purchase_site",
]

CAN: dict[Action, frozenset[str]] = {
    "view": frozenset(
        {
            "owner",
            "designer",
            "installer",
            "client",
            "support",
            "superuser",
            "visitor",
            "viewer",
            "client_code",
        }
    ),
    # Answer a question or write in its thread: the studio all of them, the client side the
    # client ones, the installer (since 2026-11-28) only the ones asked of them
    # (pipeline.for_client, for_installer; docs/question-threads.md, «Права и видимость»)
    "answer": frozenset({"owner", "designer", "installer", "client", "client_code", "superuser"}),
    # A note on a sheet: put a pin and write in a note's thread (docs/notes-mode.md, decision
    # 2026-11-28): everyone working on the project, a client code too; whose notes — by the side
    # (db/notes.side_of). A view code only views
    "note": frozenset({"owner", "designer", "installer", "client", "client_code", "superuser"}),
    # Accept a thread message as the answer or close the thread (decision 2026-11-28), and the
    # older review of a client answer (decision 2026-11-11): the studio that leads the project
    "review": frozenset({"owner", "designer", "superuser"}),
    # Wiring variant and the setup wizard (docs/wiring-variants.md): the studio, the owner of
    # "Мой ремонт" and, since 2026-11-11, a studio client — it is their flat, by invite or by a
    # client code (client_code). A view code (viewer) only views. Routes are not edited by
    # anyone in the viewer (decision 2026-11-16): the build computes them
    "choose_variant": frozenset(
        {"owner", "designer", "installer", "client", "client_code", "support", "superuser"}
    ),
    "invite": frozenset({"owner", "designer", "client", "superuser"}),
    # Service API (api/app.py): model upload, starting analysis, project deletion. Not a limit on
    # tokens: anyone can own a studio (docs/status.md, "Техдолг")
    "manage": frozenset({"owner", "designer", "superuser"}),
    # Installation by tasks (docs/work-tasks.md): the installer takes a task, hands it in with
    # photos and the fact; the client approves the plan, accepts or returns a task; the studio
    # makes the plan, prices, assigns and records payments. A view code only views
    "work_do": frozenset({"owner", "designer", "installer", "superuser"}),
    "work_accept": frozenset({"owner", "designer", "client", "client_code", "superuser"}),
    "work_manage": frozenset({"owner", "designer", "superuser"}),
    # Material purchase (docs/purchasing.md, decision 2026-12-21): the studio keeps the whole
    # list; the client marks what they buy (rows with buyer client) and adds their own extras;
    # the installer confirms what is on site. A view code only views
    "purchase_manage": frozenset({"owner", "designer", "superuser"}),
    "purchase_mark": frozenset({"client", "client_code"}),
    "purchase_site": frozenset({"installer"}),
}
STUDIO_ROLES = frozenset({"owner", "designer", "installer"})
# The client side (decision 2026-11-11): sees and answers only the questions asked of the client
# and the panel settings (pipeline.answers.for_client), never the studio's questions
CLIENT_SIDE = frozenset({"client", "client_code", "viewer"})
# The installer side (decision 2026-11-28): sees and answers only the questions asked of the
# installer (pipeline.answers.for_installer)
INSTALLER_SIDE = frozenset({"installer"})
PROJECT_ROLES = frozenset({"client", "installer"})
# Who opens and edits the studio price list (decision 2026-11-28): the owner and the designer of a
# studio account; an installer of the studio does not
PRICE_ROLES = frozenset({"owner", "designer"})

SESSION_DAYS = 30
INVITE_DAYS = 7
SUPPORT_HOURS = 72
# Terms a studio gives project access and access codes for (decision 2026-11-28, "Команда и
# доступ", db/studio_access.py); a project member may also have no term
ACCESS_DAYS = (7, 30, 90)


class AccessError(ValueError):
    """The action cannot be performed: the message is for the user, in Russian."""


def now() -> datetime:
    return datetime.now(UTC)


def aware(t: datetime) -> datetime:
    """SQLite returns time without a zone: treat it as UTC."""
    return t if t.tzinfo is not None else t.replace(tzinfo=UTC)


def token_hash(token: str) -> str:
    return hashlib.sha256(token.encode()).hexdigest()


def new_token() -> str:
    return secrets.token_urlsafe(32)


@dataclass(frozen=True)
class Principal:
    """Who makes the request: a database user, someone logged in by an access code (user is None,
    code_project is the code's project) or a debug guest (neither)."""

    user: AppUser | None
    code_project: uuid.UUID | None = None
    code_role: CodeRole = "viewer"  # what the code allows (access_codes.issue_code)
    code_label: str = ""  # whom the code was given to: the author of answers made with it
    code_id: uuid.UUID | None = None  # the code row: the author of product feedback

    @property
    def visitor(self) -> bool:
        return self.user is None and self.code_project is None

    @property
    def by_code(self) -> bool:
        return self.user is None and self.code_project is not None


VISITOR = Principal(None)


def can(role: str | None, action: Action) -> bool:
    return role is not None and role in CAN[action]


def personal_owner(role: str | None, project: Project | None) -> bool:
    """The person of a «Мой ремонт» project: they own its space, but there is no studio in it, so
    in the chat, the threads and the notes they are the client and the operator is the studio
    (decision 2026-12-17). What they see and may do is still the owner's."""
    return role in ("owner", "designer") and (
        project is not None and project.studio.kind == "personal"
    )


def withheld(role: str | None, project: Project | None) -> frozenset[Action]:
    """Rights the role has by CAN but not in this project's workspace (decisions 2026-12-05,
    docs/my-renovation-launch.md, 7 and 8): in «Мой ремонт» (`studio.kind = personal`) the
    operator accepts answers and closes threads, so `review` — the superuser's only; a workspace
    on the free plan invites nobody, so `invite` — the superuser's only. The plan is read as
    plans.plan_of does (anything but pro is free). A superuser, a folder without a row: nothing."""
    if role == "superuser" or project is None:
        return frozenset()
    studio = project.studio
    out: set[Action] = set()
    if studio.kind == "personal":
        out.add("review")
    if studio.plan != "pro":
        out.add("invite")
    return frozenset(out)


def allowed(role: str | None, action: Action, project: Project | None) -> bool:
    """`can` in a project: the role's right, unless the project's workspace withholds it."""
    return can(role, action) and action not in withheld(role, project)


# --- Project role ----------------------------------------------------------------------


def project_role(session: Session, who: Principal, project: Project | None) -> Role | None:
    """Project role, or None if the project is not visible. A debug guest sees everything (read
    only),
    a superuser everything; someone logged in by code only the code's project, with the code's
    role (viewer reads, client_code also answers and chooses the variant);
    everyone else by studio, project membership or support access. A project outside the
    database (a folder without a row) is visible only to a guest and a superuser."""
    if who.by_code:
        return who.code_role if project is not None and project.id == who.code_project else None
    if who.user is None:
        return "visitor"
    user = who.user
    if not user.is_active:
        return None
    if user.is_superuser:
        return "superuser"
    if project is None:
        return None
    studio_role = _studio_role(session, user, project.studio_id)
    if studio_role is not None:
        return studio_role
    member_role = session.scalar(
        select(ProjectMember.role).where(
            ProjectMember.project_id == project.id,
            ProjectMember.user_id == user.id,
            member_alive(),
        )
    )
    if member_role in PROJECT_ROLES:
        return member_role  # type: ignore[return-value]
    if _active_grant(session, project.id, user.id) is not None:
        return "support"
    return None


def member_alive() -> ColumnElement[bool]:
    """A project member whose access term has not run out (project_member.expires_at, NULL — no
    term): an expired member no longer sees the project, but the row stays until the studio
    removes it or extends the term."""
    return or_(ProjectMember.expires_at.is_(None), ProjectMember.expires_at > now())


def _studio_role(session: Session, user: AppUser, studio_id: uuid.UUID) -> Role | None:
    role = session.scalar(
        select(Membership.role).where(
            Membership.studio_id == studio_id, Membership.user_id == user.id
        )
    )
    return role if role in STUDIO_ROLES else None  # type: ignore[return-value]


def _active_grant(
    session: Session, project_id: uuid.UUID, user_id: uuid.UUID
) -> SupportGrant | None:
    grants = session.scalars(
        select(SupportGrant).where(
            SupportGrant.project_id == project_id,
            SupportGrant.user_id == user_id,
            SupportGrant.revoked_at.is_(None),
        )
    ).all()
    t = now()
    return next((g for g in grants if aware(g.expires_at) > t), None)


def visible_projects(session: Session, who: Principal) -> Select[Project]:
    """Projects the caller sees — one query by the keys, the same rule as project_role: a guest
    and a superuser see all, someone logged in by code the code's project; everyone else the
    projects of their workspace (membership → project.studio_id), the projects they are
    members of (project_member) and those under an active support grant."""
    query = select(Project)
    if who.by_code:
        return query.where(Project.id == who.code_project)
    if who.user is None:
        return query
    user = who.user
    if not user.is_active:
        return query.where(false())
    if user.is_superuser:
        return query
    studios = select(Membership.studio_id).where(
        Membership.user_id == user.id, Membership.role.in_(STUDIO_ROLES)
    )
    members = select(ProjectMember.project_id).where(
        ProjectMember.user_id == user.id, ProjectMember.role.in_(PROJECT_ROLES), member_alive()
    )
    grants = select(SupportGrant.project_id).where(
        SupportGrant.user_id == user.id,
        SupportGrant.revoked_at.is_(None),
        SupportGrant.expires_at > now(),
    )
    return query.where(
        or_(Project.studio_id.in_(studios), Project.id.in_(members), Project.id.in_(grants))
    )


def visible_slugs(session: Session, who: Principal, slugs: Collection[str]) -> set[str]:
    """Which project folders from slugs are visible (visible_projects): a guest and an active
    superuser also see folders without a database row."""
    if who.user is None and not who.by_code:
        return set(slugs)
    if who.user is not None and who.user.is_superuser and who.user.is_active:
        return set(slugs)
    query = visible_projects(session, who).where(Project.slug.in_(list(slugs)))
    return {p.slug for p in session.scalars(query) if p.slug is not None}


def project_by_slug(session: Session, slug: str, studio: Studio | None = None) -> Project | None:
    """A project by its name: in a studio, or in the whole database if the name is unique there
    (several studios with the same name — AccessError: say which studio)."""
    query = select(Project).where(Project.slug == slug)
    if studio is not None:
        query = query.where(Project.studio_id == studio.id)
    rows = session.scalars(query.limit(2)).all()
    if len(rows) > 1:
        raise AccessError(f"проектов {slug} несколько, в разных студиях — укажите студию или id")
    return rows[0] if rows else None


def project_by_key(session: Session, key: str, who: Principal | None = None) -> Project | None:
    """A project from an address: its id; an old link by name (slug) still opens — among the
    projects the caller sees (who), and only if the name is unique there."""
    try:
        return session.get(Project, uuid.UUID(key))
    except ValueError:
        pass
    if who is None:
        try:
            return project_by_slug(session, key)
        except AccessError:
            return None
    rows = session.scalars(visible_projects(session, who).where(Project.slug == key).limit(2)).all()
    return rows[0] if len(rows) == 1 else None
