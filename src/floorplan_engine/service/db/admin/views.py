"""What the platform superuser sees: studios (with their price list and profile, read-only),
users, clients, projects with members, codes, invites and support, the audit log."""

from __future__ import annotations

import uuid
from datetime import datetime
from typing import Any

from sqlalchemy import Select, func, or_, select
from sqlalchemy.orm import Session

from floorplan_engine.service.db import assistant_limits as al
from floorplan_engine.service.db.access import aware, now, studio_folder, user_space
from floorplan_engine.service.db.access_codes import format_code
from floorplan_engine.service.db.intake_queue import card as intake_card
from floorplan_engine.service.db.models import (
    AccessCode,
    AppUser,
    AuditEvent,
    Feedback,
    Invite,
    Membership,
    OAuthAccount,
    PriceList,
    Project,
    ProjectMember,
    Source,
    Studio,
    StudioProfile,
    SupportGrant,
    UserSession,
)
from floorplan_engine.service.db.plans import plan_of
from floorplan_engine.service.db.services import normalize, off

EVENTS_LIMIT = 200


def _time(t: datetime | None) -> str | None:
    return aware(t).isoformat() if t is not None else None


def _code(c: AccessCode) -> dict[str, Any]:
    """Access code row; the code itself, to copy, only while it works (decision 2026-11-23)."""
    state = _state(c.expires_at, c.revoked_at)
    return {
        "id": str(c.id),
        "label": c.label,
        "role": c.role,
        "state": state,
        "code": format_code(c.code) if c.code and state == "active" else None,
        "uses": c.uses,
        "created": _time(c.created_at),
        "expires": _time(c.expires_at),
        "last_used": _time(c.last_used_at),
    }


def _state(
    expires_at: datetime, revoked_at: datetime | None, accepted_at: datetime | None = None
) -> str:
    """State of an invite, a code or a support grant: accepted | revoked | active | expired."""
    if accepted_at is not None:
        return "accepted"
    if revoked_at is not None:
        return "revoked"
    return "active" if aware(expires_at) > now() else "expired"


def get(session: Session, model: type[Any], id_: str) -> Any:
    """Row by id; LookupError (→ 404) for a malformed or unknown id."""
    try:
        row = session.get(model, uuid.UUID(id_))
    except ValueError:
        row = None
    if row is None:
        raise LookupError(f"{model.__tablename__} {id_} не найден")
    return row


def user_brief(user: AppUser) -> dict[str, Any]:
    return {
        "id": str(user.id),
        "name": user.name,
        "email": user.email,
        "phone": user.phone,
        "account_type": user.account_type,
        "superuser": user.is_superuser,
        "active": user.is_active,
        "last_login": _time(user.last_login_at),
        "created": _time(user.created_at),
    }


def studio_brief(studio: Studio) -> dict[str, Any]:
    return {
        "id": str(studio.id),
        "name": studio.name,
        "kind": studio.kind,
        "business": studio.business,
        "city": studio.city,
        "phone": studio.phone,
        "folder": studio_folder(studio),
        "plan": plan_of(studio),  # db/plans.py
        # the core studio: its price list is the base of every other one (decision 2026-12-05)
        "core": studio.core,
        "created": _time(studio.created_at),
    }


def project_brief(project: Project) -> dict[str, Any]:
    return {
        "id": str(project.id),
        "name": project.name,
        "slug": project.slug,
        "studio": {"id": str(project.studio_id), "name": project.studio.name},
        "state": project.state,
        # Enabled services in catalog order (db/services.py): None in the row — all
        "services": normalize(project.services),
        "services_off": off(),  # switched off in code: the admin greys the tick out
        **intake_card(project),  # «Мой ремонт» queue (db/intake_queue.py); None — not in it
        "created": _time(project.created_at),
    }


def summary(session: Session) -> dict[str, int | float]:
    """Counts for the admin start page."""

    def count(model: type[Any], *where: Any) -> int:
        return int(session.scalar(select(func.count()).select_from(model).where(*where)) or 0)

    return {
        "studios": count(Studio, Studio.kind == "studio"),
        "personal": count(Studio, Studio.kind == "personal"),
        "users": count(AppUser),
        "clients": count(AppUser, AppUser.account_type == "client"),
        "projects": count(Project),
        "sessions": count(UserSession, UserSession.expires_at > now()),
        "feedback_new": count(Feedback, Feedback.status == "new"),  # db/feedback.py
        # The chat assistant's spend over the platform, $ (db/assistant_limits.py)
        "assistant_today_usd": al.spent(session, al.day_start()),
        "assistant_month_usd": al.spent(session, al.month_start()),
    }


def studios(session: Session) -> list[dict[str, Any]]:
    members = dict(
        session.execute(
            select(Membership.studio_id, func.count()).group_by(Membership.studio_id)
        ).all()
    )
    projects = dict(
        session.execute(select(Project.studio_id, func.count()).group_by(Project.studio_id)).all()
    )
    return [
        {**studio_brief(s), "members": members.get(s.id, 0), "projects": projects.get(s.id, 0)}
        for s in session.scalars(select(Studio).order_by(Studio.created_at))
    ]


