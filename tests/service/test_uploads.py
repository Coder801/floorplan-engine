"""Upload in «Мой ремонт» (service/api/uploads.py) and the whole intake flow over the API: a client
uploads a design project with consent, the operator is told, the person sees the card and not the
sheets until the project is published; files are added only while the project waits for data;
the admin's queue and status; a person's answer in a thread tells the operator."""

from __future__ import annotations

import uuid
from pathlib import Path
from typing import Any

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import Engine, select

from floorplan_engine.service import project_store as ps
from floorplan_engine.service.api.auth import COOKIE, Auth, AuthConfig
from floorplan_engine.service.api.viewer import create_viewer
from floorplan_engine.service.db import access as acc
from floorplan_engine.service.db import intake_queue as iq
from floorplan_engine.service.db import repositories as repo
from floorplan_engine.service.db.models import AuditEvent, OAuthAccount, Project, Source
from floorplan_engine.service.db.session import make_sessions
from floorplan_engine.service.objects import LocalObjectStore
from tests.electrical.test_variants import _project
from tests.service.test_feedback import Mailbox
from tests.service.test_telegram_login import FakeBot
from tests.service.test_viewer_threads import INTAKE

SECRET = "x" * 40
BOSS = "boss@example.com"
PDF = b"%PDF-1.7\n" + b"0" * 64
PNG = b"\x89PNG\r\n\x1a\n" + b"0" * 32
URL = "/api/projects"


class Env:
    """The viewer on the database with a mailbox and a fake bot; the operator (superuser) is told
    in chat 77 and by e-mail."""

    def __init__(self, pg: Engine, tmp_path: Path) -> None:
        config = AuthConfig(
            SECRET,
            "http://t",
            superusers=(BOSS,),
            operator_chats=(77,),
            operator_email="op@example.com",
        )
        self.mail, self.bot = Mailbox(), FakeBot()
        self.auth = Auth(config, make_sessions(pg), mailer=self.mail, telegram=self.bot)
        self.store = LocalObjectStore(tmp_path / "store")
        (tmp_path / "market").mkdir()
        self.tmp = tmp_path
        self.client = TestClient(create_viewer(tmp_path / "market", self.auth, self.store))

    def login(self, sub: str, kind: str | None = "client", email: bool = True) -> str:
        info: dict[str, Any] = {"sub": sub, "name": sub}
        if email:
            info.update(email=f"{sub}@example.com", email_verified=True)
        else:
            info["phone"] = "+380501112233"
        provider = "google" if email else "telegram"
        token = self.auth._finish_login(info, None, "pytest", provider)[0]
        with self.auth.db() as db:
            user = acc.session_user(db, token)
            assert user is not None
            if kind == "client":
                acc.set_account_type(db, user, "client")
            elif kind == "pro":
                acc.register_firm(db, user, "Фирма", "electric")
        return token

    def act(self, token: str) -> TestClient:
        self.client.cookies.clear()
        self.client.cookies.set(COOKIE, token)
        return self.client

    def upload(self, token: str, **form: Any) -> Any:
        files = form.pop("files", [("files", ("plan.pdf", PDF, "application/pdf"))])
        data = {"name": "Квартира", "consent": "true", "consent_version": "2026-12-05", **form}
        return self.act(token).post(URL, data=data, files=files)


@pytest.fixture
def env(pg: Engine, tmp_path: Path) -> Env:
    return Env(pg, tmp_path)


def test_upload_queues_the_project_and_tells_everyone(env: Env) -> None:
    token = env.login("ann")
    files = [
        ("files", ("plan.pdf", PDF, "application/pdf")),
        ("files", ("photo.png", PNG, "image/png")),
        ("files", ("plan.pdf", PDF + b"1", "application/pdf")),
    ]
    r = env.upload(token, files=files, lang="uk")
    assert r.status_code == 201, r.text
    card = r.json()
    assert card["intake_status"] == "queued" and card["intake_reason"] is None
    assert card["intake_since"] is not None and card["plan"] == "free"
    assert card["title"] == "Квартира" and card["built"] is None
    assert card["name"].startswith(iq.SLUG_PREFIX)
    # Listed with the same card; the project page — card only, no sheets
    assert env.client.get(URL).json() == [card]
    page = env.client.get(f"{URL}/{card['id']}").json()
    assert page["intake_status"] == "queued" and page["report"] is None
    assert page["sources"] == ["photo.png", "plan (2).pdf", "plan.pdf"]
    assert page["can"] == dict.fromkeys(
        ("choose_variant", "answer", "note", "review", "invite"), False
    )
    with env.auth.db() as db:
        project = db.get(Project, uuid.UUID(card["id"]))
        assert project is not None and repo.latest_model(db, project.id) is None
        rows = db.scalars(select(Source).where(Source.project_id == project.id)).all()
        assert all(env.store.exists(s.object_key) for s in rows) and len(rows) == 3
        consent = db.scalar(select(AuditEvent).where(AuditEvent.action == "upload_consent"))
        assert consent is not None and consent.payload["version"] == "2026-12-05"
    # The operator: chat and e-mail with the pull command; the person: «accepted» in Ukrainian
    chat = [body for chat_id, body, _ in env.bot.sent if chat_id == 77]
    assert len(chat) == 1 and f"project pull {card['name']}" in chat[0] and "файлов: 3" in chat[0]
    assert "ann@example.com" in chat[0]
    to = {letter[0]: letter for letter in env.mail.sent}
    assert "op@example.com" in to and "ann@example.com" in to
    letter = to["ann@example.com"]
    assert "прийнято" in letter[1] and "одного робочого дня" in letter[2]


