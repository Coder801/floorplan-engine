"""Viewer API from the database (service/api/viewer_db.py): projects by id (an old link by name
still opens), sheets and files from the latest build in file storage, writes as new model
versions with a rebuild, the price list of the caller's own studio."""

from __future__ import annotations

import threading
import uuid
import zipfile
from io import BytesIO
from pathlib import Path
from typing import Any

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import Engine, func, select

from floorplan_engine.pipeline import STICKERS_FILES
from floorplan_engine.service import project_store as ps
from floorplan_engine.service import sync
from floorplan_engine.service.api.auth import COOKIE, Auth, AuthConfig
from floorplan_engine.service.api.viewer import create_viewer
from floorplan_engine.service.build_queue import BuildQueue
from floorplan_engine.service.db import access as acc
from floorplan_engine.service.db import questions
from floorplan_engine.service.db import repositories as repo
from floorplan_engine.service.db.models import Build, PriceList, Project, QuestionThread
from floorplan_engine.service.db.session import make_sessions
from floorplan_engine.service.objects import LocalObjectStore
from tests.electrical.test_variants import _project

SECRET = "x" * 40


@pytest.fixture
def auth(pg: Engine) -> Auth:
    return Auth(AuthConfig(SECRET, "http://t"), make_sessions(pg))


def _login(auth: Auth, sub: str) -> str:
    info = {"sub": sub, "email": f"{sub}@example.com", "email_verified": True, "name": sub}
    return auth._finish_login(info, None, "pytest")[0]


@pytest.fixture
def setup(auth: Auth, tmp_path: Path) -> tuple[TestClient, LocalObjectStore, dict[str, str]]:
    """Firm A with project kv (pushed from a folder, with a source), its client, firm B."""
    store = LocalObjectStore(tmp_path / "store")
    tokens = {name: _login(auth, name) for name in ("a", "b", "client")}
    folder = _project(tmp_path)
    (folder / "source").mkdir()
    (folder / "source" / "plan.pdf").write_bytes(b"%PDF-1")
    with auth.db() as db:
        a, b = acc.session_user(db, tokens["a"]), acc.session_user(db, tokens["b"])
        assert a is not None and b is not None
        firm = acc.register_firm(db, a, "А", "electric")
        acc.register_firm(db, b, "Б", "design")
        pushed = sync.push(db, store, folder, firm)
        tokens["id"] = str(pushed.project.id)
        invite = acc.create_invite(db, a, "client", project=pushed.project)
    with auth.db() as db:
        client = acc.session_user(db, tokens["client"])
        assert client is not None
        acc.accept_invite(db, client, invite)
    (tmp_path / "market").mkdir()
    return TestClient(create_viewer(tmp_path / "market", auth, store)), store, tokens


def test_needs_login(auth: Auth, tmp_path: Path) -> None:
    with pytest.raises(ValueError, match="только со входом"):
        create_viewer(tmp_path, None, LocalObjectStore(tmp_path))
    client = TestClient(create_viewer(tmp_path, auth, LocalObjectStore(tmp_path)))
    assert client.get("/api/projects").status_code == 401


def test_lost_build_file_is_not_a_server_error(
    setup: tuple[TestClient, LocalObjectStore, dict[str, str]],
) -> None:
    """A build row whose file is gone from storage: 404 with a reason, not a server error."""
    client, store, tokens = setup
    pid = tokens["id"]
    client.cookies.set(COOKIE, tokens["a"])
    store.delete_prefix(f"projects/{pid}/builds")
    response = client.get(f"/api/projects/{pid}/sheets")
    assert response.status_code == 404
    assert "пересборка" in response.json()["detail"]


