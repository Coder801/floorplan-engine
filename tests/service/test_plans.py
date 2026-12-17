"""The plan of a workspace (service/db/plans.py): free by default, the admin sets it with a journal
entry, the viewer shows it in the project card and in /api/auth/me; free closes invites, and in
«Мой ремонт» only the operator accepts answers (access.withheld)."""

from __future__ import annotations

from pathlib import Path

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import Engine, select
from sqlalchemy.orm import Session

from floorplan_engine.service.api.auth import COOKIE, Auth, AuthConfig
from floorplan_engine.service.api.viewer import create_viewer
from floorplan_engine.service.db import access as acc
from floorplan_engine.service.db import plans
from floorplan_engine.service.db import repositories as repo
from floorplan_engine.service.db.models import AppUser, AuditEvent, Studio
from floorplan_engine.service.db.session import make_sessions
from floorplan_engine.service.objects import LocalObjectStore

SECRET = "x" * 40
BOSS = "boss@example.com"


def test_free_by_default_and_export(db: Session) -> None:
    studio = repo.create_studio(db, "Искра")
    project = repo.create_project(db, studio.id, "Кв")
    db.flush()
    db.refresh(studio)
    assert studio.plan == "free" and plans.is_free(studio) and plans.plan_of(None) == "free"
    user = AppUser(email="u@example.com")
    boss = AppUser(email=BOSS, is_superuser=True, is_active=True)
    assert not plans.can_export(user, project) and plans.can_export(boss, project)
    studio.plan = "pro"
    assert plans.can_export(user, project) and plans.can_export(None, project)


def test_set_plan_is_journaled(db: Session) -> None:
    admin = acc.oauth_login(db, "google", "b", BOSS, True, superusers=(BOSS,))
    studio = repo.create_studio(db, "Искра")
    plans.set_plan(db, admin, studio, "pro")
    assert plans.plan_of(studio) == "pro"
    event = db.scalar(select(AuditEvent).where(AuditEvent.action == "admin_studio_plan"))
    assert event is not None and event.payload == {
        "studio": str(studio.id), "from": "free", "to": "pro"
    }  # fmt: skip
    with pytest.raises(acc.AccessError, match="plan"):
        plans.set_plan(db, admin, studio, "gold")


def _login(auth: Auth, sub: str) -> str:
    info = {"sub": sub, "email": f"{sub}@example.com", "email_verified": True, "name": sub}
    return auth._finish_login(info, None, "pytest")[0]


def test_admin_sets_the_plan_and_the_viewer_shows_it(pg: Engine, tmp_path: Path) -> None:
    auth = Auth(AuthConfig(SECRET, "http://t", superusers=(BOSS,)), make_sessions(pg))
    (tmp_path / "market").mkdir()
    client = TestClient(create_viewer(tmp_path / "market", auth, LocalObjectStore(tmp_path / "s")))
    owner, boss = _login(auth, "owner"), _login(auth, "boss")
    with auth.db() as db:
        user = acc.session_user(db, owner)
        assert user is not None
        studio = acc.register_firm(db, user, "Искра", "electric")
        repo.create_project(db, studio.id, "Кв")
        sid = str(studio.id)
    client.cookies.set(COOKIE, owner)
    assert client.get("/api/auth/me").json()["plan"] == "free"
    assert client.get("/api/projects").json()[0]["plan"] == "free"
    # The studio does not set its own plan: the admin routes are the superuser's
    assert client.put(f"/api/admin/studios/{sid}/plan", json={"plan": "pro"}).status_code == 403
    client.cookies.set(COOKIE, boss)
    r = client.put(f"/api/admin/studios/{sid}/plan", json={"plan": "pro"})
    assert r.status_code == 200 and r.json()["plan"] == "pro"
    assert client.put(f"/api/admin/studios/{sid}/plan", json={"plan": "x"}).status_code == 409
    assert client.get("/api/admin/studios").json()[0]["plan"] == "pro"
    client.cookies.set(COOKIE, owner)
    assert client.get("/api/auth/me").json()["plan"] == "pro"
    assert client.get("/api/projects").json()[0]["plan"] == "pro"
    with auth.db() as db:
        assert db.scalar(select(Studio.plan).where(Studio.name == "Искра")) == "pro"


