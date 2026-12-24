"""Labels that clash on the ceiling and floor views of the elevations (drawing/ceilings.py),
counted from the drawn primitives, without images: a text over another text, over a box square
(its own label inside excepted), over a line end marker or over a fixing mark (a mark wholly under
a box square is hidden by it and does not count).

Used by the tests (tests/drawing/test_ceilings.py) and by scripts/check_layout.py on the built
out/project.dxf of every project: the views place their labels only where this finds nothing, so
the count is zero by construction and stays so.

The wall elevations (drawing/elevations.py) are counted by wall_clashes: a
text of a wall over another of its texts (a value, a number, a mark, a step), over a ring (a
flush box, an output) or over a small closed outline (a frame, a face, a box square) — its own
label wholly inside an outline (a box "JB3", the panel name) excepted.
"""

from __future__ import annotations

import math
from collections.abc import Iterable, Sequence
from dataclasses import dataclass

from ezdxf.entities.arc import Arc
from ezdxf.entities.circle import Circle
from ezdxf.entities.dxfgfx import DXFGraphic
from ezdxf.entities.hatch import Hatch
from ezdxf.entities.lwpolyline import LWPolyline
from ezdxf.entities.text import Text

from floorplan_engine.drawing.ids import object_id
from floorplan_engine.drawing.layers import text_width

Box = tuple[float, float, float, float]  # x0, y0, x1, y1 in sheet mm
PLANES = ("ceiling", "floor")
EPS = 0.05  # touching is not a clash, sheet mm
END_MAX = 3.0  # a line end marker (ring, panel square) is smaller than this, sheet mm
FRAME_MAX = 15.0  # a frame or a box on a wall is lower than this; an opening is higher, sheet mm


@dataclass(frozen=True)
class Clash:
    """A text and what it lies on: another text or a mark ("JB3", "fix:r.ceiling.Р1.2")."""

    text: str
    other: str
    at: tuple[float, float]  # the text's centre on the sheet, mm

    def __str__(self) -> str:
        return f"«{self.text}» на «{self.other}» ({self.at[0]:.0f}, {self.at[1]:.0f} мм)"


def view_clashes(entities: Iterable[DXFGraphic]) -> list[Clash]:
    """The clashes on the ceiling and floor views among these primitives (a sheet or a layout)."""
    texts: list[tuple[str, str, Box]] = []  # text, object, box
    marks: list[tuple[str, str, Box]] = []  # what, object, box
    for e in entities:
        oid = object_id(e)
        if oid is None or not _on_view(*oid):
            continue
        key = f"{oid[0]}:{oid[1]}"
        if isinstance(e, Text):
            texts.append((e.dxf.text, key, text_box(e)))
            continue
        mark = _mark(e, oid[0])
        if mark is not None:
            marks.append((key, key, mark))
    # A mark wholly under a box square is hidden by its white (drawn before the boxes)
    squares = [b for what, _, b in marks if what.startswith("vbox:")]
    marks = [
        m for m in marks if m[0].startswith("vbox:") or not any(_inside(m[2], q) for q in squares)
    ]
    out: list[Clash] = []
    for k, (s, key, box) in enumerate(texts):
        centre = ((box[0] + box[2]) / 2, (box[1] + box[3]) / 2)
        for other, _, b in texts[k + 1 :]:
            if hit(box, b):
                out.append(Clash(s, other, centre))
        for what, owner, b in marks:
            if (owner != key or not key.startswith("vbox:")) and hit(box, b):
                out.append(Clash(s, what, centre))
    return out