def test_project_sheets_and_files_from_storage(
    setup: tuple[TestClient, LocalObjectStore, dict[str, str]],
) -> None:
    client, _, tokens = setup
    pid = tokens["id"]
    client.cookies.set(COOKIE, tokens["a"])
    [card] = client.get("/api/projects").json()
    assert (card["id"], card["name"], card["stale"], card["preview"]) == (pid, "kv", False, True)
    # None — all but the switched off in code (plumbing, db/services.off)
    assert card["services"] == ["electrical", "demolition", "work"]
    p = client.get(f"/api/projects/{pid}").json()
    assert p["artifact"] and p["dxf"] == "project.dxf" and p["sources"] == ["plan.pdf"]
    assert p["model"] == ["room.yaml", "electrical.yaml"]
    assert p["can"] == {
        "choose_variant": True,
        "answer": True,
        "note": True,
        "review": True,
        "invite": False,  # the studio is on the free plan (plans.check_invite)
    }
    assert p["notes_applied"] == 0 and p["side"] == "studio"
    assert client.get("/api/projects/kv").json()["id"] == pid  # an old link by name
    manifest = client.get(f"/api/projects/{pid}/sheets").json()
    first = manifest["pages"][0]["index"]
    assert client.get(f"/api/projects/{pid}/sheets/{first}").status_code == 200
    assert client.get(f"/api/projects/{pid}/out/preview.svg").text.startswith("<svg")
    assert client.get(f"/api/projects/{pid}/source/plan.pdf").content == b"%PDF-1"
    assert "rooms:" in client.get(f"/api/projects/{pid}/model/room.yaml").text
    assert client.get(f"/api/projects/{pid}/out/nope.csv").status_code == 404

    client.cookies.set(COOKIE, tokens["b"])  # another firm: the project does not exist for it
    assert client.get("/api/projects").json() == []
    assert client.get(f"/api/projects/{pid}").status_code == 404
    client.cookies.set(COOKIE, tokens["client"])  # the client sets the flat up, does not review
    p = client.get(f"/api/projects/{pid}").json()
    assert p["side"] == "client"  # the chat button instead of the questions tab
    assert p["can"] == {
        "choose_variant": True,
        "answer": True,
        "note": True,
        "review": False,
        "invite": False,
    }
    # No route editing in the viewer: the address is gone for everyone
    assert client.post(f"/api/projects/{pid}/wiring", json={}).status_code in (404, 405)


def test_writes_are_new_versions(
    setup: tuple[TestClient, LocalObjectStore, dict[str, str]], auth: Auth
) -> None:
    client, _, tokens = setup
    pid = tokens["id"]
    client.cookies.set(COOKIE, tokens["a"])
    url = f"/api/projects/{pid}/wizard"
    bad = client.post(url, json={"variant": {"mode": "cheap"}})
    assert bad.status_code == 422
    assert [i["path"] for i in bad.json()["detail"]["issues"]] == ["mode"]
    ok = client.post(url, json={"variant": {"mode": "economy", "route": "floor"}})
    assert ok.status_code == 200 and ok.json()["built"] is True
    with auth.db() as db:
        project = acc.project_by_key(db, pid)
        assert project is not None
        latest = repo.latest_model(db, project.id)
        assert latest is not None and latest.version == 2 and latest.author == "user"
        assert "economy" in repo.model_files(latest)["variant.yaml"]
        a = acc.session_user(db, tokens["a"])
        assert a is not None and latest.user_id == a.id
    p = client.get(f"/api/projects/{pid}").json()
    assert "variant.yaml" in p["model"] and p["stale"] is False


def test_price_list_of_own_studio(
    setup: tuple[TestClient, LocalObjectStore, dict[str, str]], auth: Auth
) -> None:
    client, _, tokens = setup
    client.cookies.set(COOKIE, tokens["a"])
    page = client.get("/api/prices").json()
    assert page["editable"] is True and page["exists"] is False
    assert client.post("/api/prices", json={"items": {"work.chase": 111}}).status_code == 200
    assert client.post("/api/prices", json={"items": {"work.nope": 1}}).status_code == 422
    assert page["splice"] == "wago"
    saved = client.post("/api/prices", json={"splice": "crimp"})
    assert saved.status_code == 200 and saved.json()["splice"] == "crimp"
    bad = client.post("/api/prices", json={"splice": "solder"})
    assert bad.status_code == 422 and bad.json()["detail"].startswith("splice: ")
    client.cookies.set(COOKIE, tokens["b"])
    assert client.get("/api/prices").json()["exists"] is False  # A's list is not B's
    client.cookies.set(COOKIE, tokens["client"])
    assert client.get("/api/prices").status_code == 403
    with auth.db() as db:
        rows = db.query(PriceList).all()
        assert len(rows) == 1 and rows[0].text is not None and "111" in rows[0].text
        assert "splice: crimp" in rows[0].text


