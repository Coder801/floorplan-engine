"""The full wiring variants comparison by request (service/api/viewer_variants.py): over a folder
and from the database — counted once per build and kept, 404 without a build or variants, the
rights of reading the sheets."""

from __future__ import annotations

from pathlib import Path
from typing import Any

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import Engine, select

from floorplan_engine.electrical.price_list import PriceSource
from floorplan_engine.pipeline import OUT_DIR, VARIANTS_FILE, build_project
from floorplan_engine.pipeline import variants as pipeline_variants
from floorplan_engine.service import project_store as ps
from floorplan_engine.service import sync
from floorplan_engine.service.api.auth import COOKIE, Auth, AuthConfig
from floorplan_engine.service.api.viewer import create_viewer
from floorplan_engine.service.db import access as acc
from floorplan_engine.service.db.models import BuildFile, Project
from floorplan_engine.service.db.session import make_sessions
from floorplan_engine.service.objects import LocalObjectStore
from tests.electrical.test_variants import _project

SECRET = "x" * 40


def _counting(monkeypatch: pytest.MonkeyPatch) -> list[Path]:
    """Count the comparisons really made (pipeline.variant_comparison)."""
    calls: list[Path] = []
    real = pipeline_variants.variant_comparison

    def counted(project: Path, prices_from: PriceSource | None = None) -> dict[str, Any] | None:
        calls.append(project)
        return real(project, prices_from)

    monkeypatch.setattr(pipeline_variants, "variant_comparison", counted)
    return calls


def test_folder_comparison_is_counted_once_per_build(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    project = _project(tmp_path)
    client = TestClient(create_viewer(tmp_path))
    url = "/api/projects/kv/variants"
    assert client.get(url).status_code == 404  # not built yet
    assert client.get("/api/projects/nope/variants").status_code == 404
    build_project(project)
    calls = _counting(monkeypatch)
    response = client.get(url)
    assert response.status_code == 200
    block = response.json()
    assert block["complete"] is True and block["active"] == "standard-ceiling-boxes"
    assert block["items"][0]["key"] == block["active"] and len(block["items"]) == 12
    assert set(block) == {
        "active",
        "default",
        "conduit",
        "led",
        "routes",
        "items",
        "complete",
    }
    assert client.get(url).json() == block and len(calls) == 1  # kept: not counted again
    assert (project / OUT_DIR / VARIANTS_FILE).is_file()
    # The kept comparison is not an out/ file for download
    assert VARIANTS_FILE not in client.get("/api/projects/kv").json()["files"]
    build_project(project)  # a new build: counted again
    assert client.get(url).json() == block and len(calls) == 2


def test_folder_project_without_variants(tmp_path: Path) -> None:
    project = _project(tmp_path)
    (project / "electrical.yaml").unlink()
    build_project(project)
    response = TestClient(create_viewer(tmp_path)).get("/api/projects/kv/variants")
    assert response.status_code == 404 and "нет вариантов" in response.json()["detail"]


@pytest.fixture
def auth(pg: Engine) -> Auth:
    return Auth(AuthConfig(SECRET, "http://t"), make_sessions(pg))


def _login(auth: Auth, sub: str) -> str:
    info = {"sub": sub, "email": f"{sub}@example.com", "email_verified": True, "name": sub}
    return auth._finish_login(info, None, "pytest")[0]


def test_db_comparison_is_kept_as_a_build_file(
    auth: Auth, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    store = LocalObjectStore(tmp_path / "store")
    tokens = {name: _login(auth, name) for name in ("a", "b", "client")}
    with auth.db() as db:
        a, b = acc.session_user(db, tokens["a"]), acc.session_user(db, tokens["b"])
        assert a is not None and b is not None
        firm = acc.register_firm(db, a, "А", "electric")
        acc.register_firm(db, b, "Б", "design")
        pushed = sync.push(db, store, _project(tmp_path), firm)
        project_id, pid = pushed.project.id, str(pushed.project.id)
        invite = acc.create_invite(db, a, "client", project=pushed.project)
    with auth.db() as db:
        client_user = acc.session_user(db, tokens["client"])
        assert client_user is not None
        acc.accept_invite(db, client_user, invite)
    (tmp_path / "market").mkdir()
    client = TestClient(create_viewer(tmp_path / "market", auth, store))
    url = f"/api/projects/{pid}/variants"
    assert client.get(url).status_code == 401  # not logged in
    calls = _counting(monkeypatch)
    client.cookies.set(COOKIE, tokens["a"])
    response = client.get(url)
    assert response.status_code == 200
    block = response.json()
    assert block["complete"] is True and len(block["items"]) == 12 and len(calls) == 1
    with auth.db() as db:
        p = db.get(Project, project_id)
        assert p is not None
        build = ps.latest_build(db, p)
        assert build is not None
        kept = ps.build_file(db, build, VARIANTS_FILE)
        assert kept is not None and kept.kind == "json"
        assert kept.object_key.endswith(f"/builds/{build.id}/{VARIANTS_FILE}")
    assert client.get(url).json() == block and len(calls) == 1  # the build's file, not counted
    # Not a file for download in the card
    assert VARIANTS_FILE not in client.get(f"/api/projects/{pid}").json()["files"]
    assert client.get(f"{url}?revision=7").status_code == 404  # no such revision
    client.cookies.set(COOKIE, tokens["client"])  # the studio's client reads the sheets: allowed
    assert client.get(url).json() == block and len(calls) == 1
    client.cookies.set(COOKIE, tokens["b"])  # another firm: the project does not exist for it
    assert client.get(url).status_code == 404
    with auth.db() as db:
        files = db.scalars(select(BuildFile).where(BuildFile.name == VARIANTS_FILE)).all()
        assert len(files) == 1  # one count, one file
