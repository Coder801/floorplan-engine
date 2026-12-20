"""Plain note commands done by the code, without the AI (service/analysis/quick_notes.py): delete
a point (with its controls and cable references), shift it along the wall or in height, set its
height; the other lines and comments of electrical.yaml stay as they were. Anything else is None —
the AI edits it."""

from __future__ import annotations

from typing import Any

import pytest
import yaml

from floorplan_engine.service.analysis import check_answer as ca
from floorplan_engine.service.analysis.quick_notes import Command, note_edit, parse_command
from floorplan_engine.validation.issues import ELECTRICAL_FILE, ROOM_FILE
from tests.conftest import make_plan
from tests.electrical.test_estimate import RECT

# The rectangle walks clockwise from w1 (up): w2 runs right (+x), w3 down, w4 left (−x)
ROOM = yaml.safe_dump(make_plan(RECT).model_dump(mode="json", exclude_none=True))
FLOW = """\
points:
  # --- Комната
  - { id: s1, room: r, wall: w3, offset: 500, type: socket, height: 300, group: QF2 }  # PDF
  - { id: s2, room: r, wall: w2, offset: 1000, type: socket, height: 300, group: QF2 }
  - { id: s4, room: r, wall: w4, offset: 1000, type: socket, height: 300, group: QF2 }
  - { id: k1, room: r, wall: w3, offset: 2500, type: switch, height: 900, controls: [l1, s1], group: QF1 }
  - { id: l1, room: r, type: downlight, ceiling: [1000, 1500], group: QF1 }
cables:
  - { id: cable_1, from: board, to: [s1, s2, s4], group: QF2, cable: "3x2.5" }  # розетки
  - { id: cable_2, from: board, to: [k1, l1], group: QF1, cable: "3x1.5" }
"""  # noqa: E501


def note(text: str, at: dict[str, Any] | None = None, key: str = "point:s1", **over: Any) -> Any:
    files = over.pop("files", {ROOM_FILE: ROOM, ELECTRICAL_FILE: FLOW})
    return ca.NoteInput(
        number=3,
        author="client",
        anchor_key=key,
        anchor_sheet="electrical",
        anchor_at=at or {"plan": [500.0, 100.0]},
        messages=[],
        accepted=text,
        files=files,
        **over,
    )


def points(verdict: ca.Verdict | None) -> dict[str, dict[str, Any]]:
    assert verdict is not None
    data = yaml.safe_load(verdict.files[ELECTRICAL_FILE])
    return {p["id"]: p for p in data["points"]}


@pytest.mark.parametrize(
    ("text", "command"),
    [
        ("удалить", Command("delete")),
        ("Удали эту розетку, пожалуйста", Command("delete")),
        ("видалити точку", Command("delete")),
        ("delete", Command("delete")),
        ("сдвинуть на 200 мм влево", Command("shift", 200.0, "left")),
        ("перемістити на 15 см праворуч", Command("shift", 150.0, "right")),
        ("move 100mm right", Command("shift", 100.0, "right")),
        ("на 150 ниже", Command("shift", 150.0, "lower")),
        ("підняти на 100", Command("shift", 100.0, "higher")),
        ("сдвинь на 2 см вверх", Command("shift", 20.0, "up")),
        ("высота 1100", Command("height", 1100.0)),
        ("на 1100 от пола", Command("height", 1100.0)),
        ("висота 1,1 м", Command("height", 1100.0)),
        ("height 1100 mm", Command("height", 1100.0)),
        ("h=1100", Command("height", 1100.0)),
    ],
)
def test_plain_commands(text: str, command: Command) -> None:
    assert parse_command(text) == command


@pytest.mark.parametrize(
    "text",
    [
        "не удалять",
        "удалить и поставить новую",
        "розетку s1 на 1100 от пола",  # an id: two numbers and an unknown word
        "сдвинуть вправо",  # no number: by the click, the AI
        "сдвинуть на 200",  # no direction
        "на 200 вправо и на 100 выше",
        "поднять на высоту 1100",  # a shift or a height?
        "вправо на высоту 1100",
        "на -200 вправо",
        "высота 1100?",
        "розетку повыше",
        "",
    ],
)
def test_anything_else_is_not_a_command(text: str) -> None:
    assert parse_command(text) is None


def test_delete_takes_the_references_away_and_keeps_the_rest() -> None:
    verdict = note_edit(note("удалить"))
    assert verdict is not None and verdict.satisfied
    text = verdict.files[ELECTRICAL_FILE]
    assert text == FLOW.replace(
        "  - { id: s1, room: r, wall: w3, offset: 500, type: socket, height: 300, group: QF2 }"
        "  # PDF\n",
        "",
    ).replace("controls: [l1, s1]", "controls: [l1]").replace("to: [s1, s2, s4]", "to: [s2, s4]")
    assert verdict.changes == [
        "electrical.yaml: точка s1 удалена",
        "electrical.yaml: k1.controls без s1",
        "electrical.yaml: cable_1.to без s1",
    ]
    assert "без ИИ" in verdict.reason
    # The last and the only item of a list go with their comma
    last = note_edit(note("видалити", key="point:s4"))
    assert last is not None and "to: [s1, s2]" in last.files[ELECTRICAL_FILE]
    alone = FLOW.replace("controls: [l1, s1]", "controls: [s1]")
    only = note_edit(note("delete", files={ROOM_FILE: ROOM, ELECTRICAL_FILE: alone}))
    assert only is not None and "controls: []" in only.files[ELECTRICAL_FILE]