def wall_clashes(entities: Iterable[DXFGraphic]) -> list[Clash]:
    """The clashes on the wall elevations among these primitives (a sheet or a layout)."""
    texts: dict[str, list[tuple[str, Box]]] = {}
    marks: dict[str, list[Box]] = {}
    for e in entities:
        oid = object_id(e)
        if oid is None or oid[0] != "elevation" or _on_view(*oid):
            continue
        if isinstance(e, Text):
            texts.setdefault(oid[1], []).append((e.dxf.text, text_box(e)))
        elif isinstance(e, Circle) and not isinstance(e, Arc):  # a turn is an arc, not a ring
            marks.setdefault(oid[1], []).append(_ring(e))
        elif isinstance(e, LWPolyline) and e.closed:
            box = _bounds(e.get_points("xy"))
            if box is not None and box[3] - box[1] < FRAME_MAX:
                marks.setdefault(oid[1], []).append(box)
    out: list[Clash] = []
    for wall, items in texts.items():
        for k, (s, box) in enumerate(items):
            centre = ((box[0] + box[2]) / 2, (box[1] + box[3]) / 2)
            out += [Clash(s, other, centre) for other, b in items[k + 1 :] if hit(box, b)]
            for b in marks.get(wall, ()):
                if hit(box, b) and not _inside(box, b):
                    out.append(Clash(s, f"elevation:{wall}", centre))
    return out


def _on_view(kind: str, oid: str) -> bool:
    """A primitive of a ceiling or floor view: the view itself, its lanes, boxes, rows, spots and
    scales ("<room>.ceiling…"); a wall drop mark, whose id names the wall, on any sheet (a wall
    elevation has no labels counted here, so it cannot clash with them)."""
    if kind == "clamp":
        return True
    parts = oid.split(".")
    return len(parts) >= 2 and parts[1] in PLANES


def _mark(e: DXFGraphic, kind: str) -> Box | None:
    if kind == "vbox" and isinstance(e, LWPolyline):
        return _bounds(e.get_points("xy"))
    if kind in ("fix", "clamp") and isinstance(e, Hatch):
        return _bounds([(v[0], v[1]) for p in e.paths for v in getattr(p, "vertices", ())])
    if kind == "fix" and isinstance(e, Circle):
        return _ring(e)
    if kind == "elevation" and isinstance(e, Circle):
        return _ring(e)  # a line end
    if kind == "elevation" and isinstance(e, LWPolyline) and e.closed:
        box = _bounds(e.get_points("xy"))  # the panel end; the room outlines are larger
        if box is not None and box[2] - box[0] < END_MAX and box[3] - box[1] < END_MAX:
            return box
    return None


def _ring(e: Circle) -> Box:
    c, r = e.dxf.center, e.dxf.radius
    return (c.x - r, c.y - r, c.x + r, c.y + r)


def _bounds(pts: Iterable[Sequence[float]]) -> Box | None:
    xs, ys = [], []
    for p in pts:
        xs.append(float(p[0]))
        ys.append(float(p[1]))
    return (min(xs), min(ys), max(xs), max(ys)) if xs else None


def text_box(e: Text) -> Box:
    """Where a one-line text lies on the sheet: its width by the font, its height the cap height
    round the alignment point (as the views place their labels)."""
    h = float(e.dxf.height)
    w = text_width(e.dxf.text, h)
    halign, valign = int(e.dxf.get("halign", 0)), int(e.dxf.get("valign", 0))
    p = e.dxf.insert if halign == 0 and valign == 0 else e.dxf.get("align_point", e.dxf.insert)
    left = {0: 0.0, 1: -w / 2, 2: -w, 4: -w / 2}.get(halign, 0.0)
    bottom = {0: 0.0, 1: 0.0, 2: -h / 2, 3: -h}.get(valign, 0.0)
    if halign == 4:
        bottom = -h / 2
    corners = [(left, bottom), (left + w, bottom), (left + w, bottom + h), (left, bottom + h)]
    a = math.radians(float(e.dxf.get("rotation", 0.0)))
    ca, sa = math.cos(a), math.sin(a)
    xs = [p.x + u * ca - v * sa for u, v in corners]
    ys = [p.y + u * sa + v * ca for u, v in corners]
    return (min(xs), min(ys), max(xs), max(ys))


def _inside(a: Box, b: Box) -> bool:
    return b[0] <= a[0] and b[1] <= a[1] and a[2] <= b[2] and a[3] <= b[3]


def hit(a: Box, b: Box) -> bool:
    """Two boxes overlap by more than a touch."""
    return a[0] < b[2] - EPS and b[0] < a[2] - EPS and a[1] < b[3] - EPS and b[1] < a[3] - EPS
