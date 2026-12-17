"""Upload without an account (service/db/guest_upload.py, POST /api/intake): files and an e-mail in,
an access code out; the code opens the waiting project and takes more files; the letters carry the
code; the open page is limited."""

from __future__ import annotations

from pathlib import Path
from typing import Any

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import Engine, select

from floorplan_engine.service.api import uploads
from floorplan_engine.service.db import access as acc
from floorplan_engine.service.db import access_codes as codes
from floorplan_engine.service.db import guest_upload as gu
from floorplan_engine.service.db import intake_queue as iq
from floorplan_engine.service.db.models import AccessCode, AppUser, AuditEvent, Membership, Project
from tests.service.test_uploads import PDF, PNG, URL, Env

GUEST = "/api/intake"
MAIL = "ann@example.com"


@pytest.fixture
def env(pg: Engine, tmp_path: Path) -> Env:
    return Env(pg, tmp_path)


def send(client: TestClient, **form: Any) -> Any:
    files = form.pop("files", [("files", ("plan.pdf", PDF, "application/pdf"))])
    data = {"name": "Квартира", "email": MAIL, "consent": "true", "lang": "uk", **form}
    return client.post(GUEST, data=data, files=files)


def test_a_guest_gets_a_code_that_opens_the_waiting_project(env: Env) -> None:
    r = send(env.client, email=" Ann@Example.com ")
    assert r.status_code == 201, r.text
    got = r.json()
    assert got["email"] == MAIL and got["mailed"] is True
    assert got["project"].startswith(iq.SLUG_PREFIX) and len(got["code"]) == 9

    # Logged in at once; the same code lets another browser in
    for fresh in (False, True):
        if fresh:
            env.client.cookies.clear()
            assert env.client.get(URL).status_code == 401
            entered = env.client.post("/api/auth/code", json={"code": got["code"]})
            assert entered.json() == {"ok": True, "project": got["project"]}
        me = env.client.get("/api/auth/me").json()
        assert me["code"] == {"project": got["project"], "name": "Квартира", "email": MAIL}
        assert me["user"] is None and me["upload"] is True
        assert [p["intake_status"] for p in env.client.get(URL).json()] == ["queued"]
        sheets = env.client.get(f"{URL}/{got['project']}/sheets")
        assert sheets.status_code == 409 and sheets.json()["code"] == iq.PENDING_CODE

    letters = {m[0]: m for m in env.mail.sent}
    assert got["code"] in letters[MAIL][1] and got["code"] in letters[MAIL][2]
    assert "Квартира" not in "".join(letters[MAIL])  # nobody verified the address: no free text
    assert MAIL in letters["op@example.com"][2] and got["code"] not in letters["op@example.com"][2]


def test_the_email_ties_the_project_to_no_account(env: Env) -> None:
    token = env.login("ann")  # an account with the same e-mail
    env.client.cookies.clear()
    key = send(env.client).json()["project"]
    with env.auth.db() as db:
        project = acc.project_by_slug(db, key)
        assert project is not None and project.studio.kind == "personal"
        members = select(Membership).where(Membership.studio_id == project.studio_id)
        assert db.scalar(members) is None
        assert len(list(db.scalars(select(AppUser)))) == 1
        row = db.scalar(select(AccessCode).where(AccessCode.project_id == project.id))
        assert row is not None and row.role == "client_code" and row.label == "Замовник"
        actions = set(
            db.scalars(select(AuditEvent.action).where(AuditEvent.project_id == project.id))
        )
        assert {"project_create", "upload_consent", "code_issue"} <= actions
    assert env.act(token).get(URL).json() == []
    assert env.client.get(f"{URL}/{key}").status_code == 404


def test_needs_input_takes_more_files_by_the_code_only(env: Env) -> None:
    got = send(env.client).json()
    more = [("files", ("photo.png", PNG, "image/png"))]
    assert env.client.post(f"{URL}/{got['project']}/sources", files=more).status_code == 409
    with env.auth.db() as db:
        project = acc.project_by_slug(db, got["project"])
        assert project is not None
        pid = str(project.id)
        viewer = codes.issue_code(db, project)  # a view code adds nothing
    boss = env.login("boss", None)
    env.mail.sent.clear()
    status = {"status": "needs_input", "reason": "Нужен PDF"}
    r = env.act(boss).put(f"/api/admin/projects/{pid}/intake", json=status)
    assert r.status_code == 200, r.text
    (letter,) = [m for m in env.mail.sent if m[0] == MAIL]
    assert "Нужен PDF" in letter[2] and got["code"] in letter[2] and "Відкрийте" in letter[2]
    (row,) = env.client.get("/api/admin/intake").json()
    assert row["owner"] is None and row["contact_email"] == MAIL

    env.client.cookies.clear()
    env.client.post("/api/auth/code", json={"code": viewer})
    assert env.client.get("/api/auth/me").json()["code"]["email"] is None
    assert env.client.post(f"{URL}/{got['project']}/sources", files=more).status_code == 403
    env.client.post("/api/auth/code", json={"code": got["code"]})
    r = env.client.post(f"{URL}/{got['project']}/sources", files=more)
    assert r.status_code == 200 and r.json()["intake_status"] == "queued"


@pytest.mark.parametrize(
    ("form", "status", "word"),
    [
        ({"email": "ann"}, 422, "почты"),
        ({"email": ""}, 422, "почты"),
        ({"consent": ""}, 422, "consent"),
        ({"name": " "}, 422, "name"),
        ({"files": [("files", ("a.dwg", b"x", "x/y"))]}, 415, "a.dwg"),
    ],
)
def test_a_refused_upload_leaves_nothing(
    env: Env, form: dict[str, Any], status: int, word: str
) -> None:
    r = send(env.client, **form)
    assert r.status_code == status and word in r.json()["detail"]
    with env.auth.db() as db:
        assert db.scalar(select(Project)) is None
    assert env.mail.sent == [] and env.client.get(URL).status_code == 401


def test_a_logged_in_person_uploads_in_their_own_space(env: Env) -> None:
    assert send(env.act(env.login("ann"))).status_code == 409


def test_limits(env: Env, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(gu, "EMAIL_DAILY", 1)
    monkeypatch.setattr(gu, "TOTAL_DAILY", 2)
    assert send(env.client).status_code == 201
    again = send(env.client)
    assert again.status_code == 429 and "почты" in again.json()["detail"]
    assert send(env.client, email="b@example.com").status_code == 201
    assert send(env.client, email="c@example.com").status_code == 429
    monkeypatch.setattr(gu, "UPLOAD_MAX_BYTES", 10)
    assert send(env.client, email="d@example.com").status_code == 413
    monkeypatch.setattr(uploads, "GUEST_BODY_MAX", 10)
    assert send(env.client, email="d@example.com").status_code == 413
    for _ in range(uploads.GUEST_TRIES):
        last = send(env.client, email="")
    assert last.status_code == 429 and "через час" in last.json()["detail"]


def test_a_revoked_code_is_not_sent(env: Env) -> None:
    got = send(env.client).json()
    with env.auth.db() as db:
        project = acc.project_by_slug(db, got["project"])
        assert project is not None
        assert gu.live_code(db, project) == got["code"]
        codes.revoke_code(db, project, str(codes.list_codes(db, project)[0].id))
        assert gu.live_code(db, project) is None
        fresh = codes.issue_code(db, project, role="client_code")
        codes.issue_code(db, project)  # a view code is not the client's
        assert gu.live_code(db, project) == fresh
