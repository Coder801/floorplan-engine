"""Data isolation between studios in the database viewer (decision 2026-12-03: a test instead of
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
from floorplan_engine.service.db import repositories as repo
from floorplan_engine.service.db.session import make_sessions
from floorplan_engine.service.objects import LocalObjectStore
from tests.electrical.test_variants import _project
from tests.service.conftest import PNG
from tests.service.test_viewer_threads import INTAKE

SECRET = "x" * 40
PROJECT_PREFIX = re.compile(r"^/api/projects/\{(key|name)\}(/|$)")
# /api routes that are not about one project: each checks the caller its own way (auth.py:
# login and invites are open, admin — superuser, studio — its owner and designer, prices — the
# caller's studio, the list — visible_projects, feedback — the project by its key in the form)
OUTSIDE_A_PROJECT = {
    "/api/admin/",
    "/api/auth/",
    "/api/invites/",
    "/api/studio",
    "/api/studio/",
    "/api/prices",
    "/api/projects",
    "/api/feedback",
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
            "task_id": task["id"],
            "line_id": task["lines"][0]["id"],
            "photo_id": done["photos"][0]["id"],
            "payment_id": done["payments"][0]["id"],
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
    own = {"key", "name", "number", "index", "rel", "filename", "action"}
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