def test_delete_a_point_named_elsewhere_goes_to_the_ai() -> None:
    lone = FLOW.replace("to: [k1, l1]", "to: [k1]")
    # A cable that would feed nothing, a cable from the point: the AI decides
    assert note_edit(note("удалить", key="point:k1", files={ELECTRICAL_FILE: lone})) is None
    fed = FLOW.replace("from: board, to: [k1, l1]", "from: s2, to: [k1, l1]")
    assert note_edit(note("удалить", key="point:s2", files={ELECTRICAL_FILE: fed})) is None


def test_block_style_yaml_is_edited_in_place() -> None:
    block = yaml.safe_dump(yaml.safe_load(FLOW), allow_unicode=True, sort_keys=False)
    files = {ROOM_FILE: ROOM, ELECTRICAL_FILE: block}
    gone = note_edit(note("удалить", files=files))
    assert set(points(gone)) == {"s2", "s4", "k1", "l1"}
    assert points(gone)["k1"]["controls"] == ["l1"]
    higher = note_edit(note("высота 1100", files=files))
    assert points(higher)["s1"]["height"] == 1100
    assert higher is not None and "  height: 1100  # заметка №3\n" in higher.files[ELECTRICAL_FILE]


def test_set_the_height() -> None:
    verdict = note_edit(note("на 1100 от пола"))
    assert verdict is not None
    assert verdict.changes == ["electrical.yaml: s1.height 300 → 1100"]
    line = "height: 1100, group: QF2 }  # PDF  # заметка №3\n"
    assert line in verdict.files[ELECTRICAL_FILE]
    # The rest of the file is byte for byte
    assert (
        verdict.files[ELECTRICAL_FILE]
        .replace("height: 1100", "height: 300")
        .replace("  # заметка №3", "")
        == FLOW
    )


def test_shift_on_an_elevation_is_seen_from_inside() -> None:
    """On an elevation the wall's start is its left corner: right is a bigger offset, up a bigger
    height. A pin on the point seen from the next room swaps left and right: the AI."""
    at = {"wall": "r.w3", "x": 500.0, "y": 300.0}
    assert points(note_edit(note("на 200 вправо", at)))["s1"]["offset"] == 700
    assert points(note_edit(note("на 200 влево", at)))["s1"]["offset"] == 300
    assert points(note_edit(note("сдвинуть на 100 вверх", at)))["s1"]["height"] == 400
    assert points(note_edit(note("на 100 вниз", at)))["s1"]["height"] == 200
    assert note_edit(note("на 200 вправо", {"wall": "q.w1", "x": 1.0, "y": 1.0})) is None
    assert note_edit(note("на 600 влево", at)) is None  # offset below zero


def test_shift_on_the_plan_follows_the_screen() -> None:
    """On a plan sheet right is +x: along a horizontal wall only; up and down there are the screen
    or the height — the AI; higher and lower are the height on any sheet."""
    s2 = note_edit(note("move 100 right", key="point:s2"))
    assert points(s2)["s2"]["offset"] == 1100  # w2 runs right
    s4 = note_edit(note("move 100 right", key="point:s4"))
    assert points(s4)["s4"]["offset"] == 900  # w4 runs left
    assert note_edit(note("на 200 вправо")) is None  # w3 is vertical
    assert note_edit(note("на 200 вверх", key="point:s2")) is None
    assert points(note_edit(note("на 100 выше")))["s1"]["height"] == 400
    broken = {ROOM_FILE: "rooms: [", ELECTRICAL_FILE: FLOW}
    assert note_edit(note("move 100 right", key="point:s2", files=broken)) is None


def test_what_the_code_does_not_do() -> None:
    assert note_edit(note("удалить", key="wall:r.w3")) is None  # a wall: the AI
    assert note_edit(note("удалить", key="")) is None  # a general thread
    assert note_edit(note("удалить", key="point:gone")) is None  # no such point
    assert note_edit(note("на 100 выше", key="point:l1")) is None  # a ceiling point
    assert note_edit(note("розетку повыше")) is None
    assert note_edit(note("удалить", requests=[{"summary": "x", "changes": []}])) is None
    assert note_edit(note("удалить", files={ROOM_FILE: ROOM})) is None  # no electrical.yaml
    assert note_edit(note("удалить", files={ELECTRICAL_FILE: "points: ["})) is None