def studio_detail(session: Session, studio: Studio) -> dict[str, Any]:
    rows = session.execute(
        select(Membership, AppUser)
        .join(AppUser, AppUser.id == Membership.user_id)
        .where(Membership.studio_id == studio.id)
        .order_by(Membership.created_at)
    ).all()
    invites = session.scalars(
        select(Invite).where(Invite.studio_id == studio.id).order_by(Invite.created_at.desc())
    )
    return {
        **studio_brief(studio),
        "members": [
            {"user": user_brief(u), "role": m.role, "since": _time(m.created_at)} for m, u in rows
        ],
        "projects": [
            project_brief(p)
            for p in session.scalars(
                select(Project).where(Project.studio_id == studio.id).order_by(Project.slug)
            )
        ],
        "invites": [_invite(session, i) for i in invites],
        "prices": _studio_prices(session, studio),
        "profile": _studio_profile(session, studio),
        "assistant": al.studio_view(session, studio),
    }


def _studio_prices(session: Session, studio: Studio) -> dict[str, Any]:
    """The studio price list as written (read-only): its text, when it was last written and the
    core studio its keys fall back to (None for the core studio itself or without one): the
    text holds only the studio's own prices."""
    row = session.scalar(select(PriceList).where(PriceList.studio_id == studio.id))
    core = session.scalar(select(Studio).where(Studio.core))
    return {
        "text": row.text if row is not None else None,
        "updated": _time(row.updated_at) if row is not None else None,
        "base": None
        if core is None or core.id == studio.id
        else {"id": str(core.id), "name": core.name},
    }


def _studio_profile(session: Session, studio: Studio) -> dict[str, Any] | None:
    """The studio profile row (read-only); None if the studio has none."""
    row = session.get(StudioProfile, studio.id)
    if row is None:
        return None
    return {"organization": row.organization, "stage": row.stage, "signatures": row.signatures}


def _search(query: Select[AppUser], q: str) -> Select[AppUser]:
    """Users whose name, e-mail or phone contains q (any case); q empty — all."""
    if not q.strip():
        return query
    like = f"%{q.strip().lower()}%"
    return query.where(
        or_(
            func.lower(AppUser.name).like(like),
            func.lower(AppUser.email).like(like),
            AppUser.phone.like(like),
        )
    )


def clients(session: Session, q: str = "") -> list[dict[str, Any]]:
    """Clients (account_type client), newest first, one row each; q — as in users(). kind:
    personal — their own "Мой ремонт" has a project (the first by name), they lead it
    themselves; studio — a client of a studio project; none — no project yet."""
    query = _search(
        select(AppUser).where(AppUser.account_type == "client").order_by(AppUser.created_at.desc()),
        q,
    )
    out = []
    for u in session.scalars(query):
        own = session.scalar(
            select(Project)
            .join(Studio, Studio.id == Project.studio_id)
            .join(Membership, Membership.studio_id == Studio.id)
            .where(Membership.user_id == u.id, Studio.kind == "personal")
            .order_by(Project.name, Project.created_at)
            .limit(1)
        )
        invited = (
            None
            if own is not None
            else session.scalar(
                select(Project)
                .join(ProjectMember, ProjectMember.project_id == Project.id)
                .where(ProjectMember.user_id == u.id, ProjectMember.role == "client")
                .order_by(ProjectMember.created_at)
                .limit(1)
            )
        )
        project = own or invited
        kind = "personal" if own is not None else "studio" if invited is not None else "none"
        out.append(
            {
                "user": user_brief(u),
                "kind": kind,
                "project": project_brief(project) if project is not None else None,
                "studio": {"id": str(invited.studio_id), "name": invited.studio.name}
                if invited is not None
                else None,
            }
        )
    return out


def users(session: Session, q: str = "") -> list[dict[str, Any]]:
    """Users, newest first; q looks in the name, e-mail and phone."""
    query = _search(select(AppUser).order_by(AppUser.created_at.desc()), q)
    out = []
    for u in session.scalars(query):
        space = user_space(session, u)
        out.append({**user_brief(u), "space": None if space is None else studio_brief(space)})
    return out


def user_detail(session: Session, user: AppUser) -> dict[str, Any]:
    space = user_space(session, user)
    role = session.scalar(select(Membership.role).where(Membership.user_id == user.id))
    member = session.execute(
        select(ProjectMember, Project)
        .join(Project, Project.id == ProjectMember.project_id)
        .where(ProjectMember.user_id == user.id)
    ).all()
    sessions = session.scalars(
        select(UserSession)
        .where(UserSession.user_id == user.id, UserSession.expires_at > now())
        .order_by(UserSession.last_seen_at.desc())
    )
    return {
        **user_brief(user),
        "space": None if space is None else {**studio_brief(space), "role": role},
        "projects": [
            {**project_brief(p), "role": m.role, "expires": _time(m.expires_at)} for m, p in member
        ],
        "providers": sorted(
            set(
                session.scalars(
                    select(OAuthAccount.provider).where(OAuthAccount.user_id == user.id)
                )
            )
        ),
        "sessions": [
            {
                "id": str(s.id),
                "agent": s.user_agent,
                "created": _time(s.created_at),
                "seen": _time(s.last_seen_at),
            }
            for s in sessions
        ],
    }


