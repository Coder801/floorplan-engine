"""Labels of the wiring sheet: where a label goes (Labels — a label does not cross routes, boxes,
connection points or labels already placed; soft areas only if nothing else is free) and the
texts of the bundle pieces and drops: "L2,0 ×5 (3+2)", "↓h1,9" (drawing/wiring.py draws them).
"""

from __future__ import annotations

import math
from collections.abc import Iterable, Sequence

from shapely import STRtree
from shapely.geometry import LineString, Point, box
from shapely.geometry.base import BaseGeometry

from floorplan_engine.drawing.layers import text_descender, text_width
from floorplan_engine.electrical.bundles import Bundle
from floorplan_engine.model.geometry import Vec
from floorplan_engine.model.scale import sheet

LENGTH_MM = 1.8  # length label height on the sheet
# Label notation (decision 2026-10-24): piece length "L1,4 ×3", vertical drop "↓h1,9",
# like the point height "h=300" on the electrical sheet; bare digits were unreadable
LENGTH = "L"
VERT = "h"
LENGTH_OFFSET_MM = 1.2  # a label beside a line: from the line (bundle edge) to the label
FRAME_PAD_MM = 0.4  # from the length label text to its frame
LENGTH_SLOTS = (0.5, 0.3, 0.7, 0.15, 0.85)  # label spots along the piece, fractions of length
POINT_CLEAR_MM = 2.5  # no labels around a connection point

Label = tuple[str, Vec, float]  # text, centre, angle


class Labels:
    """Label spots on the wiring sheet: a label does not cross routes, boxes, connection points
    or labels already placed."""

    def __init__(self, paths: Sequence[Sequence[Vec]]) -> None:
        lines = [LineString([p.as_tuple() for p in path]) for path in paths if len(path) > 1]
        self.lines = STRtree(lines)
        self.taken: list[BaseGeometry] = [
            Point(path[-1].as_tuple()).buffer(sheet(POINT_CLEAR_MM)) for path in paths if path
        ]
        self.soft: list[BaseGeometry] = []
        self.h = sheet(LENGTH_MM)
        self.descender = sheet(text_descender(LENGTH_MM))
        self.gap = sheet(LENGTH_OFFSET_MM)

    def block(self, area: BaseGeometry) -> None:
        self.taken.append(area)

    def avoid(self, area: BaseGeometry) -> None:
        """An area a label keeps off if it has another spot (soft): the point labels of the
        electrical sheet, which the sockets view lays over this one."""
        self.soft.append(area)

    def _rect(self, text: str, center: Vec, along: Vec) -> BaseGeometry:
        """The real extents of centred text: half the height above the centre, half the height
        and the descender below it (across is the text's up direction)."""
        w = sheet(text_width(text, LENGTH_MM)) / 2
        h = self.h / 2
        across = along.left()
        corners = [
            center + along * sx * w + across * up
            for sx in (-1, 1)
            for up in (-h - self.descender, h)
        ]
        return box(
            min(c.x for c in corners),
            min(c.y for c in corners),
            max(c.x for c in corners),
            max(c.y for c in corners),
        )

    def _free(self, rect: BaseGeometry, own: BaseGeometry | None = None, soft: bool = True) -> bool:
        """Nothing taken touches rect, and no route crosses it (but inside own: the bundle a
        framed label sits on); with soft, no soft area either (avoid)."""
        if any(rect.intersects(t) for t in self.taken):
            return False
        if soft and any(rect.intersects(t) for t in self.soft):
            return False
        for i in self.lines.query(rect):
            line = self.lines.geometries[i]
            if not rect.intersects(line):
                continue
            if own is None or not own.contains(rect.intersection(line)):
                return False
        return True

    def place(
        self,
        text: str,
        candidates: Iterable[tuple[Vec, Vec]],
        inside: BaseGeometry | None = None,
    ) -> Label | None:
        """The first free spot of (centre, text direction); it is taken. inside: the label must
        lie within it (line marks: the rooms, off the walls)."""
        spots = list(candidates)
        for soft in (True, False):  # off the soft areas first, then anywhere free
            for center, along in spots:
                rect = self._rect(text, center, along)
                if inside is not None and not inside.contains(rect):
                    continue
                if self._free(rect, soft=soft):
                    self.taken.append(rect)
                    return text, center, math.degrees(math.atan2(along.y, along.x))
        return None

    def place_bundle(self, text: str, b: Bundle) -> tuple[Label, BaseGeometry] | None:
        """Bundle piece label in a frame: on the bundle (the frame may cover only its own
        cables), else beside the outermost lane; a short piece gets no label. Returns the label
        and its frame, which is taken."""
        pad = sheet(FRAME_PAD_MM)
        if sheet(text_width(text, LENGTH_MM)) + 2 * (pad + self.gap) > b.length:
            return None
        along = Vec(1.0, 0.0) if b.axis == "h" else Vec(0.0, 1.0)
        across = Vec(0.0, 1.0) if b.axis == "h" else Vec(1.0, 0.0)
        mid = (b.band[0] + b.band[1]) / 2
        reach = self.gap + pad + self.h / 2
        sides = (across * (b.band[1] + reach + self.descender), across * (b.band[0] - reach))
        corridor = _corridor(b).buffer(sheet(0.05))
        slots = [b.lo + (b.hi - b.lo) * t for t in LENGTH_SLOTS]

        def at(pos: float) -> Vec:
            return Vec(pos, b.fixed) if b.axis == "h" else Vec(b.fixed, pos)

        spots: list[tuple[Vec, Vec, BaseGeometry | None]]
        spots = [(at(pos) + across * mid, along, corridor) for pos in slots]
        spots += [(at(pos) + side, along, None) for pos in slots for side in sides]
        for soft in (True, False):  # off the soft areas first, then anywhere free
            for center, d, own in spots:
                frame = self._rect(text, center, d).buffer(pad, join_style="mitre")
                if self._free(frame, own, soft):
                    self.taken.append(frame)
                    return (text, center, math.degrees(math.atan2(d.y, d.x))), frame
        return None

    def place_end(self, path: Sequence[Vec], text: str, at_end: bool) -> Label | None:
        """Label at the end (or start) of a route: beside the last piece or past the end."""
        if len(path) < 2:
            return None
        tip, prev = (path[-1], path[-2]) if at_end else (path[0], path[1])
        if (tip - prev).length() < 1e-9:
            return None
        u = (tip - prev).unit()
        along = _readable(u)
        half_w = sheet(text_width(text, LENGTH_MM)) / 2
        clear = sheet(POINT_CLEAR_MM)
        side = along.left() * (self.gap + self.h / 2)
        back = tip - u * (clear + half_w)
        beyond = tip + u * (clear + half_w)
        return self.place(text, [(back + side, along), (back - side, along), (beyond, along)])


