"""Notes on sheets in the database viewer (service/api/viewer_notes.py and the note side of
viewer_threads.py): every project role puts a pin on a point or a wall of the latest build, a
wrong anchor is 422, each side sees the notes of its own authors, a view code only reads, the
redraw builds once and resolves the applied notes or leaves them with a system message."""

from __future__ import annotations

import uuid
from typing import Any

import pytest
import yaml
from sqlalchemy import Engine

from floorplan_engine.service import project_store as ps
from floorplan_engine.service.api.auth import Auth, AuthConfig
from floorplan_engine.service.db import access_codes, notes, threads
from floorplan_engine.service.db import repositories as repo
from floorplan_engine.service.db.models import Project, QuestionThread
from floorplan_engine.service.db.session import make_sessions
from tests.service.test_viewer_threads import SECRET, Setup

PIN: dict[str, Any] = {
    "anchor_key": "point:s1",
    "anchor_sheet": "electrical",
    "anchor_at": {"plan": [500, 100]},
    "text": "розетку на 200 правее",
}


@pytest.fixture
def world(pg: Engine, tmp_path: Any) -> Setup:
    return Setup(Auth(AuthConfig(SECRET, "http://t"), make_sessions(pg)), tmp_path)


def _pin(world: Setup, who: str, **change: Any) -> Any:
    return world.act(who).post(f"/api/projects/{world.pid}/notes", json={**PIN, **change})


def _notes(world: Setup, who: str) -> dict[int, dict[str, Any]]:
    listed = world.act(who).get(world.url("?kind=note"))
    assert listed.status_code == 200, listed.text
    return {t["number"]: t for t in listed.json()["threads"]}


def _apply(world: Setup, number: int) -> None:
    """The note accepted and edited by the AI (as answer_check does), committed."""
    with world.auth.db() as db:
        project = db.get(Project, world.pid)
        assert project is not None
        thread = next(
            t for t in db.query(QuestionThread).filter_by(project_id=project.id, number=number)
        )
        threads.accept(db, thread, threads.messages(db, thread)[0])
        latest = repo.latest_model(db, project.id)
        assert latest is not None
        version = repo.add_model_version(db, project.id, repo.model_files(latest), "analyzer")
        notes.apply(db, thread, version.id)


def test_every_role_pins_and_each_side_sees_its_own(world: Setup) -> None:
    made = _pin(world, "client")
    assert made.status_code == 201, made.text
    note = made.json()
    assert (note["kind"], note["number"], note["audience"], note["state"]) == (
        "note",
        1,
        "client",
        "open",
    )
    assert note["anchor"] == {
        "key": "point:s1",
        "sheet": "electrical",
        "at": {"plan": [500, 100]},
        "present": True,
    }
    assert note["mine"] is True
    assert note["question"] is None and note["model_version"] is not None
    assert note["messages"][0]["text"] == PIN["text"] and note["messages"][0]["mine"]
    assert note["waiting_for"] == "studio"
    wall = {"anchor_key": "wall:r.w2", "anchor_sheet": "plan"}
    assert _pin(world, "installer", **wall).json()["audience"] == "installer"
    assert _pin(world, "code").json()["audience"] == "client"
    assert _pin(world, "a", text="проверить").json()["audience"] == "studio"
    assert set(_notes(world, "a")) == {1, 2, 3, 4}
    assert set(_notes(world, "client")) == set(_notes(world, "code")) == {1, 3}
    assert set(_notes(world, "installer")) == {2}
    # The list of question threads has no notes; a note of another side is 404
    assert all(t["kind"] == "question" for t in world.act("a").get(world.url()).json()["threads"])
    other = _notes(world, "a")[2]["id"]
    assert world.act("client").get(world.url(f"/{other}")).status_code == 404
    assert world.act("a").get(world.url("?kind=pin")).status_code == 422


