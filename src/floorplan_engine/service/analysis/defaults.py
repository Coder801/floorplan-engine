"""Assumptions by code after the analyzer (docs/automation-plan.md, step 9): the model writes
only what the source says, the code adds the values and questions set by a fixed rule
(analyzer_prompt.md says which fields to leave out).

- the height of a wall point without `height`: a point of a frame (the same room, wall and
  offset) takes the height of a frame-mate that has one (`# рамка: высота как у <id>`);
  otherwise a socket gets 300, a switch (`switch`, `pass_switch`, `cross_switch`) 900 — the
  whole frame, by its first such point — with `# допущение: типовая высота`; other kinds stay
  without a height (the core error goes back to the model);
- the board without `height`: 1700, the same comment;
- the questions of intake.yaml, ids `typical_…` (the model numbers its own `q1, q2…`):
  one per kind for the typical heights (`target` — the first point, `also` — the rest, the
  points are those whose line carries the comment), the wall material when room.yaml names
  none, the low-voltage cabinet when there are internet or TV points and no `media`, the sewer
  inlet of the risers without `sewer_inlet` (the core takes 100). A height or an inlet already
  asked by another question is not asked again.

Text in place, as quick_notes: the lines, the order and the comments of the model's YAML stay;
an edit is kept only if the file read back is the old data with exactly these changes. A value
the source gave is never overwritten. Running twice changes nothing: an own question is
rewritten only when its list of fields changed (new points without a height), and is never
removed (answers.yaml refers to it).
"""

from __future__ import annotations

import copy
import json
import re
from collections.abc import Iterable, Mapping
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

import yaml
from yaml.nodes import MappingNode, Node, ScalarNode, SequenceNode

from floorplan_engine.model.intake import INTAKE_FILE
from floorplan_engine.model.plumbing import PLUMBING_FILE, SEWER_INLET_MM, plumbing_enabled
from floorplan_engine.validation.issues import ELECTRICAL_FILE, ROOM_FILE

SOCKET_HEIGHT = 300.0
SWITCH_HEIGHT = 900.0
BOARD_HEIGHT = 1700.0
# Typical height by point type (analyzer_prompt.md, electrical.yaml); the rest — from the source
TYPICAL_HEIGHTS: dict[str, float] = {
    "socket": SOCKET_HEIGHT,
    "switch": SWITCH_HEIGHT,
    "pass_switch": SWITCH_HEIGHT,
    "cross_switch": SWITCH_HEIGHT,
}
# The question kind of a point type: all switches share one question
KIND = {"socket": "socket", "switch": "switch", "pass_switch": "switch", "cross_switch": "switch"}
MARK = "допущение: типовая высота"
FRAME_MARK = "рамка: высота как у"
LOW_TYPES = frozenset({"data", "tv"})
MATERIALS = ("concrete", "claydite", "brick", "aerated")
PREFIX = "typical_"
Q_SOCKET = "typical_socket_height"
Q_SWITCH = "typical_switch_height"
Q_BOARD = "typical_board_height"
Q_MATERIAL = "typical_wall_material"
Q_MEDIA = "typical_media"
Q_SEWER = "typical_sewer_inlet"
HEIGHT_QUESTIONS = {"socket": Q_SOCKET, "switch": Q_SWITCH, "board": Q_BOARD}
KIND_HEIGHT = {"socket": SOCKET_HEIGHT, "switch": SWITCH_HEIGHT, "board": BOARD_HEIGHT}

