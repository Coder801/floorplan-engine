"""What the platform superuser changes, by the same rules as everywhere (access, access_codes):
blocking a user and ending their sessions, studio and project members and roles, project
services, revoking an invite. Every change is in the audit log with the admin as its author."""

from __future__ import annotations

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from floorplan_engine.service.db.access import (
    PROJECT_ROLES,
    STUDIO_ROLES,
    AccessError,
    audit,
    client_projects,
    end_all_sessions,
    now,
    user_space,
)
from floorplan_engine.service.db.models import (
    AppUser,
    Invite,
    Membership,
    Project,
    ProjectMember,
    Studio,
)
from floorplan_engine.service.db.services import SERVICES, normalize, switched_off, unknown


def set_active(session: Session, admin: AppUser, user: AppUser, active: bool) -> None:
    """Block or unblock a user; blocking ends their sessions. The admin does not block
    themselves."""
    if user.id == admin.id and not active:
        raise AccessError("себя не блокируют")
    user.is_active = active
    if not active:
        end_all_sessions(session, user)
    session.flush()
    audit(
        session,
        "admin_block" if not active else "admin_unblock",
        user=admin,
        payload={"user": str(user.id)},
    )


def end_sessions(session: Session, admin: AppUser, user: AppUser) -> None:
    end_all_sessions(session, user)
    audit(session, "admin_logout", user=admin, payload={"user": str(user.id)})


def _owners(session: Session, studio: Studio) -> int:
    return int(
        session.scalar(
            select(func.count()).where(
                Membership.studio_id == studio.id, Membership.role == "owner"
            )
        )
        or 0
    )


def add_studio_member(
    session: Session, admin: AppUser, studio: Studio, user: AppUser, role: str
) -> None:
    """A person into a firm: owner, designer or installer. One workspace per person; a flat owner
    (client account) is not a firm employee; "Мой ремонт" has only its owner."""
    if role not in STUDIO_ROLES:
        raise AccessError(f"роль в студии — одна из: {', '.join(sorted(STUDIO_ROLES))}")
    if studio.kind != "studio":
        raise AccessError("сотрудники бывают только у фирмы")
    if user.account_type == "client":
        raise AccessError("хозяин квартиры не бывает сотрудником фирмы")
    space = user_space(session, user)
    if space is not None:
        raise AccessError(f"{user.email or user.phone or user.name} уже в «{space.name}»")
    user.account_type = "pro"
    session.add(Membership(studio_id=studio.id, user_id=user.id, role=role))
    session.flush()
    audit(
        session,
        "admin_member_add",
        user=admin,
        payload={"studio": str(studio.id), "user": str(user.id), "role": role},
    )


def _membership(session: Session, studio: Studio, user: AppUser) -> Membership:
    row = session.get(Membership, (studio.id, user.id))
    if row is None:
        raise AccessError("этого человека в студии нет")
    return row


def set_studio_role(
    session: Session, admin: AppUser, studio: Studio, user: AppUser, role: str
) -> None:
    """Change a firm role; the last owner stays an owner."""
    if role not in STUDIO_ROLES:
        raise AccessError(f"роль в студии — одна из: {', '.join(sorted(STUDIO_ROLES))}")
    row = _membership(session, studio, user)
    if studio.kind != "studio" and role != "owner":
        raise AccessError("в «Моём ремонте» только владелец")
    if row.role == "owner" and role != "owner" and _owners(session, studio) <= 1:
        raise AccessError("у студии должен остаться владелец")
    row.role = role
    session.flush()
    audit(
        session,
        "admin_member_role",
        user=admin,
        payload={"studio": str(studio.id), "user": str(user.id), "role": role},
    )


def remove_studio_member(session: Session, admin: AppUser, studio: Studio, user: AppUser) -> None:
    """Take a person out of a firm; the last owner stays."""
    row = _membership(session, studio, user)
    if row.role == "owner" and _owners(session, studio) <= 1:
        raise AccessError("у студии должен остаться владелец")
    session.delete(row)
    session.flush()
    audit(
        session,
        "admin_member_remove",
        user=admin,
        payload={"studio": str(studio.id), "user": str(user.id)},
    )


