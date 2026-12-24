"""Data isolation between studios in the database viewer (a test instead of
Postgres row-level security for now). Every /api route is either under /api/projects/{key}/… —
the project guard (api/auth.py, Auth.check) — or in the explicit list of routes outside a
project. People of firm A get 404 on every route of firm B's project, and B's thread, task, line,
photo and payment ids put into A's own project path or body are refused too: nothing of B is
shown or changed. Routes are taken from the app, so a new route is checked without editing
this file."""

from __future__ import annotations

import re
import uuid
from pathlib import Path
from typing import Any

from fastapi.routing import APIRoute
from fastapi.testclient import TestClient
from sqlalchemy import Engine

from floorplan_engine.service import project_store as ps
from floorplan_engine.service import sync
from floorplan_engine.service.api.auth import COOKIE, Auth, AuthConfig
from floorplan_engine.service.api.viewer import create_viewer
from floorplan_engine.service.db import access as acc
from floorplan_engine.service.db import access_codes
from floorplan_engine.service.db import notes as nt
from floorplan_engine.service.db import repositories as repo
from floorplan_engine.service.db import threads as th
from floorplan_engine.service.db.models import QuestionThread
from floorplan_engine.service.db.session import make_sessions
from floorplan_engine.service.objects import LocalObjectStore
from tests.electrical.test_variants import _project
from tests.service.conftest import PNG
from tests.service.test_uploads import Env, _model
from tests.service.test_viewer_threads import INTAKE

SECRET = "x" * 40
PROJECT_PREFIX = re.compile(r"^/api/projects/\{(key|name)\}(/|$)")
# /api routes that are not about one project: each checks the caller its own way (auth.py:
# login and invites are open, admin — superuser, studio — its owner and designer, prices — the
# caller's studio, the list — visible_projects, an upload (POST /api/projects) — into the
# caller's own «Мой ремонт» only, feedback — the project by its key in the form, the upload without
# an account (POST /api/intake) — open, makes a new project and reads none; the product catalog —
# the caller's studio, like prices)
OUTSIDE_A_PROJECT = {
    "/api/admin/",
    "/api/auth/",
    "/api/invites/",
    "/api/studio",
    "/api/studio/",
    "/api/prices",
    "/api/catalog",
    "/api/projects",
    "/api/feedback",
    "/api/intake",
}
METHODS = ("GET", "POST", "PUT", "PATCH", "DELETE")
# One body for every JSON route, valid enough to pass the field checks that some handlers make
# before looking the object up: the lookup is what is tested
BODY: dict[str, Any] = {
    "text": "чужое",
    "title": "чужое",
    "label": "чужое",
    "to": "in_progress",
    "comment": "чужое",
    "index": 0,
    "checked": True,
    "amount": 1,
    "paid_on": "2026-12-03",
    "kind": "work",
    "unit": "шт",
    "qty": 1,
    "price": 1,
    "fact_qty": 1,
    "message_id": str(uuid.uuid4()),
}