TEXTS: dict[str, dict[str, str]] = {
    "socket": {
        "ru": "Розетки без высоты в источнике ({n} шт.): стоит типовая 300 мм от чистого пола. "
        "Подтвердите или укажите высоту.",
        "uk": "Розетки без висоти в джерелі ({n} шт.): стоїть типова 300 мм від чистої підлоги. "
        "Підтвердьте або вкажіть висоту.",
    },
    "switch": {
        "ru": "Выключатели без высоты в источнике ({n} шт.): стоит типовая 900 мм от чистого "
        "пола. Подтвердите или укажите высоту.",
        "uk": "Вимикачі без висоти в джерелі ({n} шт.): стоїть типова 900 мм від чистої підлоги. "
        "Підтвердьте або вкажіть висоту.",
    },
    "board": {
        "ru": "Высота щита не указана в источнике: стоит типовая 1700 мм от чистого пола. "
        "Подтвердите или укажите высоту.",
        "uk": "Висота щита не вказана в джерелі: стоїть типова 1700 мм від чистої підлоги. "
        "Підтвердьте або вкажіть висоту.",
    },
    "material": {
        "ru": "Из чего стены: бетон, керамзитобетон, кирпич, газоблок? От материала зависит "
        "цена штробы в смете.",
        "uk": "З чого стіни: бетон, керамзитобетон, цегла, газоблок? Від матеріалу залежить "
        "ціна штроби в кошторисі.",
    },
    "media": {
        "ru": "Где слаботочный щит (интернет и ТВ)? Сейчас линии интернета и ТВ идут от "
        "электрощита (допущение).",
        "uk": "Де слабкострумовий щит (інтернет і ТБ)? Зараз лінії інтернету і ТБ йдуть від "
        "електрощита (допущення).",
    },
    "sewer": {
        "ru": "На какой высоте от чистого пола ось врезки в стояк канализации? Сейчас — 100 мм "
        "(допущение).",
        "uk": "На якій висоті від чистої підлоги вісь врізки в стояк каналізації? Зараз — 100 мм "
        "(допущення).",
    },
}
MATERIAL_LABELS: dict[str, dict[str, str]] = {
    "ru": {
        "concrete": "Бетон",
        "claydite": "Керамзитобетон",
        "brick": "Кирпич",
        "aerated": "Газоблок",
    },
    "uk": {
        "concrete": "Бетон",
        "claydite": "Керамзитобетон",
        "brick": "Цегла",
        "aerated": "Газоблок",
    },
}


@dataclass(frozen=True)
class Filled:
    """The files the code changed (full texts) and what it did, a line per change."""

    files: dict[str, str] = field(default_factory=dict)
    changes: list[str] = field(default_factory=list)


# --- Text helpers -------------------------------------------------------------------------


def _load(text: str | None) -> Any:
    if not text:
        return None
    try:
        return yaml.safe_load(text)
    except yaml.YAMLError:
        return None


def _compose(text: str) -> Node | None:
    try:
        node: Node | None = yaml.compose(text, Loader=yaml.SafeLoader)
    except yaml.YAMLError:
        return None
    return node


def _get(node: Node | None, key: str) -> Node | None:
    if not isinstance(node, MappingNode):
        return None
    for k, v in node.value:
        if isinstance(k, ScalarNode) and k.value == key:
            found: Node = v
            return found
    return None


def _key(node: Node | None, key: str) -> Node | None:
    """The key node of a mapping entry."""
    if not isinstance(node, MappingNode):
        return None
    for k, _ in node.value:
        if isinstance(k, ScalarNode) and k.value == key:
            found: Node = k
            return found
    return None


def _list(value: Any) -> list[Any]:
    return value if isinstance(value, list) else []


def _items(node: Node | None) -> list[Node]:
    return list(node.value) if isinstance(node, SequenceNode) else []


def _line_start(text: str, index: int) -> int:
    return text.rfind("\n", 0, index) + 1


def _line_end(text: str, index: int) -> int:
    end = text.find("\n", index)
    return len(text) if end < 0 else end


def _apply(text: str, edits: list[tuple[int, int, str]]) -> str:
    for start, end, new in sorted(edits, key=lambda e: (e[0], e[1]), reverse=True):
        text = text[:start] + new + text[end:]
    return text


def _mm(value: float) -> str:
    return str(int(value)) if float(value).is_integer() else f"{value:g}"