def test_price_list_only_for_owner_and_designer(
    setup: tuple[TestClient, LocalObjectStore, dict[str, str]], auth: Auth
) -> None:
    """An installer of the studio neither reads nor edits its price list;
    the designer edits it; /api/auth/me tells the front by `prices`."""
    client, _, tokens = setup
    tokens.update({name: _login(auth, name) for name in ("designer", "installer")})
    with auth.db() as db:
        a = acc.session_user(db, tokens["a"])
        assert a is not None
        firm = acc.own_studio(db, a)
        assert firm is not None
        for name in ("designer", "installer"):
            person = acc.session_user(db, tokens[name])
            assert person is not None
            acc.accept_invite(db, person, acc.create_invite(db, a, name, studio=firm))

    def me(name: str) -> bool:
        client.cookies.set(COOKIE, tokens[name])
        return bool(client.get("/api/auth/me").json()["user"]["prices"])

    assert [me(n) for n in ("a", "designer", "installer", "client")] == [True, True, False, False]
    client.cookies.set(COOKIE, tokens["designer"])
    assert client.get("/api/prices").json()["editable"] is True
    assert client.post("/api/prices", json={"items": {"work.chase": 99}}).status_code == 200
    client.cookies.set(COOKIE, tokens["installer"])
    for response in (
        client.get("/api/prices"),
        client.post("/api/prices", json={"items": {"work.chase": 1}}),
    ):
        assert response.status_code == 403
        assert response.json()["detail"] == "прайс — только для владельца и дизайнера студии"
    client.cookies.set(COOKIE, tokens["a"])
    assert client.get("/api/prices").json()["editable"] is True  # the owner too
    with auth.db() as db:
        [row] = db.query(PriceList).all()
        assert row.text is not None and "99" in row.text and row.updated_at is not None


def test_price_page_over_the_core_list(
    setup: tuple[TestClient, LocalObjectStore, dict[str, str]], auth: Auth
) -> None:
    """Firm A is the core studio, firm B branches off it: B's row keeps its
    own price ("price") and A's ("base"); removing B's price falls back to A's; A's own page is
    the core one, without a base."""
    client, _, tokens = setup
    with auth.db() as db:
        a = acc.session_user(db, tokens["a"])
        assert a is not None
        core = acc.own_studio(db, a)
        assert core is not None
        acc.set_core(db, core)
    client.cookies.set(COOKIE, tokens["a"])
    saved = client.post("/api/prices", json={"items": {"work.chase": 150}, "date": "2026-12-01"})
    page = saved.json()
    assert page["core"] is True and page["base"] is None
    assert {r["key"]: (r["price"], r["base"]) for r in page["rows"]}["work.chase"] == (150, None)

    def chase(page: dict[str, Any]) -> tuple[float | None, float | None]:
        row = next(r for r in page["rows"] if r["key"] == "work.chase")
        return row["price"], row["base"]

    client.cookies.set(COOKIE, tokens["b"])
    page = client.get("/api/prices").json()
    assert page["core"] is False and page["base"] == {"name": "А", "date": "2026-12-01"}
    assert page["editable"] is True and chase(page) == (None, 150)
    assert chase(client.post("/api/prices", json={"items": {"work.chase": 170}}).json()) == (
        170,
        150,
    )
    back = client.post("/api/prices", json={"items": {"work.chase": None}})
    assert back.status_code == 200 and chase(back.json()) == (None, 150)
    tokens["root"] = _login(auth, "root")  # a superuser without a studio: the core list, read only
    with auth.db() as db:
        root = acc.session_user(db, tokens["root"])
        assert root is not None
        root.is_superuser = True
    client.cookies.set(COOKIE, tokens["root"])
    page = client.get("/api/prices").json()
    assert (page["core"], page["editable"], chase(page)) == (True, False, (150, None))


