"""Deleting personal data (service/erasure.py): the admin deletes a project's sources
(DELETE /api/admin/projects/{id}/sources), a person deletes their own account (DELETE
/api/auth/me) — only their own data goes, the schema lets nothing block it."""

from __future__ import annotations

import uuid
from pathlib import Path

import pytest
from sqlalchemy import Engine, func, select, text

from floorplan_engine.service import erasure
from floorplan_engine.service.api.auth import COOKIE
from floorplan_engine.service.db import access as acc
from floorplan_engine.service.db import repositories as repo
from floorplan_engine.service.db.models import (
    AppUser,
    AuditEvent,
    EmailCode,
    FactsPage,
    Feedback,
    Membership,
    ModelVersion,
    OAuthAccount,
    Project,
    Source,
    Studio,
    UserSession,
)
from floorplan_engine.service.db.setup_talk import TalkLine, set_setup_talk
from floorplan_engine.service.objects import project_prefix, sources_prefix
from tests.service.test_uploads import URL, Env, _model

# Deleting these rows must never be refused by a reference to them
ERASED_TABLES = ("app_user", "studio", "project", "source")


@pytest.fixture
def env(pg: Engine, tmp_path: Path) -> Env:
    return Env(pg, tmp_path)


def test_nothing_blocks_deleting_a_user_a_space_a_project_or_a_source(pg: Engine) -> None:
    """Every foreign key to the erased tables, as the migrations made it: CASCADE or SET NULL —
    a NO ACTION one would make the deletion fail on a real database."""
    with pg.connect() as conn:
        rows = conn.execute(
            text(
                "SELECT conrelid::regclass::text, confrelid::regclass::text, confdeltype "
                "FROM pg_constraint WHERE contype = 'f'"
            )
        ).all()
    blocking = [
        (t, ref, rule) for t, ref, rule in rows if ref in ERASED_TABLES and rule not in "cn"
    ]
    assert blocking == []
    assert any(ref == "app_user" for _, ref, _ in rows)


def _dir(env: Env, prefix: str) -> Path:
    return env.store.root / prefix


def test_admin_deletes_the_sources_and_keeps_the_model(env: Env) -> None:
    token, boss = env.login("ann"), env.login("boss", kind=None)
    pid = env.upload(token).json()["id"]
    _model(env, pid)
    project_id = uuid.UUID(pid)
    with env.auth.db() as db:
        source = db.scalar(select(Source).where(Source.project_id == project_id))
        assert source is not None
        db.add(
            FactsPage(
                source_id=source.id, page=1, algo_version="t", adapter="vector", unit="mm", facts={}
            )
        )
    assert _dir(env, sources_prefix(project_id)).is_dir()
    url = f"/api/admin/projects/{pid}/sources"
    assert env.act(token).delete(url).status_code == 403  # the admin's only
    assert (
        env.act(boss).get(f"/api/admin/projects/{pid}").json()["sources"][0]["name"] == "plan.pdf"
    )
    r = env.act(boss).delete(url)
    assert r.status_code == 200 and r.json() == {"deleted": 1}
    assert not _dir(env, sources_prefix(project_id)).exists()
    assert env.act(boss).get(f"/api/admin/projects/{pid}").json()["sources"] == []
    assert env.act(boss).get(f"{URL}/{pid}").json()["sources"] == []
    with env.auth.db() as db:
        assert db.scalar(select(func.count()).select_from(Source)) == 0
        assert db.scalar(select(func.count()).select_from(FactsPage)) == 0
        assert repo.latest_model(db, project_id) is not None  # the model and the build stay
        event = db.scalar(select(AuditEvent).where(AuditEvent.action == "admin_sources_delete"))
        assert event is not None and event.payload == {"files": 1}
        assert event.project_id == project_id
    assert env.act(boss).get(f"{URL}/{pid}/sheets").status_code == 200
    assert env.act(boss).delete(url).json() == {"deleted": 0}  # again: nothing left
    assert env.act(boss).delete(f"/api/admin/projects/{uuid.uuid4()}/sources").status_code == 404


def _user(env: Env, token: str) -> AppUser:
    with env.auth.db() as db:
        user = acc.session_user(db, token)
        assert user is not None
        db.expunge(user)
        return user