def _span_end(text: str, node: MappingNode) -> int:
    """The end of the last line of a mapping (its comment included)."""
    if node.flow_style or not node.value:
        return _line_end(text, node.end_mark.index)
    return _line_end(text, node.value[-1][1].end_mark.index)


def _span_text(text: str, node: MappingNode) -> str:
    return text[_line_start(text, node.start_mark.index) : _span_end(text, node)]


def _height_edits(
    text: str, node: MappingNode, value: float, comment: str
) -> list[tuple[int, int, str]] | None:
    """Edits that give a mapping `height: value` with the comment; None — not in place."""
    present = _get(node, "height")
    offset = _get(node, "offset")
    if node.flow_style:
        end = node.end_mark.index
        tail = text[end : _line_end(text, end)].strip()
        if tail and not tail.startswith("#"):
            return None  # an item of a flow list: no room for a comment
        line_end = _line_end(text, end)
        note = f"; {comment}" if tail.startswith("#") else f"  # {comment}"
        if isinstance(present, ScalarNode):
            put = (present.start_mark.index, present.end_mark.index, _mm(value))
        elif isinstance(offset, ScalarNode):
            put = (offset.end_mark.index, offset.end_mark.index, f", height: {_mm(value)}")
        else:
            return None
        return [put, (line_end, line_end, note)]
    if isinstance(present, ScalarNode):
        start, end = present.start_mark.index, present.end_mark.index
        tail = text[end : _line_end(text, end)].strip()
        note = f"; {comment}" if tail.startswith("#") else f"  # {comment}"
        return [(start, end, _mm(value)), (_line_end(text, end), _line_end(text, end), note)]
    key = next((k for k, v in node.value if v is offset), None)
    if not isinstance(offset, ScalarNode) or key is None:
        return None
    at = _line_end(text, offset.end_mark.index)
    pad = " " * key.start_mark.column
    return [(at, at, f"\n{pad}height: {_mm(value)}  # {comment}")]


def _missing(row: Any) -> bool:
    return isinstance(row, dict) and row.get("height") is None


# --- electrical.yaml ----------------------------------------------------------------------


def _frame(row: dict[str, Any]) -> tuple[Any, Any, Any] | None:
    if row.get("ceiling") is not None or row.get("wall") is None or row.get("offset") is None:
        return None
    return row.get("room"), row.get("wall"), row.get("offset")


def _frame_kind(rows: list[Any]) -> dict[tuple[Any, Any, Any], str]:
    """The typical kind of each frame: by its first socket or switch in the file."""
    kinds: dict[tuple[Any, Any, Any], str] = {}
    for row in rows:
        frame = _frame(row) if isinstance(row, dict) else None
        if frame is not None and frame not in kinds and str(row.get("type")) in KIND:
            kinds[frame] = KIND[str(row.get("type"))]
    return kinds


def fill_electrical(text: str) -> tuple[str, list[str]]:
    """electrical.yaml with the missing heights of wall points and of the board; unchanged when
    there is nothing to fill or the edit cannot be made in place."""
    data, root = _load(text), _compose(text)
    if not isinstance(data, dict) or root is None:
        return text, []
    nodes = _items(_get(root, "points"))
    rows = _list(data.get("points"))
    if len(nodes) != len(rows):
        return text, []
    expected = copy.deepcopy(data)
    edits: list[tuple[int, int, str]] = []
    changes: list[str] = []
    given: dict[tuple[Any, Any, Any], dict[str, Any]] = {}
    for row in rows:
        frame = _frame(row) if isinstance(row, dict) else None
        if frame is not None and not _missing(row):
            given.setdefault(frame, row)
    kinds = _frame_kind(rows)
    for k, (node, row) in enumerate(zip(nodes, rows, strict=True)):
        frame = _frame(row) if isinstance(row, dict) else None
        if frame is None or not _missing(row) or not isinstance(node, MappingNode):
            continue
        mate = given.get(frame)
        if mate is not None and isinstance(mate.get("height"), int | float):
            value, comment = float(mate["height"]), f"{FRAME_MARK} {mate.get('id')}"
        elif frame in kinds:
            value, comment = KIND_HEIGHT[kinds[frame]], MARK
        else:
            continue
        found = _height_edits(text, node, value, comment)
        if found is None:
            continue
        edits += found
        expected["points"][k]["height"] = value
        changes.append(f"{ELECTRICAL_FILE}: {row.get('id')}.height = {_mm(value)} ({comment})")
    board = _get(root, "board")
    if isinstance(board, MappingNode) and _missing(data.get("board")):
        found = _height_edits(text, board, BOARD_HEIGHT, MARK)
        if found is not None:
            edits += found
            expected["board"]["height"] = BOARD_HEIGHT
            changes.append(f"{ELECTRICAL_FILE}: board.height = {_mm(BOARD_HEIGHT)} ({MARK})")
    if not edits:
        return text, []
    new = _apply(text, edits)
    if _load(new) != expected:
        return text, []
    return new, changes


