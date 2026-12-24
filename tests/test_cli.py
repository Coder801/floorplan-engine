from __future__ import annotations

import importlib
import os
from pathlib import Path
from types import SimpleNamespace
from typing import Any
from unittest.mock import MagicMock

import pytest
import typer
from typer.testing import CliRunner

import floorplan_engine
from floorplan_engine import cli
from floorplan_engine.cli import app
from floorplan_engine.drawing.symbols import SYMBOLS
from floorplan_engine.service.objects import LocalObjectStore

runner = CliRunner()


def test_symbols_export(tmp_path: Path) -> None:
    result = runner.invoke(app, ["symbols", str(tmp_path / "sym")])
    assert result.exit_code == 0, result.output
    # A file per block: the low-voltage cabinet shares the panel block
    assert len(list((tmp_path / "sym").glob("*.dxf"))) == len({s.block for s in SYMBOLS.values()})


def test_load_env_reads_dotenv_without_overriding(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """.env into the environment: comments and quotes are stripped, values already in the
    environment win.
    """
    from floorplan_engine.cli import load_env

    env = tmp_path / ".env"
    env.write_text(
        '# вход\nSHTROBA_T_A=on\nexport SHTROBA_T_B="x y"\nSHTROBA_T_C=1   # гость\n'
        "SHTROBA_T_D=from-file\nбез знака равно\n",
        "utf-8",
    )
    for key in ("SHTROBA_T_A", "SHTROBA_T_B", "SHTROBA_T_C"):
        monkeypatch.delenv(key, raising=False)
    monkeypatch.setenv("SHTROBA_T_D", "from-env")
    load_env(env)
    assert os.environ["SHTROBA_T_A"] == "on"
    assert os.environ["SHTROBA_T_B"] == "x y"
    assert os.environ["SHTROBA_T_C"] == "1"
    assert os.environ["SHTROBA_T_D"] == "from-env"
    for key in ("SHTROBA_T_A", "SHTROBA_T_B", "SHTROBA_T_C"):
        monkeypatch.delenv(key)
    load_env(tmp_path / "нет.env")  # no file: nothing


def test_dev_viewer_factory_reads_projects_from_env(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """`dev` restarts the API on code changes: the factory takes the projects folder from the
    environment.
    """
    from fastapi.testclient import TestClient

    from floorplan_engine.cli import DEV_PROJECTS_ENV, dev_viewer

    (tmp_path / "kv1").mkdir()
    (tmp_path / "kv1" / "room.yaml").write_text("name: x\n", "utf-8")
    monkeypatch.setenv(DEV_PROJECTS_ENV, str(tmp_path))
    monkeypatch.delenv("SHTROBA_AUTH", raising=False)
    monkeypatch.delenv("SHTROBA_STORAGE", raising=False)  # .env may set db: folders here
    names = [p["name"] for p in TestClient(dev_viewer()).get("/api/projects").json()]
    assert names == ["kv1"]


def test_dev_watches_the_whole_package(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    """After code changes uvicorn restarts the API by the factory path: nothing here starts."""
    from floorplan_engine.cli import DEV_PROJECTS_ENV

    runs: list[tuple[tuple[object, ...], dict[str, object]]] = []
    monkeypatch.setattr("uvicorn.run", lambda *a, **k: runs.append((a, k)))
    popen = MagicMock()
    monkeypatch.setattr("subprocess.Popen", popen)
    monkeypatch.setattr("shutil.which", lambda name: "npm")
    monkeypatch.setattr("floorplan_engine.cli.load_env", lambda path: None)
    monkeypatch.setenv(DEV_PROJECTS_ENV, "")  # the command sets it: restored after the test
    (tmp_path / "web" / "node_modules").mkdir(parents=True)
    (tmp_path / "web" / "package.json").write_text("{}", "utf-8")
    args = ["dev", "--projects", str(tmp_path), "--web", str(tmp_path / "web")]
    args += ["--admin", str(tmp_path / "admin")]
    assert runner.invoke(app, args).exit_code == 0
    ((target,), options) = runs[0]
    assert popen.call_count == 1  # no admin/ next to it: the viewer page only
    assert options["reload_dirs"] == [str(Path(floorplan_engine.__file__).resolve().parent)]
    module, factory = str(target).split(":")
    assert callable(getattr(importlib.import_module(module), factory))


def test_dev_starts_the_admin_too(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    """With admin/ the admin dev server starts next to the page (5173/admin/ proxies to it), and
    Ctrl+C stops both."""
    from floorplan_engine.cli import DEV_PROJECTS_ENV

    monkeypatch.setattr("uvicorn.run", lambda *a, **k: None)
    popen = MagicMock()
    monkeypatch.setattr("subprocess.Popen", popen)
    monkeypatch.setattr("shutil.which", lambda name: "npm")
    monkeypatch.setattr("floorplan_engine.cli.load_env", lambda path: None)
    monkeypatch.setenv(DEV_PROJECTS_ENV, "")
    for name in ("web", "admin"):
        (tmp_path / name / "node_modules").mkdir(parents=True)
        (tmp_path / name / "package.json").write_text("{}", "utf-8")
    args = ["dev", "--projects", str(tmp_path), "--web", str(tmp_path / "web")]
    args += ["--admin", str(tmp_path / "admin")]
    assert runner.invoke(app, args).exit_code == 0
    assert [c.kwargs["cwd"] for c in popen.call_args_list] == [tmp_path / "web", tmp_path / "admin"]
    assert popen.return_value.terminate.call_count == 2


def test_serve_refuses_a_public_address_without_login(monkeypatch: pytest.MonkeyPatch) -> None:
    # Not the environment: the command reads .env itself, and a developer's has login on
    monkeypatch.setattr("floorplan_engine.cli._viewer_auth", lambda: None)
    monkeypatch.setattr("uvicorn.run", lambda *a, **k: pytest.fail("сервер запущен"))
    result = runner.invoke(app, ["serve", "--host", "0.0.0.0"])
    assert result.exit_code == 2
    assert "SHTROBA_AUTH" in result.output


def test_analyze_stages_are_checked_before_any_llm_call(tmp_path: Path) -> None:
    result = runner.invoke(app, ["analyze", str(tmp_path), "--stages", "furniture,plan"])
    assert result.exit_code == 1 and "furniture, floor_heating" in result.output
    result = runner.invoke(app, ["analyze", str(tmp_path), "--stages", "furniture"])
    assert result.exit_code == 1 and "room.yaml" in result.output  # no model to work over


def test_trace_writes_the_svg_and_refuses_an_empty_filter(tmp_path: Path) -> None:
    from tests.electrical.test_variants import _project

    project = _project(tmp_path)
    result = runner.invoke(app, ["trace", str(project), "--line", "wire_1", "--cost"])
    assert result.exit_code == 0, result.output
    assert "wire_1" in result.output
    assert (project / "out" / "debug" / "trace-wire_1.svg").is_file()
    result = runner.invoke(app, ["trace", str(project), "--group", "нет"])
    assert result.exit_code == 1 and "Нет линий" in result.output


@pytest.mark.parametrize(
    ("env", "daily"),
    [({}, 20.0), ({"SHTROBA_ASSISTANT_DAILY_USD": "2.5"}, 2.5)],
)
def test_assistant_from_the_environment(
    env: dict[str, str], daily: float, monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    notifier = object()
    auth: Any = SimpleNamespace(sessions=None, notifier=notifier)
    for name in (
        "SHTROBA_ASSISTANT",
        "SHTROBA_ASSISTANT_MODEL",
        "SHTROBA_ASSISTANT_ANSWER_MODEL",
        "SHTROBA_ASSISTANT_DAILY_USD",
    ):
        monkeypatch.delenv(name, raising=False)
    store = LocalObjectStore(tmp_path)
    assert cli._assistant(auth, store) is None
    monkeypatch.setenv("SHTROBA_ASSISTANT", "api")
    for name, value in env.items():
        monkeypatch.setenv(name, value)
    replies = cli._assistant(auth, store)
    assert replies is not None and replies.daily_usd == daily
    assert replies.cards is not None  # plain questions about an object — from the builds
    assert replies.make_answer is not None  # «почему» and mounting — the second call (Sonnet)
    assert replies.notifier is notifier  # a message that goes to the studio is told of


@pytest.mark.parametrize(
    ("name", "value"),
    [
        ("SHTROBA_ASSISTANT_DAILY_USD", "много"),
        ("SHTROBA_ASSISTANT_DAILY_USD", "-1"),
        ("SHTROBA_ASSISTANT_DAILY_USD", "nan"),
        ("SHTROBA_ASSISTANT_MODEL", "claude-unpriced"),
        ("SHTROBA_ASSISTANT_ANSWER_MODEL", "claude-unpriced"),
    ],
)
def test_assistant_does_not_start_without_a_working_limit(
    name: str,
    value: str,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
    tmp_path: Path,
) -> None:
    monkeypatch.setenv("SHTROBA_ASSISTANT", "api")
    monkeypatch.setenv(name, value)
    auth: Any = SimpleNamespace(sessions=None)
    with pytest.raises(typer.Exit):
        cli._assistant(auth, LocalObjectStore(tmp_path))
    assert value in capsys.readouterr().err


def test_build_names_the_room_files(tmp_path: Path) -> None:
    """build prints the archive of the room files for the installer and their folder."""
    from tests.pipeline.test_rooms import _flat

    project = _flat(tmp_path / "kv")
    result = runner.invoke(app, ["build", str(project)])
    assert result.exit_code == 0, result.output
    line = next(s for s in result.output.splitlines() if "rooms.zip" in s)
    assert "DXF по комнатам для монтажника" in line and "1 шт." in line