def add_project_member(
    session: Session, admin: AppUser, project: Project, user: AppUser, role: str
) -> None:
    """A person into one project: client (flat owner, one project) or an outside installer."""
    if role not in PROJECT_ROLES:
        raise AccessError(f"роль в проекте — одна из: {', '.join(sorted(PROJECT_ROLES))}")
    if session.get(ProjectMember, (project.id, user.id)) is not None:
        raise AccessError("этот человек уже в проекте")
    space = user_space(session, user)
    if space is not None and space.id == project.studio_id:
        raise AccessError(f"{user.email or user.phone or user.name} — в студии проекта")
    if role == "client":
        if user.account_type == "pro":
            raise AccessError("клиент — аккаунт хозяина квартиры, а это студия или монтажник")
        if client_projects(session, user) >= 1:
            raise AccessError("у хозяина квартиры уже есть проект")
        user.account_type = "client"
    elif user.account_type == "client":
        raise AccessError("монтажник — аккаунт студии, а это хозяин квартиры")
    else:
        user.account_type = "pro"
    session.add(
        ProjectMember(project_id=project.id, user_id=user.id, role=role, invited_by=admin.id)
    )
    session.flush()
    audit(
        session,
        "admin_member_add",
        user=admin,
        project=project,
        payload={"user": str(user.id), "role": role},
    )


def remove_project_member(
    session: Session, admin: AppUser, project: Project, user: AppUser
) -> None:
    row = session.get(ProjectMember, (project.id, user.id))
    if row is None:
        raise AccessError("этого человека в проекте нет")
    session.delete(row)
    session.flush()
    audit(
        session, "admin_member_remove", user=admin, project=project, payload={"user": str(user.id)}
    )


def set_services(session: Session, admin: AppUser, project: Project, services: list[str]) -> None:
    """Enabled services of a project: keys of the catalog, an empty list
    is allowed (nothing on). Stored in catalog order without repeats. A service switched off in
    code (services.off()) is refused."""
    bad = unknown(services)
    if bad:
        raise AccessError(
            f"services: неизвестный сервис {', '.join(bad)}; допустимы: {', '.join(SERVICES)}"
        )
    off = switched_off(services)
    if off:
        raise AccessError(f"services: сервис {', '.join(off)} пока выключен — включить его нельзя")
    chosen = normalize(services)
    project.services = chosen
    session.flush()
    audit(
        session,
        "admin_project_services",
        user=admin,
        project=project,
        payload={"services": chosen},
    )


def set_project_assistant(
    session: Session, admin: AppUser, project: Project, on: bool, limit_usd: float | None
) -> None:
    """The chat assistant of a project: answers by itself or not, and its spend per month
    (None — the default, db/assistant_limits.py)."""
    was = {"on": project.assistant_on, "limit_usd": project.assistant_usd}
    project.assistant_on = on
    project.assistant_usd = limit_usd
    session.flush()
    audit(
        session,
        "admin_project_assistant",
        user=admin,
        project=project,
        payload={"on": on, "limit_usd": limit_usd, "was": was},
    )


def set_studio_assistant(
    session: Session, admin: AppUser, studio: Studio, limit_usd: float | None
) -> None:
    """The chat assistant's spend per month over all projects of a studio (None — the default)."""
    was = studio.assistant_usd
    studio.assistant_usd = limit_usd
    session.flush()
    audit(
        session,
        "admin_studio_assistant",
        user=admin,
        payload={"studio": str(studio.id), "limit_usd": limit_usd, "was": was},
    )


def revoke_invite(session: Session, admin: AppUser, invite: Invite) -> None:
    if invite.accepted_at is not None:
        raise AccessError("приглашение уже принято — уберите человека из участников")
    if invite.revoked_at is None:
        invite.revoked_at = now()
        session.flush()
        project = session.get(Project, invite.project_id) if invite.project_id else None
        audit(
            session,
            "admin_invite_revoke",
            user=admin,
            project=project,
            payload={"invite": str(invite.id)},
        )