class Firm:
    """A firm with a built project (threads from INTAKE), a client code and an approved work plan
    whose survey-free task has a line, a photo and a payment."""

    def __init__(self, auth: Auth, store: LocalObjectStore, app: TestClient, sub: str, at: Path):
        self.app = app
        self.token = _login(auth, sub)
        with auth.db() as db:
            user = acc.session_user(db, self.token)
            assert user is not None
            firm = acc.register_firm(db, user, sub.upper(), "electric")
            at.mkdir()
            project = sync.push(db, store, _project(at), firm, build=False).project
            latest = repo.latest_model(db, project.id)
            assert latest is not None
            files = {**repo.model_files(latest), "intake.yaml": INTAKE}
            ps.build(db, store, project, repo.add_model_version(db, project.id, files, "user"))
            self.pid = str(project.id)
            self.code = access_codes.issue_code(db, project, user, "Иван", role="client_code")
        work = f"/api/projects/{self.pid}/work"
        owner = self.act("owner")
        assert owner.post(f"{work}/plan").status_code == 200
        assert owner.post(f"{work}/plan/propose").status_code == 200
        approved = self.act("code").post(f"{work}/plan/approve")
        assert approved.status_code == 200, approved.text
        task = next(t for t in approved.json()["tasks"] if t["lines"])
        task_url = f"{work}/tasks/{task['id']}"
        owner = self.act("owner")
        assert owner.post(f"{task_url}/status", json={"to": "in_progress"}).status_code == 200
        photo = owner.post(f"{task_url}/photos", files={"file": ("a.png", PNG)})
        assert photo.status_code == 200, photo.text
        pay = {"amount": 100, "paid_on": "2026-12-03"}
        paid = owner.post(f"{task_url}/payments", json=pay)
        assert paid.status_code == 200, paid.text
        done = next(t for t in paid.json()["tasks"] if t["id"] == task["id"])
        threads = owner.get(f"/api/projects/{self.pid}/threads").json()["threads"]
        # A message of the client code to the studio: a general thread (no question, no anchor)
        general = self.act("code").post(
            f"/api/projects/{self.pid}/threads", json={"text": "Привет"}
        )
        assert general.status_code == 201, general.text
        self.ids = {
            "key": self.pid,
            "name": self.pid,
            "thread_id": threads[0]["id"],
            "general_id": general.json()["id"],
            "message_id": general.json()["messages"][0]["id"],
            "task_id": task["id"],
            "line_id": task["lines"][0]["id"],
            "photo_id": done["photos"][0]["id"],
            "payment_id": done["payments"][0]["id"],
            # Purchase (api/purchase.py): a material key, an extra material, the export format
            "item_key": "socket_box",
            "item_id": "00000000-0000-0000-0000-000000000000",
            "fmt": "xlsx",
            "number": "1",
            "index": "0",
            "rel": "project.epd",
            "filename": "room.yaml",
            "action": "close",
        }

    def act(self, who: str) -> TestClient:
        """The shared client as the firm's owner or as its client code."""
        self.app.cookies.clear()
        if who == "code":
            assert self.app.post("/api/auth/code", json={"code": self.code}).status_code == 200
        else:
            self.app.cookies.set(COOKIE, self.token)
        return self.app

    def snapshot(self) -> tuple[Any, Any]:
        """What the owner sees of the work plan and the threads: must not change."""
        owner = self.act("owner")
        work = owner.get(f"/api/projects/{self.pid}/work").json()
        threads = owner.get(f"/api/projects/{self.pid}/threads").json()
        general = owner.get(f"/api/projects/{self.pid}/threads?kind=general").json()
        return work, (threads, general)


def _viewer(pg: Engine, tmp_path: Path) -> tuple[Auth, LocalObjectStore, TestClient]:
    auth = Auth(AuthConfig(SECRET, "http://t"), make_sessions(pg))
    store = LocalObjectStore(tmp_path / "store")
    (tmp_path / "market").mkdir()
    return auth, store, TestClient(create_viewer(tmp_path / "market", auth, store))


def _routes(client: TestClient) -> list[tuple[str, str]]:
    """(method, path template) of every /api route of the viewer."""
    found = []
    for route in client.app.routes:  # type: ignore[attr-defined]
        if isinstance(route, APIRoute) and route.path.startswith("/api/"):
            found += [(m, route.path) for m in sorted(route.methods or ()) if m in METHODS]
    return found


class Firms:
    """Two firms on one viewer: building two projects is the slow part, so one test uses it."""

    def __init__(self, pg: Engine, tmp_path: Path) -> None:
        auth, store, self.client = _viewer(pg, tmp_path)
        self.a = Firm(auth, store, self.client, "a", tmp_path / "a")
        self.b = Firm(auth, store, self.client, "b", tmp_path / "b")
        self.routes = _routes(self.client)


def _login(auth: Auth, sub: str) -> str:
    info = {"sub": sub, "email": f"{sub}@example.com", "email_verified": True, "name": sub}
    return auth._finish_login(info, None, "pytest")[0]


