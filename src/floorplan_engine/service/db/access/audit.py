"""Audit log: logins, answers, builds, invites, downloads, support."""

from __future__ import annotations

from typing import Any

from sqlalchemy import select
from sqlalchemy.orm import Session

from floorplan_engine.service.db.models import AppUser, AuditEvent, Project


def audit(
    session: Session,
    action: str,
    user: AppUser | None = None,
    project: Project | None = None,
    payload: dict[str, Any] | None = None,
) -> None:
    session.add(
        AuditEvent(
            action=action,
            user_id=user.id if user else None,
            project_id=project.id if project else None,
            payload=payload or {},
        )
    )


def events(session: Session, project: Project, limit: int = 100) -> list[AuditEvent]:
    return list(
        session.scalars(
            select(AuditEvent)
            .where(AuditEvent.project_id == project.id)
            .order_by(AuditEvent.created_at.desc())
            .limit(limit)
        )
    )
