"""Invites to a studio or a project, and developer support access to a project."""

from __future__ import annotations

from datetime import timedelta
from typing import Any

from sqlalchemy import select
from sqlalchemy.orm import Session

from floorplan_engine.service.db.access.accounts import (
    client_projects,
    drop_empty_personal,
    user_space,
)
from floorplan_engine.service.db.access.audit import audit
from floorplan_engine.service.db.access.core import (
    ACCESS_DAYS,
    INVITE_DAYS,
    PROJECT_ROLES,
    SUPPORT_HOURS,
    AccessError,
    Principal,
    _studio_role,
    aware,
    can,
    new_token,
    now,
    project_role,
    token_hash,
)
from floorplan_engine.service.db.models import (
    AppUser,
    Invite,
    Membership,
    Project,
    ProjectMember,
    Studio,
    SupportGrant,
)

# --- Invites -------------------------------------------------------------------------


def create_invite(
    session: Session,
    by: AppUser | None,
    role: str,
    project: Project | None = None,
    studio: Studio | None = None,
    email: str | None = None,
    days: int = INVITE_DAYS,
    access_days: int | None = None,
) -> str:
    """Invite to a project (client, installer) or to a studio (designer, installer).
    by is who invites (None means a superuser from the command line). access_days — the project
    access term the member gets on accept (ACCESS_DAYS, None — no term); the link itself is valid
    days. Returns the token."""
    if (project is None) == (studio is None):
        raise AccessError("приглашение — в проект или в студию")
    if access_days is not None and (project is None or access_days not in ACCESS_DAYS):
        raise AccessError(
            f"срок доступа — {', '.join(map(str, ACCESS_DAYS))} дней или без срока, "
            "и только в проект"
        )
    if project is not None and role not in PROJECT_ROLES:
        raise AccessError(f"в проект приглашают как {' или '.join(sorted(PROJECT_ROLES))}")
    if studio is not None and role not in {"designer", "installer"}:
        raise AccessError("в студию приглашают как designer или installer")
    if by is not None and not by.is_superuser:
        if project is not None:
            mine = project_role(session, Principal(by), project)
        else:
            assert studio is not None
            mine = _studio_role(session, by, studio.id)
        if not can(mine, "invite"):
            raise AccessError("нет права приглашать")
        if by.account_type == "client" and role != "installer":
            raise AccessError("хозяин квартиры приглашает в проект только монтажника")
    token = new_token()
    session.add(
        Invite(
            project_id=project.id if project else None,
            studio_id=studio.id if studio else None,
            role=role,
            email=email,
            token_hash=token_hash(token),
            invited_by=by.id if by else None,
            expires_at=now() + timedelta(days=days),
            access_days=access_days,
        )
    )
    session.flush()
    payload: dict[str, Any] = {
        "role": role,
        "email": email,
        "studio": str(studio.id) if studio else None,
    }
    if access_days is not None:
        payload["access_days"] = access_days
    audit(session, "invite", user=by, project=project, payload=payload)
    return token


def find_invite(session: Session, token: str) -> Invite:
    """Valid invite by token; otherwise AccessError with the reason."""
    invite = session.scalar(select(Invite).where(Invite.token_hash == token_hash(token)))
    if invite is None or invite.revoked_at is not None:
        raise AccessError("приглашение не найдено или отозвано")
    if invite.accepted_at is not None:
        raise AccessError("приглашение уже принято")
    if aware(invite.expires_at) <= now():
        raise AccessError("срок приглашения истёк — попросите новое")
    return invite


def accept_invite(session: Session, user: AppUser, token: str) -> Invite:
    """Accept an invite: the link is the key, the e-mail is not checked (the studio sees who
    accepted). An invitee without an account type gets one by role: a client gets client, the
    rest get pro. An empty «Мой ремонт» made on first login (drop_empty_personal) gives way: the
    invite decides the type. All or nothing (a savepoint): a refused invite keeps the space."""
    with session.begin_nested():
        return _accept(session, user, token)


def _accept(session: Session, user: AppUser, token: str) -> Invite:
    invite = find_invite(session, token)
    dropped = drop_empty_personal(session, user)
    kind = user.account_type or ("client" if invite.role == "client" else "pro")
    if invite.role == "client" and kind != "client":
        raise AccessError("приглашение для хозяина квартиры, а вход — студии")
    if invite.role != "client" and kind == "client":
        raise AccessError("приглашение для студии или монтажника, а вход — хозяина квартиры")
    if invite.role == "client" and client_projects(session, user) >= 1:
        raise AccessError("у хозяина квартиры уже есть проект")
    space = user_space(session, user) if invite.studio_id is not None else None
    if space is not None and space.id != invite.studio_id:
        raise AccessError(f"Вы уже в «{space.name}» — в другую фирму нельзя")
    user.account_type = kind
    if invite.project_id is not None:
        # The term starts on accept; accepting again sets the invite's term anew
        expires = now() + timedelta(days=invite.access_days) if invite.access_days else None
        exists = session.get(ProjectMember, (invite.project_id, user.id))
        if exists is None:
            session.add(
                ProjectMember(
                    project_id=invite.project_id,
                    user_id=user.id,
                    role=invite.role,
                    invited_by=invite.invited_by,
                    expires_at=expires,
                )
            )
        else:
            exists.expires_at = expires
    else:
        assert invite.studio_id is not None
        if session.get(Membership, (invite.studio_id, user.id)) is None:
            session.add(Membership(studio_id=invite.studio_id, user_id=user.id, role=invite.role))
    invite.accepted_by = user.id
    invite.accepted_at = now()
    session.flush()
    project = session.get(Project, invite.project_id) if invite.project_id else None
    payload: dict[str, Any] = {"role": invite.role}
    if dropped:
        payload["dropped_personal"] = True
    audit(session, "invite_accept", user=user, project=project, payload=payload)
    return invite


def project_of(session: Session, invite: Invite) -> Project | None:
    return session.get(Project, invite.project_id) if invite.project_id else None


# --- Support and audit log -----------------------------------------------------------


def grant_support(
    session: Session,
    project: Project,
    developer: AppUser,
    by: AppUser,
    reason: str,
    hours: int = SUPPORT_HOURS,
) -> SupportGrant:
    """The studio owner opens a project to a developer for a limited time, to fix a bug."""
    if project_role(session, Principal(by), project) not in {"owner", "superuser"}:
        raise AccessError("доступ поддержке выдаёт владелец студии")
    grant = SupportGrant(
        project_id=project.id,
        user_id=developer.id,
        granted_by=by.id,
        reason=reason,
        expires_at=now() + timedelta(hours=hours),
    )
    session.add(grant)
    session.flush()
    audit(session, "support_grant", user=by, project=project, payload={"to": str(developer.id)})
    return grant


def revoke_support(session: Session, project: Project, developer: AppUser) -> None:
    t = now()
    for g in session.scalars(
        select(SupportGrant).where(
            SupportGrant.project_id == project.id,
            SupportGrant.user_id == developer.id,
            SupportGrant.revoked_at.is_(None),
        )
    ):
        g.revoked_at = t
    session.flush()
