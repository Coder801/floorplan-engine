"""Team and access of a studio (service/db/studio_access.py, service/api/studio_access.py): only
the owner or a designer of a firm gets in; staff invites and roles, project invites with a term
of 7/30/90 days or none, terms, access codes and revoking keep the access rules, stay inside the
caller's studio (another studio's ids — 404) and land in the audit log with the studio user as
author. An expired project member loses the project everywhere."""

from __future__ import annotations

import uuid
from datetime import datetime, timedelta
from pathlib import Path
from typing import Any

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import Engine, select

from floorplan_engine.service.api.auth import COOKIE, Auth, AuthConfig
from floorplan_engine.service.api.viewer import create_viewer
from floorplan_engine.service.db import access as acc
from floorplan_engine.service.db import admin as adm
from floorplan_engine.service.db import studio_access as sa
from floorplan_engine.service.db import work
from floorplan_engine.service.db.models import AppUser, AuditEvent, Project, ProjectMember
from floorplan_engine.service.db.session import make_sessions

SECRET = "x" * 40
BOSS = "boss@example.com"


@pytest.fixture
def auth(pg: Engine) -> Auth:
    return Auth(AuthConfig(SECRET, "http://t", superusers=(BOSS,)), make_sessions(pg))


def _login(auth: Auth, sub: str, invite: str | None = None) -> str:
    email = BOSS if sub == "boss" else f"{sub}@example.com"
    info = {"sub": sub, "email": email, "email_verified": True, "name": sub}
    token, error = auth._finish_login(info, invite, "pytest")
    assert error is None, error
    return token


def _client(auth: Auth, tmp_path: Path, token: str | None) -> TestClient:
    client = TestClient(create_viewer(tmp_path, auth))
    if token is not None:
        client.cookies.set(COOKIE, token)
    return client


def _id(auth: Auth, token: str) -> str:
    with auth.db() as db:
        user = acc.session_user(db, token)
        assert user is not None
        return str(user.id)


def _invite_token(url: str) -> str:
    assert url.startswith("http://t/?invite=")
    return url.split("=", 1)[1]


class Firm:
    """A firm "Искра" with an owner, a designer, an installer and two projects; another firm
    "Другая" with its own project."""

    def __init__(self, auth: Auth, tmp_path: Path) -> None:
        self.auth, self.tmp = auth, tmp_path
        self.owner = _login(auth, "owner")
        rival = _login(auth, "rival")
        with auth.db() as db:
            o, r = acc.session_user(db, self.owner), acc.session_user(db, rival)
            assert o is not None and r is not None
            firm = acc.register_firm(db, o, "Искра", "electric")
            firm.plan = "pro"  # invites are closed on free (plans.check_invite)
            self.studio = str(firm.id)
            self.p1 = str(acc.create_project_for(db, o, "Кв 1", "kv1").id)
            self.p2 = str(acc.create_project_for(db, o, "Кв 2", "kv2").id)
            acc.register_firm(db, r, "Другая", "design").plan = "pro"
            self.rival_project = str(acc.create_project_for(db, r, "Чужая", "alien").id)
            designer = acc.create_invite(db, o, "designer", studio=firm)
            installer = acc.create_invite(db, o, "installer", studio=firm)
        self.rival = rival
        self.designer = _login(auth, "designer", designer)
        self.installer = _login(auth, "installer", installer)

    def client(self, token: str | None) -> TestClient:
        return _client(self.auth, self.tmp, token)


@pytest.fixture
def firm(auth: Auth, tmp_path: Path) -> Firm:
    return Firm(auth, tmp_path)


def _member(view: dict[str, Any], project_id: str, user_id: str) -> dict[str, Any]:
    project = next(p for p in view["projects"] if p["id"] == project_id)
    member: dict[str, Any] = next(m for m in project["members"] if m["user"]["id"] == user_id)
    return member


def _days_left(iso: object) -> float:
    assert isinstance(iso, str)
    return (datetime.fromisoformat(iso) - acc.now()) / timedelta(days=1)


