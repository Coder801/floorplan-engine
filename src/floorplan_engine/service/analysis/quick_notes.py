"""Simple notes without the AI (docs/automation-plan.md, step 6; docs/notes-mode.md, «Правка без
ИИ»). The studio accepted a message of a note pinned on a point; before the model is asked, the
code tries to read it as one of a few plain commands and makes the edit of electrical.yaml itself:

- delete — «удалить», «удали точку», «видалити», «delete»: the point goes, and its id leaves the
  `controls` of switches and the `to` of cables (analyzer_prompt.md, «Правка по заметке»);
- shift by N — «сдвинуть на 200 мм вправо», «на 150 ниже», «move 100 left»: `offset` along the
  wall or `height`. «выше»/«ниже», «поднять»/«опустить» — the height on any sheet. On an elevation
  (the pin has `anchor_at.wall`) the wall is seen from inside, its start on the left: «вправо» is
  a bigger offset, «вверх» a bigger height. On a plan sheet «вправо»/«влево» move along a
  horizontal wall by the screen (+x — right); along a vertical wall, and «вверх»/«вниз» there, are
  not read: the screen and the height disagree;
- set the height — «высота 1100», «на 1100 от пола», «height 1100 mm».

Anything else — another command, a second number, an unknown word (an id like «s1» too), a
question, a sign, a ceiling point, a general thread, change requests of the chat assistant, a
point used elsewhere (a cable from it) — None: the AI edits as before. The text is edited in place
(the YAML node marks of PyYAML), so the other lines and comments stay byte for byte; the edit is
kept only if the file read back is the old data with exactly this change. service/answer_check.py
checks it with the core as an AI edit and, if the core finds a new error, asks the AI.
"""

from __future__ import annotations

import copy
import re
from dataclasses import dataclass
from typing import Any, Literal

import yaml
from pydantic import ValidationError
from yaml.nodes import MappingNode, Node, ScalarNode, SequenceNode

from floorplan_engine.model.geometry import trace_contour
from floorplan_engine.model.schema import Plan
from floorplan_engine.service.analysis import check_answer as ca
from floorplan_engine.service.analysis.quick_answers import (
    SIGNED,
    as_float,
    is_number,
    length_mm,
    tokens,
)
from floorplan_engine.validation.issues import ELECTRICAL_FILE, ROOM_FILE

Action = Literal["delete", "shift", "height"]
Direction = Literal["left", "right", "up", "down", "higher", "lower"]

DELETE = frozenset(
    {
        "удалить",
        "удали",
        "удалите",
        "убрать",
        "убери",
        "уберите",
        "видалити",
        "видали",
        "видаліть",
        "прибрати",
        "прибери",
        "приберіть",
        "delete",
        "remove",
    }
)
MOVE = frozenset(
    {
        "сдвинуть",
        "сдвинь",
        "сдвиньте",
        "сместить",
        "сместите",
        "подвинуть",
        "подвинь",
        "подвиньте",
        "переместить",
        "перемести",
        "переместите",
        "перемістити",
        "перемісти",
        "перемістіть",
        "посунути",
        "посунь",
        "посуньте",
        "зсунути",
        "зсунь",
        "зсуньте",
        "move",
        "shift",
    }
)
SET = frozenset(
    {
        "поставить",
        "поставь",
        "поставьте",
        "поставити",
        "постав",
        "поставте",
        "сделать",
        "сделай",
        "сделайте",
        "зробити",
        "зроби",
        "зробіть",
        "set",
        "make",
        "put",
    }
)
DIRECTIONS: dict[str, Direction] = {
    **dict.fromkeys(
        ("влево", "налево", "левее", "ліворуч", "вліво", "наліво", "лівіше", "left"), "left"
    ),
    **dict.fromkeys(
        ("вправо", "направо", "правее", "праворуч", "направо", "правіше", "right"), "right"
    ),
    **dict.fromkeys(("вверх", "наверх", "вгору", "догори", "нагору", "up"), "up"),
    **dict.fromkeys(("вниз", "книзу", "донизу", "униз", "down"), "down"),
    **dict.fromkeys(
        (
            "выше",
            "вище",
            "higher",
            "поднять",
            "подними",
            "поднимите",
            "підняти",
            "підніми",
            "підніміть",
            "raise",
        ),
        "higher",
    ),
    **dict.fromkeys(
        (
            "ниже",
            "нижче",
            "lower",
            "опустить",
            "опусти",
            "опустите",
            "опустити",
            "опустіть",
        ),
        "lower",
    ),
}
HEIGHT = frozenset({"высота", "высоту", "высоте", "висота", "висоту", "висоті", "height", "h"})
FLOOR = frozenset({"пола", "підлоги", "floor"})
FROM = frozenset({"от", "від", "from", "above", "the"})
PREPOSITIONS = frozenset({"на", "в", "у", "by", "to", "at"})
# The point itself and politeness: «удали эту розетку, пожалуйста»
OBJECT = frozenset(
    {
        "точку",
        "точка",
        "розетку",
        "розетка",
        "выключатель",
        "вимикач",
        "светильник",
        "світильник",
        "вывод",
        "вивід",
        "эту",
        "это",
        "ее",
        "его",
        "цю",
        "це",
        "її",
        "його",
        "this",
        "it",
        "the",
        "point",
        "socket",
        "switch",
        "light",
        "outlet",
        "пожалуйста",
        "будь",
        "ласка",
        "please",
    }
)
MIN_COS = 0.99  # a wall this close to the x axis of the plan is horizontal


