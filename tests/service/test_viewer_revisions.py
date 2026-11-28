"""Project revisions in the database viewer (service/api/viewer_revisions.py and ?revision=N of
viewer_db.py): every side lists them, only the studio fixes, relabels and rebuilds; an older
revision opens read only by the build of its own model version; one without a build is 409 until
the studio rebuilds it, and the rebuild leaves the current build of the viewer as it is."""

from __future__ import annotations

import uuid
from pathlib import Path
from typing import Any

import pytest
from sqlalchemy import Engine, delete

from floorplan_engine.service import project_store as ps
from floorplan_engine.service.api.auth import Auth, AuthConfig
from floorplan_engine.service.db import revisions as rv
from floorplan_engine.service.db.models import Build, Project
from floorplan_engine.service.db.session import make_sessions
from tests.service.test_viewer_threads import SECRET, Setup


@pytest.fixture
def world(pg: Engine, tmp_path: Path) -> Setup:
    """Version 1 (pushed: v1, built), version 2 with the questions (built)."""
    return Setup(Auth(AuthConfig(SECRET, "http://t"), make_sessions(pg)), tmp_path)


def _url(world: Setup, tail: str = "") -> str:
    return f"/api/projects/{world.pid}{tail}"


def _list(world: Setup, who: str) -> dict[str, Any]:
    listed = world.act(who).get(_url(world, "/revisions"))
    assert listed.status_code == 200, listed.text
    data: dict[str, Any] = listed.json()
    return data


def test_the_list_and_who_fixes(world: Setup) -> None:
    studio = _list(world, "a")
    assert (studio["latest_version"], studio["fixed"], studio["can_fix"]) == (2, False, True)
    [v1] = studio["revisions"]
    assert v1["name"] == "v1" and v1["label"] == "После генерации" and v1["version"] == 1
    assert v1["author"] == {"kind": "system", "name": ""}
    assert v1["built"] and v1["artifact"] and not v1["current"] and "report.json" in v1["files"]
    for who in ("client", "code", "installer"):
        assert _list(world, who)["can_fix"] is False
        refused = world.act(who).post(_url(world, "/revisions"), json={"label": "моя"})
        assert refused.status_code == 403, who
    made = world.act("a").post(_url(world, "/revisions"), json={"label": "Правки заказчика"})
    assert made.status_code == 201, made.text
    v2 = made.json()
    assert (v2["number"], v2["label"], v2["version"], v2["current"]) == (
        2,
        "Правки заказчика",
        2,
        True,
    )
    assert v2["author"] == {"kind": "user", "name": "a"} and v2["built"]
    again = world.act("a").post(_url(world, "/revisions"), json={})
    assert again.status_code == 409 and "уже зафиксирована как v2" in again.json()["detail"]
    assert _list(world, "client")["fixed"] is True
    bad = world.act("a").post(_url(world, "/revisions/2/label"), json={"label": 5})
    assert bad.status_code == 422 and bad.json()["detail"].startswith("label:")
    renamed = world.act("a").post(_url(world, "/revisions/2/label"), json={"label": "Правки 28.11"})
    assert renamed.status_code == 200 and renamed.json()["label"] == "Правки 28.11"
    assert world.act("a").post(_url(world, "/revisions/7/label"), json={}).status_code == 404


def test_an_older_revision_opens_by_its_own_build(world: Setup) -> None:
    client = world.act("client")
    current = client.get(_url(world, "/out/report.json")).json()
    old = client.get(_url(world, "/out/report.json?revision=1")).json()
    questions = {q["id"] for q in current.get("questions", [])}
    assert "q1" in questions and "q1" not in {q["id"] for q in old.get("questions", [])}
    manifest = client.get(_url(world, "/sheets?revision=1"))
    assert manifest.status_code == 200, manifest.text
    index = manifest.json()["pages"][0]["index"]
    assert client.get(_url(world, f"/sheets/{index}?revision=1")).status_code == 200
    assert client.get(_url(world, "/result.xlsx?revision=1")).status_code == 200
    missing = client.get(_url(world, "/sheets?revision=5"))
    assert missing.status_code == 404 and missing.json()["detail"].startswith("revision:")


def test_a_revision_without_a_build_is_rebuilt_by_the_studio(world: Setup) -> None:
    with world.auth.db() as db:
        project = db.get(Project, uuid.UUID(world.pid))
        assert project is not None
        v1 = rv.by_number(db, project.id, 1)
        assert v1 is not None
        db.execute(delete(Build).where(Build.model_version_id == v1.model_version_id))
        before = ps.latest_build(db, project)
        assert before is not None
        current_id = before.id
    assert _list(world, "a")["revisions"][0]["built"] is False
    gone = world.act("client").get(_url(world, "/sheets?revision=1"))
    assert gone.status_code == 409 and "пересоберите" in gone.json()["detail"]
    assert world.act("client").post(_url(world, "/revisions/1/build")).status_code == 403
    rebuilt = world.act("a").post(_url(world, "/revisions/1/build"))
    assert rebuilt.status_code == 200, rebuilt.text
    assert rebuilt.json()["built"] and rebuilt.json()["version"] == 1
    assert world.act("client").get(_url(world, "/sheets?revision=1")).status_code == 200
    with world.auth.db() as db:
        project = db.get(Project, uuid.UUID(world.pid))
        assert project is not None
        after = ps.latest_build(db, project)
        assert after is not None and after.id == current_id  # the viewer still shows version 2
    assert world.act("a").post(_url(world, "/revisions/4/build")).status_code == 404