def _with_questions(auth: Auth, store: LocalObjectStore, pid: str) -> None:
    """A new model version with a client question and a studio one, built."""
    intake = (
        "questions:\n"
        '  - { id: q1, stage: plan, audience: client, text: "Есть обмер?", answer: text,'
        " severity: major }\n"
        '  - { id: q2, stage: plan, text: "Потолок?", answer: value,'
        " target: rooms.r.walls.w2.thickness }\n"
    )
    with auth.db() as db:
        project = db.get(Project, uuid.UUID(pid))
        assert project is not None
        latest = repo.latest_model(db, project.id)
        assert latest is not None
        files = {**repo.model_files(latest), "intake.yaml": intake}
        ps.build(db, store, project, repo.add_model_version(db, project.id, files, "user"))


def test_answers_are_new_versions(
    auth: Auth, setup: tuple[TestClient, LocalObjectStore, dict[str, str]]
) -> None:
    client, store, tokens = setup
    pid = tokens["id"]
    _with_questions(auth, store, pid)

    def versions() -> int:
        with auth.db() as db:
            latest = repo.latest_model(db, uuid.UUID(pid))
            assert latest is not None
            return latest.version

    def state(qid: str) -> str:
        p = client.get(f"/api/projects/{pid}").json()
        return str(next(q for q in p["report"]["questions"] if q["id"] == qid)["state"])

    client.cookies.set(COOKIE, tokens["client"])
    first = client.get(f"/api/projects/{pid}").json()
    assert first["can"]["answer"] is True and first["can"]["review"] is False
    # The client sees the questions asked of them and the panel settings, not the studio's
    ids = [q["id"] for q in first["report"]["questions"]]
    assert "q1" in ids and "q2" not in ids
    assert all(q == "q1" or q.startswith("panel_") for q in ids)
    opened = first["open_questions"]
    start = versions()
    # A text answer: a new version, no rebuild, the sheets are not stale, waits for the studio
    saved = client.post(
        f"/api/projects/{pid}/answers", json={"id": "q1", "answer": {"text": "нет"}}
    )
    assert saved.json() == {"built": False, "rebuilt": False}
    assert versions() == start + 1
    p = client.get(f"/api/projects/{pid}").json()
    assert p["stale"] is False and state("q1") == "text"
    assert p["open_questions"] == opened - 1 and p["waiting_answers"] == 1
    assert p["answers"] == {"q1": {"text": "нет"}}
    # The studio question is not the client's to answer; nothing changes
    bad = client.post(f"/api/projects/{pid}/answers", json={"id": "q2", "answer": 2700})
    assert bad.status_code == 422
    assert bad.json()["detail"]["issues"][0]["message"] == "на этот вопрос отвечает студия"
    assert (
        client.post(
            f"/api/projects/{pid}/answers/review", json={"id": "q1", "outcome": "resolve"}
        ).status_code
        == 403
    )
    assert versions() == start + 1
    # The studio: a refused value changes nothing, a value is a new version and a rebuild
    client.cookies.set(COOKIE, tokens["a"])
    assert client.get(f"/api/projects/{pid}").json()["can"]["review"] is True
    bad = client.post(f"/api/projects/{pid}/answers", json={"id": "q2", "answer": "много"})
    assert bad.status_code == 422
    assert bad.json()["detail"]["issues"][0]["path"] == "answers.q2"
    saved = client.post(f"/api/projects/{pid}/answers", json={"id": "q2", "answer": 2700})
    assert saved.json() == {"built": True, "rebuilt": True}
    assert state("q2") == "answered" and versions() == start + 2
    # The studio sends the client answer back: no rebuild, the question is open for the client
    review = f"/api/projects/{pid}/answers/review"
    assert client.post(review, json={"id": "q1", "outcome": "return"}).status_code == 422
    back = client.post(review, json={"id": "q1", "outcome": "return", "comment": "Какой?"})
    assert back.json() == {"built": False, "rebuilt": False}
    assert state("q1") == "returned"
    client.cookies.set(COOKIE, tokens["client"])
    p = client.get(f"/api/projects/{pid}").json()
    assert p["answers"]["q1"] == {"text": "нет", "returned": "Какой?"}
    assert p["open_questions"] == opened
    client.post(f"/api/projects/{pid}/answers", json={"id": "q1", "answer": {"text": "есть"}})
    # Taken into account: the question closes and the stage weight changes — a rebuild
    client.cookies.set(COOKIE, tokens["a"])
    done = client.post(review, json={"id": "q1", "outcome": "resolve"})
    assert done.json() == {"built": True, "rebuilt": True}
    assert state("q1") == "answered"
    assert client.post(review, json={"id": "q1", "outcome": "resolve"}).status_code == 422
    with auth.db() as db:
        latest = repo.latest_model(db, uuid.UUID(pid))
        assert latest is not None and latest.user_id is not None
        log = latest.data["answers.yaml"]["log"]
        assert log["q2"]["by"] == "a"
        assert log["q1"]["by"] == "client" and log["q1"]["reviewed_by"] == "a"
        # Each answer and review is an answer revision by its user (db/questions.py)
        q1 = questions.current(db, uuid.UUID(pid))["q1"].row
        steps = [(a.state, a.author_label) for a in questions.history(db, q1)[1]]
        assert steps == [
            ("pending", "client"),
            ("returned", "a"),
            ("pending", "client"),
            ("resolved", "a"),
        ]