def _corridor(b: Bundle) -> BaseGeometry:
    """The strip the bundle piece's lanes fill, model mm."""
    lo, hi = b.lo, b.hi
    if b.axis == "h":
        return box(lo, b.fixed + b.band[0], hi, b.fixed + b.band[1])
    return box(b.fixed + b.band[0], lo, b.fixed + b.band[1], hi)


def _readable(direction: Vec) -> Vec:
    """Text direction along a piece: left to right or bottom to top."""
    if direction.x < -1e-9 or (abs(direction.x) <= 1e-9 and direction.y < 0):
        return direction * -1.0
    return direction


def length_label(
    mm: float, cables: int, stacks: Sequence[int] = (), in_conduit: bool = False
) -> str:
    """Bundle piece label: "L1,4" is the length in m; "×3" is the cable count if more than one;
    "(3+2)" the cables of each lane across the bundle when a stack of two or more lies on one pad
    (decision 2026-12-14, bundles.STACK_MAX): a stack is drawn as one line. In conduit the
    cables of each conduit in square brackets, "[3+2]", a single shared conduit too, "[3]"
    (decision 2026-12-15): the installer tells a conduit from a stack."""
    out = f"{LENGTH}{metres(mm)}" + (f" ×{cables}" if cables > 1 else "")
    if max(stacks, default=0) > 1 and (in_conduit or len(stacks) > 1):
        listed = "+".join(str(n) for n in stacks)
        out += f" [{listed}]" if in_conduit else f" ({listed})"
    return out


def metres(mm: float) -> str:
    """Millimetres as metres to 0,1 with a decimal comma: 1940 → "1,9"."""
    return f"{mm / 1000:.1f}".replace(".", ",")