def test_only_owner_and_designer_get_in(auth: Auth, firm: Firm) -> None:
    assert firm.client(None).get("/api/studio/access").status_code == 401
    owner = firm.client(firm.owner).get("/api/studio/access")
    assert owner.status_code == 200
    body = owner.json()
    assert body["studio"] == {"id": firm.studio, "name": "Искра"}
    assert body["me"] == {"id": _id(auth, firm.owner), "role": "owner", "can_invite": True}
    assert [m["role"] for m in body["members"]] == ["owner", "designer", "installer"]
    assert set(body["members"][0]["user"]) == {"id", "name", "email", "phone"}
    assert [p["slug"] for p in body["projects"]] == ["kv1", "kv2"]  # only this studio's
    assert {i["state"] for i in body["invites"]} == {"accepted"}
    assert body["invites"][0]["by"] == "owner" and body["invites"][0]["project"] is None
    designer = firm.client(firm.designer).get("/api/studio/access")
    assert designer.status_code == 200 and designer.json()["me"]["role"] == "designer"

    assert firm.client(firm.installer).get("/api/studio/access").status_code == 403
    assert firm.client(firm.installer).post("/api/studio/invites", json={}).status_code == 403
    boss = _login(auth, "boss")  # a superuser outside a studio has the admin
    assert firm.client(boss).get("/api/studio/access").status_code == 403
    personal = _login(auth, "flat")
    with auth.db() as db:
        flat = acc.session_user(db, personal)
        assert flat is not None
        acc.set_account_type(db, flat, "client")
    assert firm.client(personal).get("/api/studio/access").status_code == 403

    me = {t: firm.client(t).get("/api/auth/me").json()["user"]["access"] for t in (
        firm.owner, firm.designer, firm.installer, boss, personal)}  # fmt: skip
    assert list(me.values()) == [True, True, False, False, False]


def test_staff_invites_and_roles(auth: Auth, firm: Firm) -> None:
    owner, designer = firm.client(firm.owner), firm.client(firm.designer)
    owner_id, designer_id = _id(auth, firm.owner), _id(auth, firm.designer)
    installer_id = _id(auth, firm.installer)

    url = designer.post("/api/studio/invites", json={"role": "designer", "email": "n@x.io"})
    assert url.status_code == 200
    _login(auth, "newbie", _invite_token(url.json()["url"]))
    roles = {
        m["user"]["name"]: m["role"] for m in owner.get("/api/studio/access").json()["members"]
    }
    assert roles["newbie"] == "designer"
    assert owner.post("/api/studio/invites", json={"role": "owner"}).status_code == 422

    r = designer.patch(f"/api/studio/members/{installer_id}", json={"role": "designer"})
    assert r.status_code == 200
    assert {m["user"]["id"]: m["role"] for m in r.json()["members"]}[installer_id] == "designer"
    assert owner.patch(
        f"/api/studio/members/{designer_id}", json={"role": "owner"}
    ).status_code == (
        422  # the owner role is not granted here
    )
    demote = designer.patch(f"/api/studio/members/{owner_id}", json={"role": "installer"})
    assert demote.status_code == 409 and "владельца" in demote.json()["detail"]
    assert designer.delete(f"/api/studio/members/{owner_id}").status_code == 409
    last = owner.patch(f"/api/studio/members/{owner_id}", json={"role": "designer"})
    assert last.status_code == 409 and "владелец" in last.json()["detail"]
    assert owner.delete(f"/api/studio/members/{owner_id}").status_code == 409

    rival_id = _id(auth, firm.rival)
    assert owner.delete(f"/api/studio/members/{rival_id}").status_code == 404
    assert owner.delete("/api/studio/members/not-an-id").status_code == 404
    gone = owner.delete(f"/api/studio/members/{installer_id}")
    assert gone.status_code == 200
    assert installer_id not in {m["user"]["id"] for m in gone.json()["members"]}