@dataclass(frozen=True)
class Command:
    """A plain note command: delete the point, shift it by mm, or set its height in mm."""

    action: Action
    amount: float = 0.0
    direction: Direction | None = None


def parse_command(text: str) -> Command | None:
    """The command of a note's message, or None — not a plain one (the AI reads it)."""
    if "?" in text or SIGNED.search(text):
        return None
    words = tokens(text)
    if not words:
        return None
    if any(is_number(w) for w in words):
        return _with_number(words)
    if any(w in DELETE for w in words) and all(w in DELETE | OBJECT for w in words):
        return Command("delete")
    return None


def _with_number(words: list[str]) -> Command | None:
    mm, rest = length_mm(words)
    if mm is None or mm <= 0:
        return None
    amount = as_float(mm)
    ways = [DIRECTIONS[w] for w in rest if w in DIRECTIONS]
    if any(w in HEIGHT or w in FLOOR for w in rest):
        # «поднять на 200 от пола», «вправо на высоту 1100»: a shift or a height? The AI reads it
        allowed = SET | MOVE | PREPOSITIONS | OBJECT | HEIGHT | FLOOR | FROM
        if ways or any(w not in allowed for w in rest):
            return None
        return Command("height", amount)
    if len(ways) != 1:
        return None
    if any(w not in MOVE | PREPOSITIONS | OBJECT for w in rest if w not in DIRECTIONS):
        return None
    return Command("shift", amount, ways[0])


# --- The YAML nodes -----------------------------------------------------------------------


def _get(node: Node | None, key: str) -> Node | None:
    if not isinstance(node, MappingNode):
        return None
    for k, v in node.value:
        if isinstance(k, ScalarNode) and k.value == key:
            found: Node = v
            return found
    return None


def _items(node: Node | None) -> list[Node]:
    return list(node.value) if isinstance(node, SequenceNode) else []


def _line_start(text: str, index: int) -> int:
    return text.rfind("\n", 0, index) + 1


def _line_end(text: str, index: int) -> int:
    end = text.find("\n", index)
    return len(text) if end < 0 else end


def _item_span(text: str, node: Node) -> tuple[int, int] | None:
    """The lines of a block sequence item («- { id: … }» or «- id: …» with its keys), with
    the line break; None — the item is not on lines of its own."""
    start, end = node.start_mark.index, node.end_mark.index
    first = _line_start(text, start)
    if not re.fullmatch(r"\s*-\s*", text[first:start]):
        return None
    last = _line_start(text, end)
    if last > first and not text[last:end].strip():
        return first, last  # a block mapping ends at the next item's indent
    tail = text[end : _line_end(text, end)]
    if tail.strip() and not tail.strip().startswith("#"):
        return None
    return first, min(_line_end(text, end) + 1, len(text))