def test_upload_rules(env: Env, monkeypatch: pytest.MonkeyPatch) -> None:
    client_token, firm = env.login("ann"), env.login("firm", "pro")
    assert env.upload(firm).status_code == 403  # a firm has its own flows
    assert env.upload(client_token, consent="").status_code == 422
    assert env.upload(client_token, name="  ").status_code == 422
    wrong = env.upload(client_token, files=[("files", ("plan.dwg", b"AC1027", "image/vnd.dwg"))])
    assert wrong.status_code == 415 and "plan.dwg" in wrong.json()["detail"]
    fake = env.upload(client_token, files=[("files", ("plan.pdf", PNG, "application/pdf"))])
    assert fake.status_code == 415
    many = [("files", (f"p{i}.png", PNG + bytes([i]), "image/png")) for i in range(21)]
    assert env.upload(client_token, files=many).status_code == 413
    monkeypatch.setattr(iq, "MAX_FILE_BYTES", 50)
    big = env.upload(client_token, files=[("files", ("big.pdf", PDF + b"0" * 64, "x"))])
    assert big.status_code == 413 and big.json()["detail"].startswith("big.pdf:")
    monkeypatch.undo()
    huge = env.act(client_token).post(URL, content=b"x", headers={"content-length": "9" * 12})
    assert huge.status_code == 413
    with env.auth.db() as db:  # nothing of the refused uploads stayed
        assert db.scalar(select(Project)) is None
    assert env.mail.sent == [] and env.bot.sent == []
    assert env.upload(client_token).status_code == 201
    second = env.upload(client_token, name="Дача")
    assert second.status_code == 409 and "уже есть проект" in second.json()["detail"]


def _model(env: Env, pid: str, built: bool = True) -> None:
    """The operator's parse: a model version and its build (as project push does)."""
    (env.tmp / f"m-{pid[:8]}").mkdir()
    folder = _project(env.tmp / f"m-{pid[:8]}")
    files = {f.name: f.read_text("utf-8") for f in folder.iterdir()}
    if not built:
        files["room.yaml"] = "name: x\n"
    files["intake.yaml"] = INTAKE
    with env.auth.db() as db:
        project = db.get(Project, uuid.UUID(pid))
        assert project is not None
        ps.build(db, env.store, project, repo.add_model_version(db, project.id, files, "operator"))


def test_sheets_wait_for_publishing(env: Env) -> None:
    token, boss = env.login("ann"), env.login("boss", kind=None)
    pid = env.upload(token).json()["id"]
    _model(env, pid)
    for path in ("sheets", "model/room.yaml", "threads", "out/project.epd"):
        r = env.act(token).get(f"{URL}/{pid}/{path}")
        assert r.status_code == 409 and r.json()["code"] == iq.PENDING_CODE, path
    assert env.act(token).get(f"{URL}/{pid}/source/plan.pdf").status_code == 200
    # The operator sees everything to check it
    assert env.act(boss).get(f"{URL}/{pid}/sheets").status_code == 200
    assert env.act(boss).get(f"{URL}/{pid}").json()["report"] is not None
    # Publishing in the admin: ready → the sheets open, the person gets «ready»
    r = env.act(boss).put(f"/api/admin/projects/{pid}/intake", json={"status": "ready"})
    assert r.status_code == 200 and r.json()["intake_status"] == "ready"
    assert env.act(token).get(f"{URL}/{pid}/sheets").status_code == 200
    assert env.act(token).get(f"{URL}/{pid}").json()["report"] is not None
    assert any("готов" in subject for to, subject, _ in env.mail.sent if to == "ann@example.com")
    # A studio project has no intake status: the admin cannot set one
    firm = env.login("firm", "pro")
    with env.auth.db() as db:
        user = acc.session_user(db, firm)
        studio = acc.own_studio(db, user) if user is not None else None
        assert studio is not None
        other = repo.create_project(db, studio.id, "Студийный")
        other_id = str(other.id)
    r = env.act(boss).put(f"/api/admin/projects/{other_id}/intake", json={"status": "ready"})
    assert r.status_code == 409
    assert env.act(firm).get(URL).json()[0]["intake_status"] is None