def test_wizard_is_one_new_version_by_the_studio_client(
    setup: tuple[TestClient, LocalObjectStore, dict[str, str]], auth: Auth
) -> None:
    client, _, tokens = setup
    pid = tokens["id"]
    url = f"/api/projects/{pid}/wizard"
    variant = {"mode": "economy", "route": "ceiling", "distribution": "boxes"}
    answers = {"panel_input": 40}

    def version() -> int:
        with auth.db() as db:
            latest = repo.latest_model(db, uuid.UUID(pid))
            assert latest is not None
            return latest.version

    start = version()
    client.cookies.set(COOKIE, tokens["b"])  # another firm: the project does not exist for it
    assert client.post(url, json={"variant": variant}).status_code == 404
    client.cookies.set(COOKIE, tokens["client"])  # the studio client sets their flat up
    assert client.post(url, json={}).json() == {"built": False, "rebuilt": False}
    assert version() == start
    saved = client.post(url, json={"variant": variant, "answers": answers})
    assert saved.json() == {"built": True, "rebuilt": True}
    assert version() == start + 1
    client.cookies.set(COOKIE, tokens["a"])
    refused = client.post(url, json={"answers": {"panel_input": -1}})
    assert refused.status_code == 422 and version() == start + 1

    # The client starts the setup over: one new version without the variant and panel answers
    client.cookies.set(COOKIE, tokens["b"])
    assert client.post(f"{url}/reset").status_code == 404
    client.cookies.set(COOKIE, tokens["client"])
    assert client.post(f"{url}/reset").json() == {"built": True, "rebuilt": True}
    assert version() == start + 2
    with auth.db() as db:
        latest = repo.latest_model(db, uuid.UUID(pid))
        assert latest is not None and latest.variant_yaml is None
    assert "panel_input" not in client.get(f"/api/projects/{pid}").json()["answers"]
    assert client.post(f"{url}/reset").json() == {"built": False, "rebuilt": False}
    assert version() == start + 2  # nothing to reset, no version