def test_a_wrong_anchor_is_422(world: Setup) -> None:
    for change, message in (
        ({"anchor_key": "board:board"}, "заметки на щите пока выключены"),
        ({"anchor_key": "wire:wire_1"}, "только на точку или стену"),
        ({"anchor_key": "point:nope"}, "элемента «point:nope» нет на чертеже"),
        ({"anchor_sheet": "kitchen"}, "листа «kitchen» нет"),
        ({"anchor_at": {"plan": [1]}}, "anchor_at.plan"),
        ({"text": " "}, "text: пустое сообщение"),
    ):
        refused = _pin(world, "a", **change)
        assert refused.status_code == 422, change
        assert message in refused.json()["detail"]
    # The elevation's view of a wall is the wall
    made = _pin(
        world,
        "a",
        anchor_key="elevation:r.w3",
        anchor_sheet="elevations",
        anchor_at={"wall": "r.w3", "x": 1500, "y": 300},
    )
    assert made.status_code == 201, made.text
    anchor = made.json()["anchor"]
    assert anchor["key"] == "wall:r.w3" and anchor["present"] is True
    # The click on the elevation is kept, and its place on the plan is added from the face
    at = anchor["at"]
    assert (at["wall"], at["x"], at["y"]) == ("r.w3", 1500, 300)
    assert len(at["plan"]) == 2 and all(isinstance(v, float) for v in at["plan"])


def test_rights_of_messages_and_a_view_code(world: Setup) -> None:
    number = _pin(world, "code").json()["number"]
    tid = _notes(world, "a")[number]["id"]
    said = world.act("client").post(world.url(f"/{tid}/messages"), json={"text": "и ещё одну"})
    assert said.status_code == 201, said.text
    assert said.json()["waiting_for"] == "studio"
    studio = world.act("a").post(world.url(f"/{tid}/messages"), json={"text": "какую?"})
    assert studio.json()["waiting_for"] == "client"
    # A view code reads the client notes and writes none
    with world.auth.db() as db:
        project = db.get(Project, world.pid)
        assert project is not None
        code = access_codes.issue_code(db, project, None, "Пётр", role="viewer")
    world.client.cookies.clear()
    world.client.post("/api/auth/code", json={"code": code})
    assert world.client.get(world.url("?kind=note")).json()["threads"][0]["id"] == tid
    assert world.client.post(f"/api/projects/{world.pid}/notes", json=PIN).status_code == 403
    refused = world.client.post(world.url(f"/{tid}/messages"), json={"text": "x"})
    assert refused.status_code == 403
    # Accepting and closing stay the studio's; the client cannot redraw
    assert world.act("client").post(world.url(f"/{tid}/close")).status_code == 403
    redraw = world.act("client").post(f"/api/projects/{world.pid}/notes/redraw")
    assert redraw.status_code == 403


def test_redraw_resolves_the_applied_notes(world: Setup) -> None:
    url = f"/api/projects/{world.pid}/notes/redraw"
    assert world.act("a").post(url).json()["detail"] == "правок, которые ждут перерисовки, нет"
    _pin(world, "client")
    _pin(world, "installer", anchor_key="point:k1")
    _apply(world, 1)
    _apply(world, 2)
    assert world.act("a").get(f"/api/projects/{world.pid}").json()["notes_applied"] == 2
    assert world.act("client").get(f"/api/projects/{world.pid}").json()["notes_applied"] == 1
    tid = _notes(world, "a")[1]["id"]
    refused = world.act("client").post(world.url(f"/{tid}/messages"), json={"text": "ну?"})
    assert refused.status_code == 409 and "ждёт перерисовки" in refused.json()["detail"]
    # A check under way: wait for it
    _pin(world, "a", text="третья")
    with world.auth.db() as db:
        third = db.query(QuestionThread).filter_by(number=3).one()
        threads.accept(db, third, threads.messages(db, third)[0])
    busy = world.act("a").post(url)
    assert busy.status_code == 409 and "дождитесь проверки заметок" in busy.json()["detail"]
    with world.auth.db() as db:
        third = db.query(QuestionThread).filter_by(number=3).one()
        threads.reopen(db, third, "проверка не удалась")
    with world.auth.db() as db:
        latest = repo.latest_model(db, uuid.UUID(world.pid))
        assert latest is not None
        target = latest.version
    started = world.act("a").post(url)
    assert started.status_code == 202, started.text
    body = started.json()
    assert (body["state"], body["version"], body["applied"]) == ("queued", target, 2)
    assert body["build"] is None and body["error"] is None
    # The run is over (TestClient runs the background task before it returns): built
    done = world.act("a").get(url).json()
    assert (done["state"], done["version"], done["applied"], done["error"]) == (
        "built",
        target,
        0,
        None,
    )
    assert done["build"] is not None
    states = {n: t["state"] for n, t in _notes(world, "a").items()}
    assert states == {1: "resolved", 2: "resolved", 3: "open"}
    assert world.act("a").get(f"/api/projects/{world.pid}").json()["notes_applied"] == 0


