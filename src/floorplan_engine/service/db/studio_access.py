"""Team and access of a studio (decision 2026-11-28, docs/database.md, "Доступ"): the owner or a
designer of a firm gives access themselves, on the "Команда и доступ" screen of the viewer
(api/studio_access.py) — staff invites and roles, project members with an access term, project
invites and access codes.

The data are the same tables the platform admin changes (membership, project_member, invite,
access_code, audit_event), so the admin sees everything, including who granted it: the author of
each audit event is the studio user. The rules are those of access.py, access_codes.py and
admin.py (one workspace per person, a client has one project, a studio keeps an owner); on top:
the owner role is not granted here, a designer does not demote or remove the owner. Only the
caller's own studio: another studio's ids give LookupError (→ 404). Functions take an open Session
and do not commit, like access.py.
"""

from __future__ import annotations

import uuid
from datetime import datetime, timedelta
from typing import Any

from sqlalchemy import Select, or_, select
from sqlalchemy.orm import Session

from floorplan_engine.service.db import access as acc
from floorplan_engine.service.db import access_codes, plans
from floorplan_engine.service.db import admin as adm
from floorplan_engine.service.db.models import (
    AccessCode,
    AppUser,
    Invite,
    Membership,
    Project,
    ProjectMember,
    Studio,
)

# Who manages access: the owner and the designer of a firm (an installer does not)
MANAGER_ROLES = frozenset({"owner", "designer"})
# Whom the studio invites into itself: the owner role is not granted from the viewer
STAFF_ROLES = ("designer", "installer")
INVITES_LIMIT = 50


def manager(session: Session, user: AppUser) -> tuple[Studio, str] | None:
    """The firm whose access the user manages and their role there (MANAGER_ROLES); None for
    the rest — an installer, a client, "Мой ремонт", a superuser outside a studio."""
    if not user.is_active:
        return None
    row = session.execute(
        select(Studio, Membership.role)
        .join(Membership, Membership.studio_id == Studio.id)
        .where(Membership.user_id == user.id)
    ).first()
    if row is None or row[0].kind != "studio" or row[1] not in MANAGER_ROLES:
        return None
    return row[0], row[1]


def can_manage(session: Session, user: AppUser) -> bool:
    return manager(session, user) is not None


# --- Lookups in the caller's studio ----------------------------------------------------


def _uuid(id_: str, what: str) -> uuid.UUID:
    try:
        return uuid.UUID(id_)
    except ValueError:
        raise LookupError(f"{what} {id_} не найден") from None


def project(session: Session, studio: Studio, project_id: str) -> Project:
    """A project of the studio; another studio's or unknown — LookupError."""
    row = session.get(Project, _uuid(project_id, "проект"))
    if row is None or row.studio_id != studio.id:
        raise LookupError(f"проект {project_id} не найден")
    return row


def staff(session: Session, studio: Studio, user_id: str) -> tuple[Membership, AppUser]:
    """A person of the studio and their membership; not in the studio — LookupError."""
    uid = _uuid(user_id, "участник")
    row = session.get(Membership, (studio.id, uid))
    user = session.get(AppUser, uid)
    if row is None or user is None:
        raise LookupError(f"участник {user_id} не найден")
    return row, user


def project_member(
    session: Session, project: Project, user_id: str
) -> tuple[ProjectMember, AppUser]:
    uid = _uuid(user_id, "участник")
    row = session.get(ProjectMember, (project.id, uid))
    user = session.get(AppUser, uid)
    if row is None or user is None:
        raise LookupError(f"участник {user_id} не найден")
    return row, user


def _studio_projects(studio: Studio) -> Select[uuid.UUID]:
    return select(Project.id).where(Project.studio_id == studio.id)


def invite(session: Session, studio: Studio, invite_id: str) -> Invite:
    """An invite into the studio or into one of its projects; otherwise LookupError."""
    row = session.get(Invite, _uuid(invite_id, "приглашение"))
    if row is None:
        raise LookupError(f"приглашение {invite_id} не найдено")
    mine = row.studio_id == studio.id or (
        row.project_id is not None
        and session.scalar(
            select(Project.id).where(Project.id == row.project_id, Project.studio_id == studio.id)
        )
        is not None
    )
    if not mine:
        raise LookupError(f"приглашение {invite_id} не найдено")
    return row