def test_wizard_keeps_the_setup_talk(
    setup: tuple[TestClient, LocalObjectStore, dict[str, str]], auth: Auth
) -> None:
    """POST /wizard with talk (db/setup_talk.py): kept on the project once
    the save went through, one `at` for all lines, shown to the client and the studio; a new talk
    replaces it, none leaves it, a refused save or a broken talk keeps nothing, the reset leaves
    it. Not a chat message: no thread."""
    client, _, tokens = setup
    pid = tokens["id"]
    url = f"/api/projects/{pid}/wizard"
    talk = [
        {"who": "assistant", "text": "Какой у вас потолок?"},
        {"who": "client", "text": "Натяжной"},
    ]

    def stored() -> Any:
        return client.get(f"/api/projects/{pid}").json()["setup_talk"]

    def threads() -> int:
        with auth.db() as db:
            return int(db.scalar(select(func.count()).select_from(QuestionThread)) or 0)

    def latest() -> tuple[int, int]:
        """The latest model version and the number of builds."""
        with auth.db() as db:
            v = repo.latest_model(db, uuid.UUID(pid))
            assert v is not None
            builds = select(func.count()).select_from(Build)  # the setup has one project
            return v.version, int(db.scalar(builds) or 0)

    client.cookies.set(COOKIE, tokens["client"])
    assert stored() is None
    saved = client.post(url, json={"answers": {"panel_input": 40}, "talk": talk})
    assert saved.json() == {"built": True, "rebuilt": True}
    first = stored()
    assert [(t["who"], t["text"]) for t in first] == [(t["who"], t["text"]) for t in talk]
    assert len({t["at"] for t in first}) == 1 and first[0]["at"]
    client.cookies.set(COOKIE, tokens["a"])  # the studio sees it too
    assert stored() == first

    client.cookies.set(COOKIE, tokens["client"])
    assert client.post(url, json={"variant": {"mode": "economy"}}).status_code == 200
    assert stored() == first  # no talk — untouched
    refused = client.post(url, json={"answers": {"panel_input": -1}, "talk": talk[:1]})
    assert refused.status_code == 422 and stored() == first  # the save failed: nothing kept
    # Only a talk (nothing else chosen): kept, no new version and no rebuild
    before, version = threads(), latest()
    assert client.post(url, json={"talk": talk[1:]}).json() == {"built": False, "rebuilt": False}
    assert latest() == version
    assert [t["text"] for t in stored()] == ["Натяжной"]
    for bad, field in (
        ("x", "talk:"),
        ([{"who": "studio", "text": "a"}], "talk[0].who"),
        ([talk[0], {"who": "client", "text": " "}], "talk[1].text"),
        ([{"who": "client", "text": "a" * 2001}], "talk[0].text"),
        ([talk[0]] * 301, "не больше 300"),
        ([1], "talk[0]:"),
    ):
        r = client.post(url, json={"talk": bad})
        assert r.status_code == 422 and field in r.json()["detail"], (bad, r.text)
    assert [t["text"] for t in stored()] == ["Натяжной"]
    assert client.post(f"{url}/reset").status_code == 200
    assert [t["text"] for t in stored()] == ["Натяжной"]  # the reset leaves it
    client.cookies.set(COOKIE, tokens["b"])  # another firm: the project does not exist for it
    assert client.post(url, json={"talk": talk}).status_code == 404
    assert threads() == before  # not a chat message


def test_answers_need_the_right(
    setup: tuple[TestClient, LocalObjectStore, dict[str, str]],
) -> None:
    client, _, tokens = setup
    client.cookies.set(COOKIE, tokens["b"])
    url = f"/api/projects/{tokens['id']}/answers"
    assert client.post(url, json={"id": "q1", "answer": 1}).status_code == 404


@pytest.mark.usefixtures("plumbing_on")
def test_services_of_the_project_in_the_card(
    setup: tuple[TestClient, LocalObjectStore, dict[str, str]], auth: Auth
) -> None:
    """The admin's ticks (Project.services) reach the card and the project, in catalog order."""
    client, _, tokens = setup
    pid = tokens["id"]
    with auth.db() as db:
        project = db.get(Project, uuid.UUID(pid))
        assert project is not None
        project.services = ["plumbing", "electrical"]
    client.cookies.set(COOKIE, tokens["a"])
    [card] = client.get("/api/projects").json()
    assert card["services"] == ["electrical", "plumbing"]
    p = client.get(f"/api/projects/{pid}").json()
    assert p["services"] == ["electrical", "plumbing"]
    assert p["work"] is False  # tasks are a function: not ticked — no "Tasks" tab