def assumed_heights(text: str | None) -> dict[str, list[str]]:
    """Height fields with the code's typical height, by question kind: the points and the board
    whose line carries MARK, in file order."""
    found: dict[str, list[str]] = {"socket": [], "switch": [], "board": []}
    data = _load(text)
    root = _compose(text) if text else None
    if not isinstance(data, dict) or root is None or text is None:
        return found
    rows = _list(data.get("points"))
    nodes = _items(_get(root, "points"))
    kinds = _frame_kind(rows)
    if len(nodes) == len(rows):
        for node, row in zip(nodes, rows, strict=True):
            frame = _frame(row) if isinstance(row, dict) else None
            if frame in kinds and isinstance(node, MappingNode) and MARK in _span_text(text, node):
                found[kinds[frame]].append(f"points.{row.get('id')}.height")
    board = _get(root, "board")
    if isinstance(board, MappingNode) and MARK in _span_text(text, board):
        found["board"].append("board.height")
    return found


# --- intake.yaml --------------------------------------------------------------------------


def _language(room: Any) -> str:
    lang = room.get("language") if isinstance(room, dict) else None
    return lang if lang in ("ru", "uk") else "ru"


def _paths_question(
    qid: str, stage: str, paths: list[str], text: str, value: float
) -> dict[str, Any]:
    q: dict[str, Any] = {"id": qid, "stage": stage, "target": paths[0]}
    if paths[1:]:
        q["also"] = paths[1:]
    q.update({"text": text, "answer": "value", "unit": "mm", "assumption": value})
    return q