def test_project_invites_with_terms(auth: Auth, firm: Firm) -> None:
    owner = firm.client(firm.owner)
    base = f"/api/studio/projects/{firm.p1}"
    bad = owner.post(f"{base}/invites", json={"role": "installer", "access_days": 10})
    assert bad.status_code == 422
    assert owner.post(f"{base}/invites", json={"role": "designer"}).status_code == 422

    url = owner.post(f"{base}/invites", json={"role": "client", "access_days": 30}).json()["url"]
    flat = _login(auth, "flat", _invite_token(url))
    flat_id = _id(auth, flat)
    view = owner.get("/api/studio/access").json()
    member = _member(view, firm.p1, flat_id)
    assert member["role"] == "client" and member["state"] == "active"
    assert 29.9 < _days_left(member["expires"]) <= 30
    invite = next(i for i in view["invites"] if i["project"] is not None)
    assert invite["access_days"] == 30 and invite["state"] == "accepted"
    assert invite["project"] == {"id": firm.p1, "name": "Кв 1"}

    url = owner.post(f"{base}/invites", json={"role": "installer"}).json()["url"]
    fitter_id = _id(auth, _login(auth, "fitter", _invite_token(url)))
    assert _member(owner.get("/api/studio/access").json(), firm.p1, fitter_id)["expires"] is None

    for days in (7, 90):
        r = owner.patch(f"{base}/members/{fitter_id}", json={"access_days": days})
        assert r.status_code == 200
        assert days - 0.1 < _days_left(_member(r.json(), firm.p1, fitter_id)["expires"]) <= days
    r = owner.patch(f"{base}/members/{fitter_id}", json={"access_days": None})
    assert _member(r.json(), firm.p1, fitter_id)["expires"] is None
    assert owner.patch(f"{base}/members/{fitter_id}", json={"access_days": 5}).status_code == 422
    assert owner.patch(
        f"{base}/members/{_id(auth, firm.designer)}", json={"access_days": 7}
    ).status_code == (
        404  # not a project member
    )
    removed = owner.delete(f"{base}/members/{fitter_id}")
    assert removed.status_code == 200
    assert {m["user"]["id"] for m in removed.json()["projects"][0]["members"]} == {flat_id}

    with auth.db() as db:  # the admin sees the term and the invite's term
        project = db.get(Project, uuid.UUID(firm.p1))
        assert project is not None
        detail = adm.project_detail(db, project)
        assert detail["members"][0]["expires"] is not None
        assert {i["access_days"] for i in detail["invites"]} == {30, None}
        user = db.get(AppUser, uuid.UUID(flat_id))
        assert user is not None
        assert adm.user_detail(db, user)["projects"][0]["expires"] is not None