def test_a_redraw_that_did_not_come_out(world: Setup, monkeypatch: pytest.MonkeyPatch) -> None:
    _pin(world, "a")
    _apply(world, 1)

    def broken(*args: Any, **kwargs: Any) -> Any:
        raise RuntimeError("трасса не найдена")

    monkeypatch.setattr(ps, "build", broken)
    assert world.act("a").post(f"/api/projects/{world.pid}/notes/redraw").status_code == 202
    note = world.act("a").get(world.url(f"/{_notes(world, 'a')[1]['id']}")).json()
    assert note["state"] == "applied"
    assert note["messages"][-1]["text"] == "Чертёж не перерисован: трасса не найдена"
    assert note["messages"][-1]["author"] == "system"
    status = world.act("a").get(f"/api/projects/{world.pid}/notes/redraw").json()
    assert (status["state"], status["error"], status["applied"]) == (
        "failed",
        "трасса не найдена",
        1,
    )


def test_redraw_status_without_a_run_here(world: Setup) -> None:
    """Another server's run, or none: the latest build of the latest model version."""
    url = f"/api/projects/{world.pid}/notes/redraw"
    first = world.act("client").get(url).json()  # read right: view
    assert first["state"] == "built" and first["build"] is not None
    _pin(world, "a")
    _apply(world, 1)  # a new model version, not built yet
    assert world.act("a").get(url).json()["state"] == "idle"


def test_mine_and_present(world: Setup) -> None:
    """mine — the caller wrote the thread's first message (the same user or access code);
    present — the note's element is on the latest build."""
    _pin(world, "client")
    _pin(world, "code")
    with world.auth.db() as db:
        project = db.get(Project, uuid.UUID(world.pid))
        assert project is not None
        other = access_codes.issue_code(db, project, None, "Иван", role="client_code")
    assert [t["mine"] for t in _notes(world, "client").values()] == [True, False]
    assert [t["mine"] for t in _notes(world, "code").values()] == [False, True]
    world.client.cookies.clear()
    world.client.post("/api/auth/code", json={"code": other})  # the same label, another code
    listed = world.client.get(world.url("?kind=note")).json()["threads"]
    assert [t["mine"] for t in listed] == [False, False]
    assert not any(t["messages"][0]["mine"] for t in listed)
    # Question threads too: the client wrote the first message of q1
    q1 = world.threads("client")["q1"]
    assert q1["mine"] is False
    world.act("client").post(world.url(f"/{q1['id']}/messages"), json={"text": "обмер есть"})
    assert world.threads("client")["q1"]["mine"] is True
    assert world.threads("a")["q1"]["mine"] is False
    # The point is gone from the latest build: the pin is grey
    assert all(t["anchor"]["present"] for t in _notes(world, "a").values())
    with world.auth.db() as db:
        project = db.get(Project, uuid.UUID(world.pid))
        assert project is not None
        latest = repo.latest_model(db, project.id)
        assert latest is not None and latest.electrical_yaml is not None
        data = yaml.safe_load(latest.electrical_yaml)
        data["points"] = [p for p in data["points"] if p["id"] != "s1"]
        files = {**repo.model_files(latest), "electrical.yaml": yaml.safe_dump(data)}
        ps.build(db, world.store, project, repo.add_model_version(db, project.id, files, "user"))
    assert not any(t["anchor"]["present"] for t in _notes(world, "a").values())
