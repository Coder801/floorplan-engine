"""Team and access of a studio in the viewer, /api/studio/* (decision 2026-11-28,
docs/service-api.md, "Команда и доступ"): the owner or a designer of a firm invites staff, changes
their roles, invites into projects with an access term of 7, 30 or 90 days, extends and removes
members, issues and revokes access codes. Rules and views live in db/studio_access.py.

Access: Auth.check lets in only a manager of a firm (studio_access.manager; the rest get 403).
A rule broken (AccessError) gives 409 with the reason, another studio's or an unknown id gives
404, a term outside 7/30/90 gives 422 (the body model).
"""

from __future__ import annotations

from collections.abc import Callable, Iterator
from contextlib import contextmanager
from typing import TYPE_CHECKING, Any, Literal

from fastapi import APIRouter, HTTPException, Request
from pydantic import BaseModel, Field
from sqlalchemy.orm import Session

from floorplan_engine.service.db import access as acc
from floorplan_engine.service.db import studio_access as sa
from floorplan_engine.service.db.models import AppUser, Studio

if TYPE_CHECKING:
    from floorplan_engine.service.api.auth import Auth

PREFIX = "/api/studio"
Days = Literal[7, 30, 90]  # acc.ACCESS_DAYS


class StaffInviteIn(BaseModel):
    role: Literal["designer", "installer"]
    email: str | None = Field(default=None, max_length=320)


class StaffRoleIn(BaseModel):
    role: Literal["designer", "installer"]


class ProjectInviteIn(BaseModel):
    role: Literal["client", "installer"]
    email: str | None = Field(default=None, max_length=320)
    access_days: Days | None = None


class TermIn(BaseModel):
    access_days: Days | None


class CodeIn(BaseModel):
    label: str = Field(default="", max_length=200)
    role: Literal["viewer", "client_code"] = "viewer"
    days: Days


def studio_router(auth: Auth) -> APIRouter:
    r = APIRouter(prefix=PREFIX)

    @contextmanager
    def studio_db(request: Request) -> Iterator[tuple[Session, AppUser, Studio, str]]:
        """A session, the manager and their studio (Auth.check already let only a manager in);
        rule errors become HTTP answers, and nothing is written then."""
        with auth.sessions() as db:
            me = db.get(AppUser, request.state.studio_user)
            found = sa.manager(db, me) if me is not None else None
            if me is None or found is None:
                raise HTTPException(403, "доступом управляют владелец и дизайнер студии")
            studio, role = found
            try:
                yield db, me, studio, role
            except acc.AccessError as exc:
                db.rollback()
                raise HTTPException(409, str(exc)) from exc
            except LookupError as exc:
                db.rollback()
                raise HTTPException(404, str(exc)) from exc
            db.commit()

    def view(request: Request, fn: Callable[[Session, AppUser, Studio], object]) -> dict[str, Any]:
        """fn in the manager's transaction, then the whole screen (sa.view)."""
        with studio_db(request) as (db, me, studio, role):
            fn(db, me, studio)
            return sa.view(db, studio, me, role)

    def link(request: Request, fn: Callable[[Session, AppUser, Studio], str]) -> dict[str, str]:
        with studio_db(request) as (db, me, studio, _):
            return {"url": f"{auth.config.public_url}/?invite={fn(db, me, studio)}"}

    @r.get("/access")
    def access(request: Request) -> dict[str, Any]:
        return view(request, lambda *_: None)

    # --- studio staff --------------------------------------------------------------------

    @r.post("/invites")
    def invite_staff(request: Request, body: StaffInviteIn) -> dict[str, str]:
        return link(request, lambda db, me, st: sa.invite_staff(db, me, st, body.role, body.email))

    @r.patch("/members/{user_id}")
    def set_role(request: Request, user_id: str, body: StaffRoleIn) -> dict[str, Any]:
        return view(request, lambda db, me, st: sa.set_staff_role(db, me, st, user_id, body.role))

    @r.delete("/members/{user_id}")
    def remove_staff(request: Request, user_id: str) -> dict[str, Any]:
        return view(request, lambda db, me, st: sa.remove_staff(db, me, st, user_id))

    @r.delete("/invites/{invite_id}")
    def revoke_invite(request: Request, invite_id: str) -> dict[str, Any]:
        return view(request, lambda db, me, st: sa.revoke_invite(db, me, st, invite_id))

    # --- project access ------------------------------------------------------------------

    @r.post("/projects/{project_id}/invites")
    def invite_to_project(
        request: Request, project_id: str, body: ProjectInviteIn
    ) -> dict[str, str]:
        return link(
            request,
            lambda db, me, st: sa.invite_to_project(
                db, me, sa.project(db, st, project_id), body.role, body.email, body.access_days
            ),
        )

    @r.patch("/projects/{project_id}/members/{user_id}")
    def set_term(request: Request, project_id: str, user_id: str, body: TermIn) -> dict[str, Any]:
        return view(
            request,
            lambda db, me, st: sa.set_term(
                db, me, sa.project(db, st, project_id), user_id, body.access_days
            ),
        )

    @r.delete("/projects/{project_id}/members/{user_id}")
    def remove_member(request: Request, project_id: str, user_id: str) -> dict[str, Any]:
        return view(
            request,
            lambda db, me, st: sa.remove_project_member(
                db, me, sa.project(db, st, project_id), user_id
            ),
        )

    @r.post("/projects/{project_id}/codes")
    def issue_code(request: Request, project_id: str, body: CodeIn) -> dict[str, str]:
        with studio_db(request) as (db, me, studio, _):
            project = sa.project(db, studio, project_id)
            return {"code": sa.issue_code(db, me, project, body.label, body.role, body.days)}

    @r.delete("/projects/{project_id}/codes/{code_id}")
    def revoke_code(request: Request, project_id: str, code_id: str) -> dict[str, Any]:
        return view(
            request,
            lambda db, me, st: sa.revoke_code(db, me, sa.project(db, st, project_id), code_id),
        )

    return r
