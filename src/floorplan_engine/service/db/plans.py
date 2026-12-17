"""The plan of a workspace (decision 2026-12-05, docs/free-plan.md): `studio.plan` = free | pro,
the same for a firm and «Мой ремонт». The core knows nothing of it: the watermark and the closed
DXF and Excel are the service's business when it hands files out (steps 2–3 of free-plan.md, not
yet). Invites are closed on free (`check_invite`, decision 8 of docs/my-renovation-launch.md):
the studio's "Команда и доступ" gets 403 `plan_required`, the project card `can.invite` is false
(access.withheld). There is no payment: the admin sets the plan by hand, with an entry in the
journal.

Functions take an open Session and do not commit, like access.py.
"""

from __future__ import annotations

from typing import Literal

from sqlalchemy.orm import Session

from floorplan_engine.service.db.access import AccessError, audit
from floorplan_engine.service.db.models import AppUser, Project, Studio

Plan = Literal["free", "pro"]
PLANS: tuple[Plan, ...] = ("free", "pro")
PLAN_REQUIRED = "plan_required"  # the code of a 403 for what the free plan closes


class PlanRequired(Exception):  # noqa: N818 — the name says what the caller lacks
    """What the caller asks for is closed on the free plan: 403 {detail, code: plan_required}
    (api/auth.py installs the handler). Not an AccessError: those are 409."""


def plan_of(studio: Studio | None) -> Plan:
    """The plan of a workspace; no workspace or an unknown value in the row — free."""
    if studio is not None and studio.plan == "pro":
        return "pro"
    return "free"


def is_free(studio: Studio | None) -> bool:
    return plan_of(studio) == "free"


def can_export(user: AppUser | None, project: Project) -> bool:
    """DXF and Excel of the project are open to the caller: the project's studio is not on free,
    or the caller is a superuser (support downloads them for any studio)."""
    if user is not None and user.is_superuser and user.is_active:
        return True
    return not is_free(project.studio)


def can_invite(user: AppUser, studio: Studio) -> bool:
    """A workspace on free invites nobody (decision 8 of docs/my-renovation-launch.md): neither
    staff nor a client or an installer into a project; a superuser invites anywhere."""
    return (user.is_superuser and user.is_active) or not is_free(studio)


def check_invite(user: AppUser, studio: Studio) -> None:
    """PlanRequired if the user may not invite into this workspace (can_invite)."""
    if not can_invite(user, studio):
        raise PlanRequired("Приглашения — в платной версии")


def set_plan(session: Session, admin: AppUser, studio: Studio, plan: str) -> None:
    """The admin sets the plan of a workspace; an unknown value is AccessError (→ 409). The
    journal keeps what it was and what it became (`admin_studio_plan`)."""
    if plan not in PLANS:
        raise AccessError(f"plan: {plan!r} — одно из {', '.join(PLANS)}")
    before = plan_of(studio)
    studio.plan = plan
    session.flush()
    audit(
        session,
        "admin_studio_plan",
        user=admin,
        payload={"studio": str(studio.id), "from": before, "to": plan},
    )