def _call(client: TestClient, method: str, path: str, ids: dict[str, str]) -> int:
    """Status of the request with a body the route accepts: a file for an upload, JSON
    otherwise — so the handler runs instead of FastAPI refusing the body first."""
    url = _fill(path, ids)
    if path.endswith("/photos") and method == "POST":
        return client.request(method, url, files={"file": ("a.png", PNG)}).status_code
    return client.request(method, url, json=BODY).status_code


def _listed(path: str, entry: str) -> bool:
    """The path is the entry itself, or under it when the entry ends with a slash."""
    return path == entry or (entry.endswith("/") and path.startswith(entry))


def _fill(path: str, ids: dict[str, str]) -> str:
    return re.sub(r"\{(\w+)(?::path)?\}", lambda m: ids[m.group(1)], path)


def test_every_api_route_is_under_a_project_or_listed(pg: Engine, tmp_path: Path) -> None:
    """A route outside /api/projects/{key}/… skips the project guard: it has to be added to
    OUTSIDE_A_PROJECT on purpose, with its own check of the caller."""
    routes = _routes(_viewer(pg, tmp_path)[2])
    loose = {
        (method, path)
        for method, path in routes
        if not PROJECT_PREFIX.match(path) and not any(_listed(path, p) for p in OUTSIDE_A_PROJECT)
    }
    assert loose == set()
    assert any(PROJECT_PREFIX.match(path) for _, path in routes)


def test_one_firm_never_reaches_another(pg: Engine, tmp_path: Path) -> None:
    firms = Firms(pg, tmp_path)
    _foreign_project_is_404(firms)
    _foreign_ids_are_refused(firms)
    _lists_show_only_own(firms)


def _foreign_project_is_404(firms: Firms) -> None:
    """Firm A's owner and client code on every route of B's project: 404, B unchanged."""
    before = firms.b.snapshot()
    routes = [(m, p) for m, p in firms.routes if PROJECT_PREFIX.match(p)]
    for who in ("owner", "code"):
        client = firms.a.act(who)
        for method, path in routes:
            status = _call(client, method, path, firms.b.ids)
            assert status == 404, (who, method, path, status)
    assert firms.b.snapshot() == before


def _foreign_ids_are_refused(firms: Firms) -> None:
    """A's own project in the path, B's object ids after it: the handler finds the object only in
    the project of the path."""
    before = firms.b.snapshot()
    ids = {**firms.b.ids, "key": firms.a.pid, "name": firms.a.pid}
    # Not object ids: a material key and the export format name no row of another project
    own = {"key", "name", "number", "index", "rel", "filename", "action", "item_key", "fmt"}
    owner = firms.a.act("owner")
    checked = 0
    for method, path in firms.routes:
        params = set(re.findall(r"\{(\w+)", path))
        if not PROJECT_PREFIX.match(path) or params <= own:
            continue
        status = _call(owner, method, path, ids)
        assert status in (404, 405), (method, path, status)
        checked += 1
    assert checked > 10
    # Ids in the body: a task of B as the target of a merge or of moved lines
    work = f"/api/projects/{firms.a.pid}/work"
    a_task, a_line = firms.a.ids["task_id"], firms.a.ids["line_id"]
    merge = owner.post(f"{work}/tasks/{a_task}/merge", json={"into": firms.b.ids["task_id"]})
    assert merge.status_code in (404, 409, 422), merge.text
    move = owner.post(
        f"{work}/tasks/{a_task}/lines/move",
        json={"line_ids": [a_line], "to_task": firms.b.ids["task_id"]},
    )
    assert move.status_code in (404, 409, 422), move.text
    moved_in = owner.post(
        f"{work}/tasks/{a_task}/lines/move",
        json={"line_ids": [firms.b.ids["line_id"]], "to_task": a_task},
    )
    assert moved_in.status_code in (404, 409, 422), moved_in.text
    accept = owner.post(
        f"/api/projects/{firms.a.pid}/threads/{firms.a.ids['thread_id']}/accept",
        json={"message_id": str(uuid.uuid4())},
    )
    assert accept.status_code in (404, 409, 422), accept.text
    # B's general thread under A's project: not read, not written, not accepted or closed
    general = f"/api/projects/{firms.a.pid}/threads/{firms.b.ids['general_id']}"
    for who in ("owner", "code"):
        client = firms.a.act(who)
        assert client.get(general).status_code == 404, who
        assert client.post(f"{general}/messages", json=BODY).status_code == 404, who
    owner = firms.a.act("owner")
    for action in ("accept", "close"):
        assert owner.post(f"{general}/{action}", json=BODY).status_code == 404, action
    assert firms.b.snapshot() == before