def _list_removal(text: str, seq: SequenceNode, k: int) -> tuple[int, int, str] | None:
    """Remove item k of a sequence: from a flow list with its comma, a block item by its line."""
    items = seq.value
    item = items[k]
    if not seq.flow_style:
        span = _item_span(text, item)
        return (*span, "") if span is not None else None
    if len(items) == 1:
        return seq.start_mark.index + 1, seq.end_mark.index - 1, ""
    if k + 1 < len(items):
        return item.start_mark.index, items[k + 1].start_mark.index, ""
    return items[k - 1].end_mark.index, item.end_mark.index, ""


def _apply(text: str, edits: list[tuple[int, int, str]]) -> str:
    for start, end, new in sorted(edits, key=lambda e: e[0], reverse=True):
        text = text[:start] + new + text[end:]
    return text


def _mentions(data: Any, value: str) -> bool:
    if isinstance(data, dict):
        return any(_mentions(v, value) for v in data.values())
    if isinstance(data, list):
        return any(_mentions(v, value) for v in data)
    return bool(data == value)


def _mm(value: float) -> str:
    return str(int(value)) if float(value).is_integer() else f"{value:.1f}"


# --- The edits ----------------------------------------------------------------------------


@dataclass(frozen=True)
class _Point:
    node: MappingNode
    data: dict[str, Any]
    index: int


def _find(root: Node, data: Any, pid: str) -> _Point | None:
    nodes = _items(_get(root, "points"))
    rows = data.get("points") if isinstance(data, dict) else None
    if not isinstance(rows, list) or len(rows) != len(nodes):
        return None
    for k, (node, row) in enumerate(zip(nodes, rows, strict=True)):
        if isinstance(node, MappingNode) and isinstance(row, dict) and row.get("id") == pid:
            return _Point(node, row, k)
    return None


def _delete(text: str, root: Node, data: Any, point: _Point) -> tuple[str, Any, list[str]] | None:
    pid = str(point.data["id"])
    span = _item_span(text, point.node)
    if span is None:
        return None
    edits: list[tuple[int, int, str]] = [(*span, "")]
    expected = copy.deepcopy(data)
    del expected["points"][point.index]
    changes = [f"{ELECTRICAL_FILE}: точка {pid} удалена"]
    holders = [("points", "controls"), ("cables", "to")]
    for section, key in holders:
        rows = expected.get(section) or []
        for node, row in zip(_items(_get(root, section)), data.get(section) or [], strict=False):
            seq = _get(node, key)
            values = row.get(key) if isinstance(row, dict) else None
            if not isinstance(seq, SequenceNode) or not isinstance(values, list):
                continue
            if pid not in values or row.get("id") == pid:
                continue
            if key == "to" and values == [pid]:
                return None  # the cable would feed nothing: the AI decides
            k = values.index(pid)
            removal = _list_removal(text, seq, k)
            if removal is None or values.count(pid) > 1:
                return None
            edits.append(removal)
            kept = next(r for r in rows if isinstance(r, dict) and r.get("id") == row.get("id"))
            kept[key] = [v for v in values if v != pid]
            changes.append(f"{ELECTRICAL_FILE}: {row.get('id')}.{key} без {pid}")
    if _mentions(expected, pid):
        return None  # still named somewhere (a cable from it, a heating sensor…): the AI
    return _apply(text, edits), expected, changes


def _set(
    text: str, data: Any, point: _Point, key: str, value: float, number: int
) -> tuple[str, Any, list[str]] | None:
    node = _get(point.node, key)
    old = point.data.get(key)
    if not isinstance(node, ScalarNode) or not isinstance(old, int | float) or value < 0:
        return None
    start, end = node.start_mark.index, node.end_mark.index
    line_end = _line_end(text, end)
    edits = [(start, end, _mm(value)), (line_end, line_end, f"  # заметка №{number}")]
    expected = copy.deepcopy(data)
    expected["points"][point.index][key] = value
    change = f"{ELECTRICAL_FILE}: {point.data['id']}.{key} {_mm(old)} → {_mm(value)}"
    return _apply(text, edits), expected, [change]