def projects(session: Session) -> list[dict[str, Any]]:
    members = dict(
        session.execute(
            select(ProjectMember.project_id, func.count()).group_by(ProjectMember.project_id)
        ).all()
    )
    return [
        {**project_brief(p), "members": members.get(p.id, 0)}
        for p in session.scalars(select(Project).order_by(Project.slug))
    ]


def _invite(session: Session, i: Invite) -> dict[str, Any]:
    accepted = session.get(AppUser, i.accepted_by) if i.accepted_by else None
    return {
        "id": str(i.id),
        "role": i.role,
        "email": i.email,
        "state": _state(i.expires_at, i.revoked_at, i.accepted_at),
        "created": _time(i.created_at),
        "expires": _time(i.expires_at),
        "access_days": i.access_days,  # the member's term on accept; None — no term
        "accepted_by": user_brief(accepted) if accepted is not None else None,
    }


def project_detail(session: Session, project: Project) -> dict[str, Any]:
    rows = session.execute(
        select(ProjectMember, AppUser)
        .join(AppUser, AppUser.id == ProjectMember.user_id)
        .where(ProjectMember.project_id == project.id)
        .order_by(ProjectMember.created_at)
    ).all()
    codes = session.scalars(
        select(AccessCode)
        .where(AccessCode.project_id == project.id)
        .order_by(AccessCode.created_at.desc())
    )
    invites = session.scalars(
        select(Invite).where(Invite.project_id == project.id).order_by(Invite.created_at.desc())
    )
    grants = session.execute(
        select(SupportGrant, AppUser)
        .join(AppUser, AppUser.id == SupportGrant.user_id)
        .where(SupportGrant.project_id == project.id)
        .order_by(SupportGrant.created_at.desc())
    ).all()
    sources = session.scalars(
        select(Source).where(Source.project_id == project.id).order_by(Source.created_at)
    )
    return {
        **project_brief(project),
        "assistant": al.project_view(session, project),
        # Source files (DELETE …/sources removes them, service/erasure.py)
        "sources": [
            {"name": s.file_name, "kind": s.kind, "created": _time(s.created_at)} for s in sources
        ],
        "members": [
            {
                "user": user_brief(u),
                "role": m.role,
                "since": _time(m.created_at),
                "expires": _time(m.expires_at),  # access term; None — no term
            }
            for m, u in rows
        ],
        "codes": [_code(c) for c in codes],
        "invites": [_invite(session, i) for i in invites],
        "support": [
            {
                "user": user_brief(u),
                "reason": g.reason,
                "state": _state(g.expires_at, g.revoked_at),
                "expires": _time(g.expires_at),
            }
            for g, u in grants
        ],
    }


def events(
    session: Session,
    project: Project | None = None,
    user: AppUser | None = None,
    limit: int = EVENTS_LIMIT,
) -> list[dict[str, Any]]:
    """Audit log, newest first: all, of a project or of a user (as the author). People named in
    the payload by id ("user", "to") come back as `subject` with a name, studios as `studio`."""
    query = select(AuditEvent).order_by(AuditEvent.created_at.desc()).limit(min(limit, 1000))
    if project is not None:
        query = query.where(AuditEvent.project_id == project.id)
    if user is not None:
        query = query.where(AuditEvent.user_id == user.id)
    rows = list(session.scalars(query))
    ids = {r.user_id for r in rows if r.user_id} | {
        i for r in rows if (i := _payload_id(r.payload, "user", "to")) is not None
    }
    people = {u.id: u for u in session.scalars(select(AppUser).where(AppUser.id.in_(ids)))}
    studio_ids = {i for r in rows if (i := _payload_id(r.payload, "studio")) is not None}
    names = dict(
        session.execute(select(Studio.id, Studio.name).where(Studio.id.in_(studio_ids))).all()
    )
    slugs = dict(
        session.execute(
            select(Project.id, Project.slug).where(
                Project.id.in_({r.project_id for r in rows if r.project_id})
            )
        ).all()
    )
    return [
        {
            "id": str(r.id),
            "action": r.action,
            "at": _time(r.created_at),
            "user": user_brief(people[r.user_id]) if r.user_id in people else None,
            "project": slugs.get(r.project_id) if r.project_id else None,
            "subject": user_brief(people[i])
            if (i := _payload_id(r.payload, "user", "to")) in people
            else None,
            "studio": {"id": str(i), "name": names[i]}
            if (i := _payload_id(r.payload, "studio")) in names
            else None,
            "payload": r.payload,
        }
        for r in rows
    ]


def _payload_id(payload: dict[str, Any], *keys: str) -> uuid.UUID | None:
    """The first id under keys in an event payload; None if there is none or it is not an id."""
    for key in keys:
        value = payload.get(key)
        if isinstance(value, str):
            try:
                return uuid.UUID(value)
            except ValueError:
                continue
    return None
