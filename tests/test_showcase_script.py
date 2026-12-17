"""Fixture of the Storybook showcase (scripts/showcase.py): the title block is dropped, room
labels are found where the build put them, the font is the sheet's own."""

from __future__ import annotations

import importlib.util
import json
import sys
import zipfile
from pathlib import Path
from typing import Any

import pytest

from floorplan_engine.epd.artifact import FORMAT_NAME, FORMAT_VERSION, MANIFEST

ROOT = Path(__file__).resolve().parents[1]
spec = importlib.util.spec_from_file_location("showcase", ROOT / "scripts" / "showcase.py")
assert spec is not None and spec.loader is not None
showcase = importlib.util.module_from_spec(spec)
sys.modules["showcase"] = showcase
spec.loader.exec_module(showcase)


def _label(name: str, area: str, x: float, y: float) -> str:
    """A room label as the build draws it: the name (cap 2.5) above, the area (cap 1.8) below,
    each line centred on x, from the sheet font itself, Y down."""
    font = showcase.sheet_font()
    out = []
    for text, h, base in ((name, 2.5, y - 0.75), (area + showcase.AREA_SUFFIX, 1.8, y + 3.5)):
        left = x - h * font.text_width(text) / 2
        for ch in text:
            glyph = showcase.glyph_path(font.text_path(ch))
            out.append(_moved(glyph, left, base, h))
            left += h * (font.text_width("x" + ch) - font.text_width("x"))
    return "".join(out)


def _moved(d: str, x: float, y: float, h: float) -> str:
    tokens = showcase._TOKEN.findall(d)
    out, odd = [], False
    for tok in tokens:
        if tok in "MLQCZ":
            out.append(tok)
            continue
        out.append(f"{(y if odd else x) + float(tok) * h:.4f} ")
        odd = not odd
    return "".join(out)


def _plan() -> dict[str, Any]:
    return {
        "name": "01 План",
        "stage": "plan",
        "format": "A3",
        "size": [420, 297],
        "background": "#fff",
        "model": [0.04, 0, 297],
        "view": [0, 0, 420, 297],
        "items": [
            {
                "k": "f",
                "c": "#000000",
                "l": "A-SHEET",
                "d": "M0 0L1 1Z",
            },  # title block: the address
            {"k": "s", "c": "#000000", "l": "A-WALL", "o": "wall:a", "d": "M0 0L100 0"},
            {
                "k": "f",
                "c": "#000000",
                "l": "A-TEXT",
                "o": "room:bedroom",
                "d": _label("Спальня", "10,37", 200, 100),
            },
        ],
        "tables": [
            {
                "title": "Експлікація",
                "columns": ["№", "Найменування", "Площа, м²"],
                "align": ["c", "l", "c"],
                "rows": [{"cells": ["1", "Спальня", "10,37"], "keys": ["room:bedroom", "wall:a"]}],
            }
        ],
    }


def _wiring() -> dict[str, Any]:
    return {
        "name": "04 Проводка",
        "stage": "wiring",
        "size": [420, 297],
        "scene": {"walls": []},
        "estimate": {"title": "Кошторис", "rows": []},
        "objects": {"wire:1": {"title": "QF1"}},
        "items": [
            {"k": "s", "c": "#f00", "l": "W-CABLE-LIGHT", "o": "wire:1", "d": "M0 0L1 0"},
            {"k": "f", "c": "#000", "l": "W-TEXT", "o": "wire:1", "d": "M0 0Z"},
            {"k": "s", "c": "#000", "l": "A-DIMS", "d": "M0 0L1 0"},
        ],
    }


def _epd(path: Path, pages: list[dict[str, Any]]) -> Path:
    path.parent.mkdir(parents=True)
    with zipfile.ZipFile(path, "w") as zf:
        files = [f"p{i}.json" for i in range(len(pages))]
        manifest = {
            "format": FORMAT_NAME,
            "version": FORMAT_VERSION,
            "pages": [{"file": f} for f in files],
        }
        zf.writestr(MANIFEST, json.dumps(manifest))
        for f, page in zip(files, pages, strict=True):
            zf.writestr(f, json.dumps(page))
    return path


def test_a_label_is_found_where_the_build_put_it() -> None:
    lines = showcase.room_labels(_plan())
    assert [(r["key"], r["name"], r["area"]) for r in lines] == [
        ("room:bedroom", "Спальня", "10,37")
    ]
    name, area = lines[0]["lines"]
    assert name["x"] == pytest.approx(200, abs=0.01) and name["h"] == pytest.approx(2.5, abs=0.01)
    assert name["y"] == pytest.approx(99.25, abs=0.01)
    assert area["x"] == pytest.approx(200, abs=0.01) and area["h"] == pytest.approx(1.8, abs=0.01)
    assert area["y"] == pytest.approx(103.5, abs=0.01)


def test_a_label_of_another_font_is_left_alone(capsys: pytest.CaptureFixture[str]) -> None:
    plan = _plan()
    plan["tables"][0]["rows"][0]["cells"][1] = "Вітальня-кухня"  # not what the outline says
    assert showcase.room_labels(plan) == []
    assert "room:bedroom" in capsys.readouterr().err


def test_the_fixture_has_no_title_block_and_no_labels_of_wiring(tmp_path: Path) -> None:
    project = tmp_path / "kv"
    _epd(project / "out" / "project.epd", [_plan(), _wiring()])
    out = tmp_path / "fixture"
    showcase.export(project, out)
    plan = json.loads((out / "plan.json").read_text(encoding="utf-8"))
    assert {it["l"] for it in plan["items"]} == {"A-WALL", "A-TEXT"}
    assert plan["labels"][0]["key"] == "room:bedroom"
    wiring = json.loads((out / "wiring.json").read_text(encoding="utf-8"))
    assert [it["l"] for it in wiring["items"]] == ["W-CABLE-LIGHT"]
    assert wiring["objects"] == {} and wiring["scene"] == {"walls": []}
    glyphs = json.loads((out / "glyphs.json").read_text(encoding="utf-8"))["glyphs"]
    assert {"С", "ї", "²", "W"} <= glyphs.keys() and glyphs["С"]["d"].startswith("M")


def test_without_a_build_it_says_so(tmp_path: Path) -> None:
    with pytest.raises(SystemExit, match="нет артефакта"):
        showcase.export(tmp_path / "kv", tmp_path / "fixture")