def wanted_questions(files: Mapping[str, str]) -> list[dict[str, Any]]:
    """The code's questions the model files call for (without the asked elsewhere)."""
    intake = _load(files.get(INTAKE_FILE))
    rows = intake.get("questions") if isinstance(intake, dict) else None
    questions = [q for q in rows if isinstance(q, dict)] if isinstance(rows, list) else []
    asked: set[str] = set()
    for q in questions:
        if str(q.get("id", "")).startswith(PREFIX):
            continue
        asked |= {str(p) for p in [q.get("target"), *(q.get("also") or [])] if p}
    room, elec = _load(files.get(ROOM_FILE)), _load(files.get(ELECTRICAL_FILE))
    # Plumbing switched off (model/plumbing.py): no sewer question
    plumbing = _load(files.get(PLUMBING_FILE)) if plumbing_enabled() else None
    lang = _language(room)
    out: list[dict[str, Any]] = []
    if isinstance(room, dict) and room.get("default_wall_material") is None:
        walls = [
            w for r in room.get("rooms") or [] if isinstance(r, dict) for w in r.get("walls") or []
        ]
        bare = any(isinstance(w, dict) and w.get("material") is None for w in walls)
        if bare and "default_wall_material" not in asked:
            out.append(
                {
                    "id": Q_MATERIAL,
                    "stage": "plan",
                    "target": "default_wall_material",
                    "text": TEXTS["material"][lang],
                    "answer": "choice",
                    "options": list(MATERIALS),
                    "option_labels": MATERIAL_LABELS[lang],
                }
            )
    stage_of = {"socket": "electrical", "switch": "electrical", "board": "electrical"}
    for kind, paths in assumed_heights(files.get(ELECTRICAL_FILE)).items():
        left = [p for p in paths if p not in asked]
        if left:
            text = TEXTS[kind][lang].format(n=len(left))
            out.append(
                _paths_question(
                    HEIGHT_QUESTIONS[kind], stage_of[kind], left, text, KIND_HEIGHT[kind]
                )
            )
    if isinstance(elec, dict) and elec.get("media") is None:
        points = _list(elec.get("points"))
        if any(isinstance(p, dict) and p.get("type") in LOW_TYPES for p in points):
            out.append(
                {
                    "id": Q_MEDIA,
                    "stage": "electrical",
                    "text": TEXTS["media"][lang],
                    "answer": "text",
                    "severity": "minor",
                }
            )
    if isinstance(plumbing, dict):
        risers = _list(plumbing.get("risers"))
        paths = [
            f"risers.{r.get('id')}.sewer_inlet"
            for r in risers
            if isinstance(r, dict) and r.get("sewer", True) and r.get("sewer_inlet") is None
        ]
        left = [p for p in paths if p not in asked]
        if left:
            out.append(
                _paths_question(Q_SEWER, "plumbing", left, TEXTS["sewer"][lang], SEWER_INLET_MM)
            )
    return out


PLAIN = re.compile(r"[A-Za-z_][\w.\-]*")
RESERVED = frozenset({"yes", "no", "true", "false", "on", "off", "null", "y", "n", "~"})


def _scalar(value: Any) -> str:
    if isinstance(value, bool):
        return "true" if value else "false"
    if isinstance(value, int | float):
        return _mm(float(value))
    if value is None:
        return "null"
    if isinstance(value, list):
        return "[" + ", ".join(_scalar(v) for v in value) + "]"
    if isinstance(value, dict):
        return "{ " + ", ".join(f"{_scalar(k)}: {_scalar(v)}" for k, v in value.items()) + " }"
    s = str(value)
    if PLAIN.fullmatch(s) and s.lower() not in RESERVED:
        return s
    return json.dumps(s, ensure_ascii=False)


def question_yaml(q: Mapping[str, Any], indent: int) -> str:
    """A question as a block item at this indent of its `-`, with the line break."""
    pad = " " * indent
    lines = []
    for k, (key, value) in enumerate(q.items()):
        head = f"{pad}- " if k == 0 else f"{pad}  "
        note = "  # вопрос кода (допущение)" if k == 0 else ""
        lines.append(f"{head}{key}: {_scalar(value)}{note}")
    return "\n".join(lines) + "\n"


def _paths(q: Mapping[str, Any]) -> list[str]:
    return [str(p) for p in [q.get("target"), *(q.get("also") or [])] if p]