def _wall_x(room_text: str, room_id: str, wall_id: str) -> float | None:
    """The x of the wall's direction on the plan (unit vector), None — the plan does not parse."""
    try:
        plan = Plan.model_validate(yaml.safe_load(room_text))
    except (yaml.YAMLError, ValidationError):
        return None
    room = next((r for r in plan.rooms if r.id == room_id), None)
    if room is None:
        return None
    segment = next((s for s in trace_contour(room, 0.0).segments if s.id == wall_id), None)
    return segment.direction.x if segment is not None else None


def _shift(inp: ca.NoteInput, point: _Point, cmd: Command) -> tuple[str, float] | None:
    """The field a shift changes and by how much (signed mm); None — not plain enough."""
    row, way = point.data, cmd.direction
    if row.get("wall") is None:
        return None  # a ceiling point: x and y of the room, not a wall
    if way in ("higher", "lower"):
        return "height", cmd.amount if way == "higher" else -cmd.amount
    on_wall = inp.anchor_at.get("wall")
    if on_wall is not None:
        if on_wall != f"{row.get('room')}.{row.get('wall')}":
            return None  # seen through the wall from the next room: left and right swap
        if way in ("up", "down"):
            return "height", cmd.amount if way == "up" else -cmd.amount
        return "offset", cmd.amount if way == "right" else -cmd.amount
    if way in ("up", "down"):
        return None  # on the plan «вверх» is the screen or the height: the AI asks
    dx = _wall_x(inp.files.get(ROOM_FILE, ""), str(row.get("room")), str(row.get("wall")))
    if dx is None or abs(dx) < MIN_COS:
        return None  # a vertical wall: right on the screen is across it
    sign = 1.0 if dx > 0 else -1.0
    return "offset", sign * (cmd.amount if way == "right" else -cmd.amount)


WAYS = {
    "left": "влево",
    "right": "вправо",
    "up": "вверх",
    "down": "вниз",
    "higher": "выше",
    "lower": "ниже",
}


def note_edit(inp: ca.NoteInput) -> ca.Verdict | None:
    """The edit of a plain note command as a satisfied verdict (electrical.yaml whole, as the AI
    returns it), or None — the AI edits."""
    kind, _, pid = inp.anchor_key.partition(":")
    if kind != "point" or inp.requests:
        return None
    cmd = parse_command(inp.accepted)
    text = inp.files.get(ELECTRICAL_FILE)
    if cmd is None or text is None:
        return None
    try:
        root = yaml.compose(text, Loader=yaml.SafeLoader)
        data = yaml.safe_load(text)
    except yaml.YAMLError:
        return None
    if root is None:
        return None
    point = _find(root, data, pid)
    if point is None:
        return None  # no such point any more: the AI says so
    if cmd.action == "delete":
        done = _delete(text, root, data, point)
        reason = f"Точка {pid} удалена по заметке — без ИИ."
    elif cmd.action == "height":
        done = _set(text, data, point, "height", cmd.amount, inp.number)
        reason = f"Высота точки {pid} — {_mm(cmd.amount)} мм по заметке, без ИИ."
    else:
        shift = _shift(inp, point, cmd)
        old = point.data.get(shift[0]) if shift is not None else None
        if shift is None or not isinstance(old, int | float):
            return None
        key, by = shift
        done = _set(text, data, point, key, float(old) + by, inp.number)
        way = WAYS[cmd.direction or "right"]
        reason = f"Точка {pid} сдвинута на {_mm(cmd.amount)} мм {way} по заметке — без ИИ."
    if done is None:
        return None
    new_text, expected, changes = done
    try:
        if yaml.safe_load(new_text) != expected:
            return None  # the text edit did not give exactly this change
    except yaml.YAMLError:
        return None
    return ca.Verdict(True, reason, changes, {ELECTRICAL_FILE: new_text})
