"""Допущения кодом для YAML сессии (scripts/fill_defaults.py): dry-run и --write."""

from __future__ import annotations

import importlib.util
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
spec = importlib.util.spec_from_file_location(
    "fill_defaults", ROOT / "scripts" / "fill_defaults.py"
)
assert spec is not None and spec.loader is not None
script = importlib.util.module_from_spec(spec)
sys.modules["fill_defaults"] = script
spec.loader.exec_module(script)

ELEC = "points:\n  - { id: a, room: r, wall: w1, offset: 100, type: socket }\n"
INTAKE = "sources: []\nquestions: []\n"


def _project(tmp_path: Path) -> Path:
    (tmp_path / "electrical.yaml").write_text(ELEC, encoding="utf-8")
    (tmp_path / "intake.yaml").write_text(INTAKE, encoding="utf-8")
    return tmp_path


def test_dry_run_prints_and_writes_nothing(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    project = _project(tmp_path)
    assert script.main([str(project)]) == 0
    out = capsys.readouterr().out
    assert "добавил бы" in out and "a.height = 300" in out and "typical_socket_height" in out
    assert (project / "electrical.yaml").read_text("utf-8") == ELEC


def test_write_then_nothing_left(tmp_path: Path, capsys: pytest.CaptureFixture[str]) -> None:
    project = _project(tmp_path)
    assert script.main([str(project), "--write"]) == 0
    assert "height: 300" in (project / "electrical.yaml").read_text("utf-8")
    capsys.readouterr()
    assert script.main([str(project)]) == 0
    assert "добавлять нечего" in capsys.readouterr().out


def test_missing_folder(tmp_path: Path) -> None:
    assert script.main([str(tmp_path / "нет")]) == 2