def fill_intake(text: str, wanted: list[dict[str, Any]]) -> tuple[str, list[str]]:
    """intake.yaml with the code's questions: new ones appended, an own one with other fields
    rewritten; unchanged when nothing to do or the edit cannot be made in place."""
    data = _load(text) if text.strip() else {}
    if data is None:
        data = {}
    root = _compose(text) if text.strip() else None
    if not isinstance(data, dict):
        return text, []
    rows = data.get("questions")
    rows = rows if isinstance(rows, list) else []
    seq = _get(root, "questions") if root is not None else None
    nodes = _items(seq)
    by_id = {str(r.get("id")): k for k, r in enumerate(rows) if isinstance(r, dict)}
    expected = copy.deepcopy(data)
    expected_rows: list[Any] = list(copy.deepcopy(rows))
    edits: list[tuple[int, int, str]] = []
    changes: list[str] = []
    new: list[dict[str, Any]] = []
    indent = (
        nodes[0].start_mark.column - 2 if nodes and not getattr(seq, "flow_style", False) else 2
    )
    indent = max(indent, 0)
    for q in wanted:
        k = by_id.get(q["id"])
        if k is None:
            new.append(q)
            continue
        old = rows[k]
        if "target" not in q or _paths(old) == _paths(q):
            continue  # asked already; the fields are the same
        if len(nodes) != len(rows) or getattr(seq, "flow_style", False):
            continue
        node = nodes[k]
        start = _line_start(text, node.start_mark.index)
        if not re.fullmatch(r"\s*-\s*", text[start : node.start_mark.index]) or not isinstance(
            node, MappingNode
        ):
            continue
        end = min(_span_end(text, node) + 1, len(text))
        edits.append((start, end, question_yaml(q, indent)))
        expected_rows[k] = q
        changes.append(f"{INTAKE_FILE}: вопрос {q['id']} — поля {', '.join(_paths(q))}")
    if new:
        block = "".join(question_yaml(q, indent) for q in new)
        if seq is None or (isinstance(seq, ScalarNode) and seq.value in ("", "~", "null")):
            if seq is None:
                body = text.rstrip("\n")
                edits.append((0, len(text), (f"{body}\n" if body else "") + "questions:\n" + block))
            else:
                key = _key(root, "questions")
                if key is None:
                    return text, []
                key_end = _line_end(text, key.end_mark.index)
                edits.append((key_end, key_end, "\n" + block.rstrip("\n")))
        elif isinstance(seq, SequenceNode) and seq.flow_style and not nodes:
            edits.append((seq.start_mark.index, seq.end_mark.index, "\n" + block.rstrip("\n")))
        elif isinstance(seq, SequenceNode) and not seq.flow_style and nodes:
            last = nodes[-1]
            if not isinstance(last, MappingNode):
                return text, []
            at = min(_span_end(text, last) + 1, len(text))
            prefix = "" if text[:at].endswith("\n") else "\n"
            edits.append((at, at, prefix + block))
        else:
            return text, []
        expected_rows += new
        changes += [f"{INTAKE_FILE}: вопрос {q['id']}" for q in new]
    if not edits:
        return text, []
    expected["questions"] = expected_rows
    result = _apply(text, edits)
    if _load(result) != expected:
        return text, []
    return result, changes


# --- The whole model ----------------------------------------------------------------------


def fill_defaults(files: Mapping[str, str], writable: Iterable[str] | None = None) -> Filled:
    """The code's assumptions over the model texts (name → text). Only the files in writable
    (all by default) are changed; the questions are counted over all of them."""
    can = set(files) if writable is None else set(writable)
    texts = dict(files)
    out: dict[str, str] = {}
    changes: list[str] = []
    if ELECTRICAL_FILE in can and texts.get(ELECTRICAL_FILE):
        new, done = fill_electrical(texts[ELECTRICAL_FILE])
        if done:
            texts[ELECTRICAL_FILE] = out[ELECTRICAL_FILE] = new
            changes += done
    if INTAKE_FILE in can and INTAKE_FILE in texts:
        new, done = fill_intake(texts[INTAKE_FILE], wanted_questions(texts))
        if done:
            out[INTAKE_FILE] = new
            changes += done
    return Filled(out, changes)


MODEL_TEXTS = (INTAKE_FILE, ROOM_FILE, ELECTRICAL_FILE, PLUMBING_FILE)


def fill_project(
    project: Path, writable: Iterable[str] | None = None, write: bool = True
) -> Filled:
    """fill_defaults over the project folder; write=False — only say what would change."""
    files = {
        name: (project / name).read_text("utf-8")
        for name in MODEL_TEXTS
        if (project / name).is_file()
    }
    filled = fill_defaults(files, writable)
    if write:
        for name, text in filled.files.items():
            (project / name).write_text(text, encoding="utf-8")
    return filled