def test_switched_off_service_is_not_in_the_card(
    setup: tuple[TestClient, LocalObjectStore, dict[str, str]], auth: Auth
) -> None:
    """A stored tick of plumbing, switched off in code (db/services.off), does not reach the
    viewer: its sections stay hidden."""
    client, _, tokens = setup
    pid = tokens["id"]
    with auth.db() as db:
        project = db.get(Project, uuid.UUID(pid))
        assert project is not None
        project.services = ["plumbing", "electrical"]
    client.cookies.set(COOKIE, tokens["a"])
    assert client.get(f"/api/projects/{pid}").json()["services"] == ["electrical"]


def test_room_files_are_served_like_project_dxf(
    setup: tuple[TestClient, LocalObjectStore, dict[str, str]], auth: Auth
) -> None:
    """The room files for the installer (rooms.zip, rooms/*.dxf) are in the build's files and
    are served like project.dxf, the free plan too: they close with it in step 2 of
    docs/free-plan.md."""
    client, _, tokens = setup
    pid = tokens["id"]
    client.cookies.set(COOKIE, tokens["a"])
    assert "rooms.zip" in client.get(f"/api/projects/{pid}").json()["files"]
    archive = client.get(f"/api/projects/{pid}/out/rooms.zip")
    assert archive.status_code == 200
    assert zipfile.ZipFile(BytesIO(archive.content)).namelist() == ["r.dxf"]
    assert client.get(f"/api/projects/{pid}/out/rooms/r.dxf").status_code == 200
    assert client.get(f"/api/projects/{pid}/out/project.dxf").status_code == 200
    # Made by the first request (project_store.delivery_file) and kept with the build
    p = client.get(f"/api/projects/{pid}").json()
    assert set(STICKERS_FILES) <= set(p["files"]) and p["building"] is False
    sticker = client.get(f"/api/projects/{pid}/out/{STICKERS_FILES[1]}")
    assert sticker.status_code == 200 and sticker.content.startswith(b"%PDF")
    with auth.db() as db:
        build = db.scalars(select(Build)).one()
        kept = {f.name for f in build.files}
        assert {"rooms.zip", "rooms/r.dxf", *STICKERS_FILES} <= kept


def test_edits_are_built_in_the_background(
    setup: tuple[TestClient, LocalObjectStore, dict[str, str]],
    auth: Auth,
    monkeypatch: pytest.MonkeyPatch,
    tmp_path: Path,
) -> None:
    """With a build queue the edit is saved in the request and built after it: queued, the card
    says building until the build of the new version is there."""
    _, store, tokens = setup
    pid = tokens["id"]
    gate = threading.Event()
    real = ps.build

    def held(*args: Any, **kwargs: Any) -> Build:
        assert gate.wait(30)
        return real(*args, **kwargs)

    monkeypatch.setattr(ps, "build", held)
    builds = BuildQueue(auth.sessions, store, workers=1)
    client = TestClient(create_viewer(tmp_path / "market", auth, store, builds=builds))
    client.cookies.set(COOKIE, tokens["a"])
    before = client.get(f"/api/projects/{pid}").json()
    try:
        url = f"/api/projects/{pid}/wizard"
        bad = client.post(url, json={"variant": {"mode": "cheap"}})
        assert bad.status_code == 422  # checked in the request, as before
        saved = client.post(url, json={"variant": {"mode": "economy", "route": "floor"}})
        assert saved.json() == {"built": False, "rebuilt": True, "queued": True}
        card = client.get(f"/api/projects/{pid}").json()
        assert card["building"] is True and card["stale"] is True
        assert card["built"] == before["built"]  # the old sheets meanwhile
        gate.set()
        builds.join()
    finally:
        gate.set()
        builds.stop()
    card = client.get(f"/api/projects/{pid}").json()
    assert card["building"] is False and card["stale"] is False
    assert card["built"] != before["built"]