def test_expired_member_loses_project(auth: Auth, firm: Firm) -> None:
    owner = firm.client(firm.owner)
    base = f"/api/studio/projects/{firm.p1}"
    url = owner.post(f"{base}/invites", json={"role": "client", "access_days": 7}).json()["url"]
    flat = _login(auth, "flat", _invite_token(url))
    url = owner.post(f"{base}/invites", json={"role": "installer", "access_days": 7}).json()["url"]
    fitter = _login(auth, "fitter", _invite_token(url))
    flat_id, fitter_id = _id(auth, flat), _id(auth, fitter)

    def sees(token: str) -> tuple[str | None, set[str], set[str]]:
        with auth.db() as db:
            user = acc.session_user(db, token)
            project = acc.project_by_slug(db, "kv1")
            who = acc.Principal(user)
            return (
                acc.project_role(db, who, project),
                {p.slug or "" for p in db.scalars(acc.visible_projects(db, who))},
                acc.visible_slugs(db, who, ["kv1", "kv2"]),
            )

    assert sees(flat) == ("client", {"kv1"}, {"kv1"})
    with auth.db() as db:
        for row in db.scalars(select(ProjectMember)):
            row.expires_at = acc.now() - timedelta(minutes=1)
    assert sees(flat) == (None, set(), set())
    assert sees(fitter) == (None, set(), set())
    assert firm.client(flat).get("/api/projects/kv1/meta").status_code == 404
    with auth.db() as db:
        project = acc.project_by_slug(db, "kv1")
        assert project is not None
        names = {u.name for u in work.assignees(db, project)}
        assert "fitter" not in names and "owner" in names
        user = acc.session_user(db, flat)
        assert user is not None
        assert acc.client_projects(db, user) == 1  # expired still holds the one-project limit
    member = _member(owner.get("/api/studio/access").json(), firm.p1, flat_id)
    assert member["state"] == "expired"
    again = owner.post(f"/api/studio/projects/{firm.p2}/invites", json={"role": "client"}).json()[
        "url"
    ]
    with auth.db() as db:
        user = acc.session_user(db, flat)
        assert user is not None
        with pytest.raises(acc.AccessError, match="уже есть проект"):
            acc.accept_invite(db, user, _invite_token(again))

    extended = owner.patch(f"{base}/members/{fitter_id}", json={"access_days": 30})
    assert _member(extended.json(), firm.p1, fitter_id)["state"] == "active"
    assert sees(fitter)[0] == "installer"


def test_codes_and_invite_revoke(auth: Auth, firm: Firm) -> None:
    designer = firm.client(firm.designer)
    base = f"/api/studio/projects/{firm.p2}"
    r = designer.post(f"{base}/codes", json={"label": "Иван", "role": "client_code", "days": 30})
    assert r.status_code == 200
    code = r.json()["code"]
    assert designer.post(f"{base}/codes", json={"label": "x", "days": 365}).status_code == 422
    assert designer.post(f"{base}/codes", json={"label": "x"}).status_code == 422
    view = designer.get("/api/studio/access").json()
    row = next(p for p in view["projects"] if p["id"] == firm.p2)["codes"][0]
    assert set(row) == {"id", "label", "role", "created", "expires", "state", "code"}
    assert row["code"] == code and row["role"] == "client_code" and row["state"] == "active"
    assert 29.9 < _days_left(row["expires"]) <= 30
    revoked = designer.delete(f"{base}/codes/{row['id']}").json()
    row = next(p for p in revoked["projects"] if p["id"] == firm.p2)["codes"][0]
    assert row["state"] == "revoked" and row["code"] is None
    other = f"/api/studio/projects/{firm.p1}/codes/{row['id']}"
    assert designer.delete(other).status_code == 404  # the code is of another project

    designer.post(f"{base}/invites", json={"role": "installer", "email": "i@x.io"})
    invite = designer.get("/api/studio/access").json()["invites"][0]
    assert (
        invite["state"] == "active" and invite["email"] == "i@x.io" and invite["by"] == "designer"
    )
    gone = designer.delete(f"/api/studio/invites/{invite['id']}")
    assert gone.status_code == 200 and gone.json()["invites"][0]["state"] == "revoked"
    accepted = next(i for i in gone.json()["invites"] if i["state"] == "accepted")
    assert designer.delete(f"/api/studio/invites/{accepted['id']}").status_code == 409


def test_other_studio_ids_are_404(auth: Auth, firm: Firm) -> None:
    owner, rival = firm.client(firm.owner), firm.client(firm.rival)
    alien = f"/api/studio/projects/{firm.rival_project}"
    assert owner.post(f"{alien}/invites", json={"role": "installer"}).status_code == 404
    assert owner.post(f"{alien}/codes", json={"days": 7}).status_code == 404
    assert (
        owner.patch(f"{alien}/members/{_id(auth, firm.rival)}", json={"access_days": 7}).status_code
        == 404
    )
    assert owner.delete(f"{alien}/members/{_id(auth, firm.rival)}").status_code == 404
    assert (
        owner.post("/api/studio/projects/not-an-id/invites", json={"role": "client"}).status_code
        == 404
    )
    code = rival.post(f"{alien}/codes", json={"days": 7}).json()["code"]
    assert code
    alien_view = rival.get("/api/studio/access").json()
    code_id = alien_view["projects"][0]["codes"][0]["id"]
    assert owner.delete(f"{alien}/codes/{code_id}").status_code == 404
    rival.post(f"{alien}/invites", json={"role": "installer"})
    invite_id = rival.get("/api/studio/access").json()["invites"][0]["id"]
    assert owner.delete(f"/api/studio/invites/{invite_id}").status_code == 404
    assert owner.delete("/api/studio/invites/not-an-id").status_code == 404
    assert all(i["id"] != invite_id for i in owner.get("/api/studio/access").json()["invites"])