# --- Changes ---------------------------------------------------------------------------


def invite_staff(
    session: Session, me: AppUser, studio: Studio, role: str, email: str | None
) -> str:
    """An invite into the studio as designer or installer; returns the token. Closed on the free
    plan (plans.PlanRequired → 403)."""
    plans.check_invite(me, studio)
    if role not in STAFF_ROLES:
        raise acc.AccessError("в студию приглашают дизайнера или монтажника")
    return acc.create_invite(session, me, role, studio=studio, email=_email(email))


def set_staff_role(session: Session, me: AppUser, studio: Studio, user_id: str, role: str) -> None:
    """A studio person becomes designer or installer; the owner role is not given here, a designer
    does not demote the owner, the last owner stays (admin.set_studio_role)."""
    if role not in STAFF_ROLES:
        raise acc.AccessError(
            "роль в студии — дизайнер или монтажник; владельца здесь не назначают"
        )
    row, user = staff(session, studio, user_id)
    _guard_owner(session, me, studio, row)
    adm.set_studio_role(session, me, studio, user, role)


def remove_staff(session: Session, me: AppUser, studio: Studio, user_id: str) -> None:
    """Take a person out of the studio; a designer does not remove the owner, the last owner
    stays (admin.remove_studio_member)."""
    row, user = staff(session, studio, user_id)
    _guard_owner(session, me, studio, row)
    adm.remove_studio_member(session, me, studio, user)


def _guard_owner(session: Session, me: AppUser, studio: Studio, row: Membership) -> None:
    """Only an owner changes or removes an owner."""
    mine = session.get(Membership, (studio.id, me.id))
    if row.role == "owner" and (mine is None or mine.role != "owner"):
        raise acc.AccessError("владельца студии меняет и убирает только владелец")


def invite_to_project(
    session: Session,
    me: AppUser,
    project: Project,
    role: str,
    email: str | None,
    access_days: int | None,
) -> str:
    """An invite into a project as client or installer, with the member's access term. Closed on
    the free plan (plans.PlanRequired → 403)."""
    plans.check_invite(me, project.studio)
    return acc.create_invite(
        session, me, role, project=project, email=_email(email), access_days=access_days
    )


def set_term(
    session: Session, me: AppUser, project: Project, user_id: str, days: int | None
) -> None:
    """The member's access term from now: days (ACCESS_DAYS) or None — no term. Extends an
    expired one too."""
    if days is not None and days not in acc.ACCESS_DAYS:
        raise acc.AccessError(
            f"срок доступа — {', '.join(map(str, acc.ACCESS_DAYS))} дней или без срока"
        )
    row, user = project_member(session, project, user_id)
    row.expires_at = acc.now() + timedelta(days=days) if days is not None else None
    session.flush()
    acc.audit(
        session,
        "member_term",
        user=me,
        project=project,
        payload={"user": str(user.id), "access_days": days},
    )


def remove_project_member(session: Session, me: AppUser, project: Project, user_id: str) -> None:
    _, user = project_member(session, project, user_id)
    adm.remove_project_member(session, me, project, user)


def issue_code(
    session: Session, me: AppUser, project: Project, label: str, role: str, days: int
) -> str:
    if days not in acc.ACCESS_DAYS:
        raise acc.AccessError(f"срок кода — {', '.join(map(str, acc.ACCESS_DAYS))} дней")
    return access_codes.issue_code(session, project, me, label, days, role)


def revoke_code(session: Session, me: AppUser, project: Project, code_id: str) -> None:
    row = session.get(AccessCode, _uuid(code_id, "код"))
    if row is None or row.project_id != project.id:
        raise LookupError(f"код {code_id} не найден")
    access_codes.revoke_code(session, project, str(row.id), me)


def revoke_invite(session: Session, me: AppUser, studio: Studio, invite_id: str) -> None:
    adm.revoke_invite(session, me, invite(session, studio, invite_id))


def _email(email: str | None) -> str | None:
    email = (email or "").strip()
    if len(email) > 320:
        raise acc.AccessError("адрес почты — не длиннее 320 символов")
    return email or None