def test_a_person_deletes_their_account_and_only_their_data(env: Env) -> None:
    ann, bob, boss = env.login("ann"), env.login("bob"), env.login("boss", kind=None)
    ann_pid, bob_pid = env.upload(ann).json()["id"], env.upload(bob).json()["id"]
    _model(env, ann_pid)
    ann_user, bob_user = _user(env, ann), _user(env, bob)
    with env.auth.db() as db:
        db.add(EmailCode(email="ann@example.com", code_hash="x", expires_at=acc.now()))
        db.add(Feedback(user_id=ann_user.id, author_label="ann@example.com", kind="bug", text="t"))
    client = env.act(ann)
    wrong = client.request("DELETE", "/api/auth/me", json={"confirm": "bob@example.com"})
    assert wrong.status_code == 422
    assert client.request("DELETE", "/api/auth/me", json={}).status_code == 422
    r = client.request("DELETE", "/api/auth/me", json={"confirm": " ANN@example.com "})
    assert r.status_code == 204
    assert COOKIE in r.headers.get("set-cookie", "")  # the cookie is cleared
    assert client.get("/api/auth/me").json()["user"] is None  # the session is gone
    assert not _dir(env, project_prefix(uuid.UUID(ann_pid))).exists()
    assert _dir(env, project_prefix(uuid.UUID(bob_pid))).is_dir()  # another person's files stay
    with env.auth.db() as db:
        assert db.get(AppUser, ann_user.id) is None
        assert db.get(Project, uuid.UUID(ann_pid)) is None
        versions = select(func.count()).where(ModelVersion.project_id == uuid.UUID(ann_pid))
        assert db.scalar(versions) == 0
    with env.auth.db() as db:
        for model in (UserSession, OAuthAccount, Membership):
            assert db.scalar(select(func.count()).where(model.user_id == ann_user.id)) == 0
        assert db.scalar(select(func.count()).select_from(EmailCode)) == 0
        assert (
            db.scalar(select(func.count()).select_from(Studio).where(Studio.kind == "personal"))
            == 1
        )
        assert db.get(AppUser, bob_user.id) is not None
        assert db.get(Project, uuid.UUID(bob_pid)) is not None
        feedback = db.scalar(select(Feedback))
        assert feedback is not None and feedback.user_id is None
        assert feedback.author_label == erasure.DELETED_LABEL
        # The journal stays, without the link; the deletion itself has no address in it
        consent = db.scalars(select(AuditEvent).where(AuditEvent.action == "upload_consent")).all()
        assert len(consent) == 2 and {e.user_id for e in consent} == {None, bob_user.id}
        gone = db.scalar(select(AuditEvent).where(AuditEvent.action == "account_delete"))
        assert gone is not None and gone.user_id is None
        assert gone.payload == {
            "user_id": str(ann_user.id), "space": "personal", "projects": 1, "files": 1
        }  # fmt: skip
        assert "ann@" not in str(gone.payload)
    assert env.act(boss).get(f"{URL}/{bob_pid}").status_code == 200


def test_a_busy_firm_owner_and_a_superuser_are_refused(env: Env) -> None:
    owner, boss = env.login("firm", "pro"), env.login("boss", kind=None)
    worker = env.login("worker", kind=None)
    with env.auth.db() as db:
        user = acc.session_user(db, owner)
        studio = acc.own_studio(db, user) if user is not None else None
        hand = acc.session_user(db, worker)
        assert studio is not None and hand is not None
        db.add(Membership(studio_id=studio.id, user_id=hand.id, role="installer"))
        hand.account_type = "pro"
        studio_id = studio.id
    r = env.act(owner).request("DELETE", "/api/auth/me", json={"confirm": "firm@example.com"})
    assert r.status_code == 409 and r.json()["detail"] == erasure.FIRM_BUSY
    r = env.act(boss).request("DELETE", "/api/auth/me", json={"confirm": "boss@example.com"})
    assert r.status_code == 409
    # An employee leaves; the firm stays — and then its owner, alone and without projects, too
    r = env.act(worker).request("DELETE", "/api/auth/me", json={"confirm": "worker@example.com"})
    assert r.status_code == 204
    with env.auth.db() as db:
        assert db.get(Studio, studio_id) is not None
    r = env.act(owner).request("DELETE", "/api/auth/me", json={"confirm": "firm@example.com"})
    assert r.status_code == 204
    with env.auth.db() as db:
        assert db.get(Studio, studio_id) is None


def test_the_setup_talk_of_a_studio_client_goes_with_the_account(env: Env) -> None:
    """The setup chat (project.setup_talk) holds the client's words: deleting their account
    clears it in the studio's project, which itself stays; another project's talk stays."""
    owner, client = env.login("firm", "pro"), env.login("cli", kind=None)
    talk: list[TalkLine] = [{"who": "client", "text": "Натяжной потолок"}]
    with env.auth.db() as db:
        firm_owner = acc.session_user(db, owner)
        assert firm_owner is not None
        mine = acc.create_project_for(db, firm_owner, "Кв 1", "kv1")
        other = acc.create_project_for(db, firm_owner, "Кв 2", "kv2")
        invite = acc.create_invite(db, firm_owner, "client", project=mine)
        set_setup_talk(db, mine, talk)
        set_setup_talk(db, other, talk)
        ids = mine.id, other.id
    with env.auth.db() as db:
        user = acc.session_user(db, client)
        assert user is not None
        acc.accept_invite(db, user, invite)
    r = env.act(client).request("DELETE", "/api/auth/me", json={"confirm": "cli@example.com"})
    assert r.status_code == 204
    with env.auth.db() as db:
        kept, untouched = db.get_one(Project, ids[0]), db.get_one(Project, ids[1])
        assert kept.setup_talk is None
        assert untouched.setup_talk is not None
        assert untouched.setup_talk[0]["text"] == talk[0]["text"]


def test_a_telegram_account_confirms_with_its_phone(env: Env) -> None:
    token = env.login("tg", email=False)
    client = env.act(token)
    assert (
        client.request("DELETE", "/api/auth/me", json={"confirm": "0501112233"}).status_code == 422
    )
    assert (
        client.request("DELETE", "/api/auth/me", json={"confirm": "+380501112233"}).status_code
        == 204
    )


def test_confirmed() -> None:
    user = AppUser(email="a@example.com", phone="+380501112233")
    assert erasure.confirmed(user, "A@Example.com") and erasure.confirmed(user, "+380501112233")
    assert not erasure.confirmed(user, "") and not erasure.confirmed(user, "b@example.com")
    assert not erasure.confirmed(AppUser(), "")