def test_ready_needs_a_build_and_needs_input_a_reason(env: Env) -> None:
    token, boss = env.login("ann"), env.login("boss", kind=None)
    pid = env.upload(token).json()["id"]
    admin = env.act(boss)
    no_model = admin.put(f"/api/admin/projects/{pid}/intake", json={"status": "ready"})
    assert no_model.status_code == 409 and "нет модели" in no_model.json()["detail"]
    _model(env, pid, built=False)
    failed = admin.put(f"/api/admin/projects/{pid}/intake", json={"status": "ready"})
    assert failed.status_code == 409 and "не собрана" in failed.json()["detail"]
    bare = admin.put(f"/api/admin/projects/{pid}/intake", json={"status": "needs_input"})
    assert bare.status_code == 422
    assert admin.put(f"/api/admin/projects/{pid}/intake", json={"status": "x"}).status_code == 422


def test_needs_input_then_more_files(env: Env) -> None:
    token, boss = env.login("ann"), env.login("boss", kind=None)
    pid = env.upload(token).json()["id"]
    more = [("files", ("scan.jpg", b"\xff\xd8\xff\xe0" + b"0" * 16, "image/jpeg"))]
    early = env.act(token).post(f"{URL}/{pid}/sources", files=more)
    assert early.status_code == 409  # only while the project waits for data
    env.bot.sent.clear()
    env.mail.sent.clear()
    reason = "Пришлите чертёж в PDF"
    r = env.act(boss).put(
        f"/api/admin/projects/{pid}/intake", json={"status": "needs_input", "reason": reason}
    )
    assert r.status_code == 200 and r.json()["intake_reason"] == reason
    letter = next(m for m in env.mail.sent if m[0] == "ann@example.com")
    assert reason in letter[2]
    card = env.act(token).get(URL).json()[0]
    assert card["intake_status"] == "needs_input" and card["intake_reason"] == reason
    same = env.act(token).post(
        f"{URL}/{pid}/sources", files=[("files", ("again.pdf", PDF, "application/pdf"))]
    )
    assert same.status_code == 409  # nothing new
    added = env.act(token).post(f"{URL}/{pid}/sources", files=more)
    assert added.status_code == 200, added.text
    assert added.json()["intake_status"] == "queued" and added.json()["intake_reason"] is None
    assert any("Догрузили" in body for chat, body, _ in env.bot.sent if chat == 77)
    # Another person cannot add files to this project
    other = env.login("bob")
    assert env.act(other).post(f"{URL}/{pid}/sources", files=more).status_code == 404


def test_admin_queue_oldest_first(env: Env) -> None:
    first, second = env.login("ann"), env.login("bob")
    a = env.upload(first, name="Первый").json()["id"]
    b = env.upload(second, name="Второй").json()["id"]
    boss = env.login("boss", kind=None)
    queue = env.act(boss).get("/api/admin/intake").json()
    assert [q["id"] for q in queue] == [a, b]
    assert queue[0]["owner"]["email"] == "ann@example.com" and queue[0]["files"] == [
        {"name": "plan.pdf", "kind": "pdf"}
    ]
    assert queue[0]["pull"].endswith(queue[0]["slug"]) and queue[0]["late"] is False
    assert env.act(first).get("/api/admin/intake").status_code == 403


def test_telegram_person_gets_the_bot_and_a_failed_channel_is_harmless(env: Env) -> None:
    """No e-mail (a Telegram login): «accepted» goes by the bot to their chat; a broken mailer
    only logs, the upload succeeds."""
    token = env.login("tg", email=False)
    with env.auth.db() as db:
        account = db.scalar(select(OAuthAccount).where(OAuthAccount.provider == "telegram"))
        assert account is not None
        account.provider_user_id = "555"
    env.mail.fail = True
    r = env.upload(token)
    assert r.status_code == 201
    assert any(chat == 555 and "принят" in body for chat, body, _ in env.bot.sent), env.bot.sent


def test_an_answer_in_a_thread_tells_the_operator(env: Env) -> None:
    token, boss = env.login("ann"), env.login("boss", kind=None)
    pid = env.upload(token).json()["id"]
    _model(env, pid)
    assert env.act(boss).put(f"/api/admin/projects/{pid}/intake", json={"status": "ready"})
    threads = env.act(token).get(f"{URL}/{pid}/threads").json()["threads"]
    q1 = next(t for t in threads if t["question"]["id"] == "q1")
    env.bot.sent.clear()
    r = env.act(token).post(f"{URL}/{pid}/threads/{q1['id']}/messages", json={"text": "Есть"})
    assert r.status_code == 201, r.text
    told = [body for chat, body, _ in env.bot.sent if chat == 77]
    assert len(told) == 1 and "q1" in told[0] and "Есть" in told[0]