def _lists_show_only_own(firms: Firms) -> None:
    """Lists of A — projects, threads, work — hold nothing of B."""
    for who in ("owner", "code"):
        listed = firms.a.act(who).get("/api/projects").json()
        keys = {str(p.get("id") or p.get("key") or p.get("name")) for p in listed}
        assert firms.b.pid not in keys and firms.b.pid not in str(listed), who
    threads = firms.a.act("owner").get(f"/api/projects/{firms.a.pid}/threads").text
    for who in ("owner", "code"):
        url = f"/api/projects/{firms.a.pid}/threads?kind=general"
        general = firms.a.act(who).get(url).text
        assert firms.b.ids["general_id"] not in general, who
    work = firms.a.act("owner").get(f"/api/projects/{firms.a.pid}/work").text
    for value in firms.b.ids.values():
        if len(value) == 36:  # uuids of B's rows
            assert value not in threads and value not in work


HIDDEN = "разговор с ассистентом"


def test_the_studio_never_sees_the_talk(pg: Engine, tmp_path: Path) -> None:
    """The client's talk with the chat assistant (studio_visible false) is in no answer the
    studio gets — on every GET route of the project — and a thread of nothing but that talk is
    not there for it; the client sees it."""
    auth, store, client = _viewer(pg, tmp_path)
    firm = Firm(auth, store, client, "a", tmp_path / "a")
    with auth.db() as db:
        general = db.get_one(QuestionThread, uuid.UUID(firm.ids["general_id"]))
        said = th.Writer("user", label="Иван", role="client_code")
        th.add_message(db, general, said, f"{HIDDEN} 1", studio_visible=False)
        th.add_message(db, general, th.ANALYZER, f"{HIDDEN} 2", studio_visible=False)
        talk = QuestionThread(
            project_id=uuid.UUID(firm.pid), kind=nt.GENERAL, audience="client", state="open"
        )
        db.add(talk)
        db.flush()
        th.add_message(db, talk, said, f"{HIDDEN} 3", studio_visible=False)
        hidden_only = str(talk.id)
        hidden_message = str(th.messages(db, talk)[0].id)
    owner = firm.act("owner")
    checked = 0
    for method, path in _routes(client):
        if method != "GET" or not PROJECT_PREFIX.match(path):
            continue
        got = owner.get(_fill(path, firm.ids))
        assert HIDDEN not in got.text and hidden_only not in got.text, path
        checked += 1
    assert checked > 10
    base = f"/api/projects/{firm.pid}/threads"
    assert owner.get(f"{base}/{hidden_only}").status_code == 404
    accept = owner.post(
        f"{base}/{firm.ids['general_id']}/accept", json={"message_id": hidden_message}
    )
    assert accept.status_code == 404
    seen = owner.get(f"{base}/{firm.ids['general_id']}").json()
    assert [m["text"] for m in seen["messages"]] == ["Привет"] and seen["messages_count"] == 1
    mine = firm.act("code").get(f"{base}/{firm.ids['general_id']}").json()
    assert [m["studio_visible"] for m in mine["messages"]] == [True, False, False]