def test_actions_are_in_audit_log(auth: Auth, firm: Firm) -> None:
    owner = firm.client(firm.owner)
    base = f"/api/studio/projects/{firm.p1}"
    url = owner.post(f"{base}/invites", json={"role": "installer", "access_days": 90}).json()["url"]
    fitter_id = _id(auth, _login(auth, "fitter", _invite_token(url)))
    owner.patch(f"{base}/members/{fitter_id}", json={"access_days": 7})
    owner.delete(f"{base}/members/{fitter_id}")
    owner.post(f"{base}/codes", json={"days": 7})
    code_id = owner.get("/api/studio/access").json()["projects"][0]["codes"][0]["id"]
    owner.delete(f"{base}/codes/{code_id}")
    owner.post(f"{base}/invites", json={"role": "client"})
    invite_id = owner.get("/api/studio/access").json()["invites"][0]["id"]
    owner.delete(f"/api/studio/invites/{invite_id}")
    installer_id = _id(auth, firm.installer)
    owner.patch(f"/api/studio/members/{installer_id}", json={"role": "designer"})
    owner.delete(f"/api/studio/members/{installer_id}")

    with auth.db() as db:
        author = uuid.UUID(_id(auth, firm.owner))
        rows = list(db.scalars(select(AuditEvent).where(AuditEvent.user_id == author)))
        actions = {r.action for r in rows}
        assert {
            "invite", "member_term", "admin_member_remove", "code_issue", "code_revoke",
            "admin_invite_revoke", "admin_member_role",
        } <= actions  # fmt: skip
        term = next(r for r in rows if r.action == "member_term")
        assert term.payload == {"user": fitter_id, "access_days": 7}
        invite = next(r for r in rows if r.action == "invite" and r.payload.get("access_days"))
        assert invite.payload["access_days"] == 90


def test_rules_in_db_layer(auth: Auth, firm: Firm) -> None:
    with auth.db() as db:
        owner = acc.session_user(db, firm.owner)
        assert owner is not None
        found = sa.manager(db, owner)
        assert found is not None
        studio, role = found
        assert role == "owner"
        with pytest.raises(acc.AccessError, match="только в проект"):
            acc.create_invite(db, owner, "installer", studio=studio, access_days=7)
        project = sa.project(db, studio, firm.p1)
        with pytest.raises(acc.AccessError, match="срок доступа"):
            acc.create_invite(db, owner, "installer", project=project, access_days=10)
        with pytest.raises(acc.AccessError, match="дизайнера или монтажника"):
            sa.invite_staff(db, owner, studio, "owner", None)
        with pytest.raises(acc.AccessError, match="владельца здесь не назначают"):
            sa.set_staff_role(db, owner, studio, str(owner.id), "owner")
        with pytest.raises(acc.AccessError, match="срок доступа"):
            sa.set_term(db, owner, project, str(owner.id), 3)
        with pytest.raises(acc.AccessError, match="срок кода"):
            sa.issue_code(db, owner, project, "", "viewer", 3)
        with pytest.raises(acc.AccessError, match="320"):
            sa.invite_staff(db, owner, studio, "designer", "a" * 321)
        owner.is_active = False
        assert sa.manager(db, owner) is None