# --- The screen ------------------------------------------------------------------------


def _time(t: datetime | None) -> str | None:
    return acc.aware(t).isoformat() if t is not None else None


def _person(user: AppUser) -> dict[str, Any]:
    return {"id": str(user.id), "name": user.name, "email": user.email, "phone": user.phone}


def _state(
    expires_at: datetime | None,
    revoked_at: datetime | None = None,
    accepted_at: datetime | None = None,
) -> str:
    """accepted | revoked | active | expired; no expiry (a member without a term) — active."""
    if accepted_at is not None:
        return "accepted"
    if revoked_at is not None:
        return "revoked"
    return "active" if expires_at is None or acc.aware(expires_at) > acc.now() else "expired"


def view(session: Session, studio: Studio, me: AppUser, role: str) -> dict[str, Any]:
    """Everything on the "Команда и доступ" screen (docs/service-api.md, "Команда и доступ")."""
    staff_rows = session.execute(
        select(Membership, AppUser)
        .join(AppUser, AppUser.id == Membership.user_id)
        .where(Membership.studio_id == studio.id)
        .order_by(Membership.created_at)
    ).all()
    projects = list(
        session.scalars(
            select(Project).where(Project.studio_id == studio.id).order_by(Project.name, Project.id)
        )
    )
    return {
        "studio": {"id": str(studio.id), "name": studio.name},
        # can_invite: staff and project invites are open (closed on the free plan, plans.py)
        "me": {"id": str(me.id), "role": role, "can_invite": plans.can_invite(me, studio)},
        "members": [
            {"user": _person(u), "role": m.role, "since": _time(m.created_at)}
            for m, u in staff_rows
        ],
        "invites": _invites(session, studio, {p.id: p for p in projects}),
        "projects": [_project(session, p) for p in projects],
    }


def _invites(
    session: Session, studio: Studio, projects: dict[uuid.UUID, Project]
) -> list[dict[str, Any]]:
    rows = list(
        session.scalars(
            select(Invite)
            .where(
                or_(Invite.studio_id == studio.id, Invite.project_id.in_(_studio_projects(studio)))
            )
            .order_by(Invite.created_at.desc(), Invite.id)
            .limit(INVITES_LIMIT)
        )
    )
    authors = {
        u.id: u
        for u in session.scalars(
            select(AppUser).where(AppUser.id.in_({i.invited_by for i in rows if i.invited_by}))
        )
    }
    out = []
    for i in rows:
        p = projects.get(i.project_id) if i.project_id else None
        by = authors.get(i.invited_by) if i.invited_by else None
        out.append(
            {
                "id": str(i.id),
                "role": i.role,
                "email": i.email,
                "project": {"id": str(p.id), "name": p.name} if p is not None else None,
                "access_days": i.access_days,
                "created": _time(i.created_at),
                "expires": _time(i.expires_at),
                "by": (by.name or by.email or by.phone) if by is not None else None,
                "state": _state(i.expires_at, i.revoked_at, i.accepted_at),
            }
        )
    return out


def _project(session: Session, project: Project) -> dict[str, Any]:
    members = session.execute(
        select(ProjectMember, AppUser)
        .join(AppUser, AppUser.id == ProjectMember.user_id)
        .where(ProjectMember.project_id == project.id)
        .order_by(ProjectMember.created_at)
    ).all()
    codes = []
    for c in access_codes.list_codes(session, project):
        state = _state(c.expires_at, c.revoked_at)
        codes.append(
            {
                "id": str(c.id),
                "label": c.label,
                "role": access_codes.code_role(c),
                "created": _time(c.created_at),
                "expires": _time(c.expires_at),
                "state": state,
                # The code to copy, only while it works (like the admin, decision 2026-11-23)
                "code": access_codes.format_code(c.code) if c.code and state == "active" else None,
            }
        )
    return {
        "id": str(project.id),
        "name": project.name,
        "slug": project.slug,
        "members": [
            {
                "user": _person(u),
                "role": m.role,
                "since": _time(m.created_at),
                "expires": _time(m.expires_at),
                "state": _state(m.expires_at),
            }
            for m, u in members
        ],
        "codes": codes,
    }