def test_free_withholds_invites_and_personal_withholds_review(db: Session) -> None:
    """acc.withheld: on free nobody but a superuser invites; in «Мой ремонт» nobody but a
    superuser accepts answers (decisions 7 and 8 of docs/my-renovation-launch.md)."""
    firm = repo.create_studio(db, "Искра")
    personal = Studio(name="Мой", kind="personal")
    db.add(personal)
    db.flush()
    in_firm, at_home = (
        repo.create_project(db, firm.id, "Кв"),
        repo.create_project(db, personal.id, "Д"),
    )
    db.flush()
    db.refresh(firm)
    db.refresh(personal)
    assert acc.withheld("owner", in_firm) == {"invite"}
    assert acc.withheld("owner", at_home) == {"invite", "review"}
    assert (
        acc.withheld("superuser", at_home) == frozenset() and acc.withheld("owner", None) == set()
    )
    assert acc.allowed("owner", "answer", at_home) and not acc.allowed("owner", "review", at_home)
    assert acc.allowed("superuser", "review", at_home)
    firm.plan = personal.plan = "pro"
    assert acc.allowed("owner", "invite", in_firm) and acc.allowed("owner", "review", in_firm)
    assert acc.withheld("owner", at_home) == {"review"}  # pro or not, the operator accepts
    user, boss = (
        AppUser(email="u@example.com"),
        AppUser(email=BOSS, is_superuser=True, is_active=True),
    )
    assert plans.can_invite(user, firm) and plans.can_invite(boss, personal)
    firm.plan = "free"
    assert not plans.can_invite(user, firm) and plans.can_invite(boss, firm)
    with pytest.raises(plans.PlanRequired, match="платной версии"):
        plans.check_invite(user, firm)


def test_studio_invites_are_closed_on_free(pg: Engine, tmp_path: Path) -> None:
    """«Команда и доступ» of a free firm: both invites are 403 plan_required and nothing is
    written; the project card says can.invite false; on pro all of it opens."""
    auth = Auth(AuthConfig(SECRET, "http://t", superusers=(BOSS,)), make_sessions(pg))
    (tmp_path / "market").mkdir()
    client = TestClient(create_viewer(tmp_path / "market", auth, LocalObjectStore(tmp_path / "s")))
    owner = _login(auth, "owner")
    with auth.db() as db:
        user = acc.session_user(db, owner)
        assert user is not None
        studio = acc.register_firm(db, user, "Искра", "electric")
        pid = str(repo.create_project(db, studio.id, "Кв").id)
        sid = studio.id
    client.cookies.set(COOKIE, owner)
    staff = client.post("/api/studio/invites", json={"role": "installer"})
    assert staff.status_code == 403
    assert staff.json() == {"detail": "Приглашения — в платной версии", "code": "plan_required"}
    project = client.post(f"/api/studio/projects/{pid}/invites", json={"role": "client"})
    assert project.status_code == 403 and project.json()["code"] == plans.PLAN_REQUIRED
    assert client.get("/api/studio/access").json()["me"]["can_invite"] is False
    assert client.get(f"/api/projects/{pid}").json()["can"]["invite"] is False
    with auth.db() as db:
        assert db.scalar(select(AuditEvent).where(AuditEvent.action == "invite")) is None
        db.get_one(Studio, sid).plan = "pro"
    assert client.post("/api/studio/invites", json={"role": "installer"}).status_code == 200
    r = client.post(f"/api/studio/projects/{pid}/invites", json={"role": "client"})
    assert r.status_code == 200
    assert client.get(f"/api/projects/{pid}").json()["can"]["invite"] is True