def test_plan_intake_and_uploads_stay_with_their_owner(pg: Engine, tmp_path: Path) -> None:
    """A firm does not set its own plan or a queue status (the admin's), and one person's upload
    in «Мой ремонт» is 404 to another person: the card, its files and adding files."""
    auth, _, client = _viewer(pg, tmp_path)
    firm, ann, bob = _login(auth, "a"), _login(auth, "ann"), _login(auth, "bob")
    with auth.db() as db:
        owner = acc.session_user(db, firm)
        assert owner is not None
        sid = str(acc.register_firm(db, owner, "A", "electric").id)
        for token in (ann, bob):
            user = acc.session_user(db, token)
            assert user is not None
            acc.set_account_type(db, user, "client")
    client.cookies.set(COOKIE, ann)
    pdf = [("files", ("plan.pdf", b"%PDF-1.7 x", "application/pdf"))]
    made = client.post("/api/projects", data={"name": "Кв", "consent": "true"}, files=pdf)
    assert made.status_code == 201, made.text
    pid = made.json()["id"]
    client.cookies.set(COOKIE, firm)
    assert client.put(f"/api/admin/studios/{sid}/plan", json={"plan": "pro"}).status_code == 403
    intake = client.put(f"/api/admin/projects/{pid}/intake", json={"status": "ready"})
    assert intake.status_code == 403
    assert client.get("/api/admin/intake").status_code == 403
    client.cookies.set(COOKIE, bob)
    assert client.get("/api/projects").json() == []
    assert client.get(f"/api/projects/{pid}").status_code == 404
    assert client.get(f"/api/projects/{pid}/source/plan.pdf").status_code == 404
    assert client.post(f"/api/projects/{pid}/sources", files=pdf).status_code == 404


def test_my_renovation_person_stays_in_their_lane(pg: Engine, tmp_path: Path) -> None:
    """«Мой ремонт» (docs/my-renovation-launch.md, decisions 7 and 8; «Личные данные»): the
    person answers but does not accept their own answer — the operator does; their free space
    invites nobody; deleting their account takes only their data, another person's project and
    files stay."""
    env = Env(pg, tmp_path)
    ann, bob, boss = env.login("ann"), env.login("bob"), env.login("boss", kind=None)
    ann_pid, bob_pid = env.upload(ann).json()["id"], env.upload(bob).json()["id"]
    for pid in (ann_pid, bob_pid):
        _model(env, pid)
        ready = env.act(boss).put(f"/api/admin/projects/{pid}/intake", json={"status": "ready"})
        assert ready.status_code == 200, ready.text
    base = f"/api/projects/{ann_pid}"
    card = env.act(ann).get(base).json()
    assert card["can"]["answer"] and not card["can"]["review"] and not card["can"]["invite"]
    thread = next(t for t in env.act(ann).get(f"{base}/threads").json()["threads"] if t["question"])
    r = env.act(ann).post(f"{base}/threads/{thread['id']}/messages", json={"text": "1800"})
    assert r.status_code == 201, r.text
    message = r.json()["messages"][0]["id"]
    url = f"{base}/threads/{thread['id']}"
    assert env.act(ann).post(f"{url}/accept", json={"message_id": message}).status_code == 403
    assert env.act(ann).post(f"{url}/close", json={}).status_code == 403
    assert env.act(boss).get(base).json()["can"]["review"] is True  # the operator accepts
    taken = env.act(boss).post(f"{url}/accept", json={"message_id": message})
    assert taken.status_code == 202, taken.text
    # The personal space has no "Команда и доступ" to invite from: the studio API is refused
    invite = env.act(ann).post(f"/api/studio/projects/{ann_pid}/invites", json={"role": "client"})
    assert invite.status_code == 403
    firm = env.login("firm", "pro")  # a firm on free: its own invites are closed too
    staff = env.act(firm).post("/api/studio/invites", json={"role": "installer"})
    assert staff.status_code == 403 and staff.json()["code"] == "plan_required"
    # Bob deletes his account: Ann's project, files and threads stay as they were
    before = env.act(ann).get(f"{base}/threads").json()
    gone = env.act(bob).request("DELETE", "/api/auth/me", json={"confirm": "bob@example.com"})
    assert gone.status_code == 204
    assert env.act(ann).get(f"{base}/threads").json() == before
    assert env.act(ann).get(f"{base}/sheets").status_code == 200
    assert env.act(ann).get(f"{base}/source/plan.pdf").status_code == 200
    assert env.act(boss).get(f"/api/projects/{bob_pid}").status_code == 404
