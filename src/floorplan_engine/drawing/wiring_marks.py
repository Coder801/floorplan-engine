"""Line marks on the wiring sheet (decision 2026-11-28): group and cable beside the line,
"QF3 3×1,5", as on a working drawing, without clutter.

Which lines get a mark: every line from the panel (one per cable that leaves it), and once per
group each other cable it uses beyond its line from the panel (a 4×1,5 leg to a two-key switch,
a light chain): on the longest such leg, the next one if that has no room. Legs that repeat a
mark already given get none. Low-voltage lines carry
only the cable ("UTP cat.6"): their group is not a breaker.
Where: beside the line, along a straight piece of it, inside the rooms (`Wiring.free`: never on a
wall), never over routes, boxes, points or other labels (the sheet's label placer). Pieces where
the line runs alone come first, longer first; beside a bundle only the outermost lane can take a
mark, the others are crossed by their neighbours. A line with no free spot is skipped; a group
left without any mark is tried again on all its lines with more spots and wider offsets, so
every group is marked at least once when the sheet has any room at all (`draw_marks` returns
the groups it could not mark).
The mark is part of the line's object (tagged wire:<id>): it is always shown and highlights
with the line; it is on the line's layer, in the wiring ink (layers.WIRE_INK, 2026-12-10).
"""

from __future__ import annotations

import itertools
import math
import re
from collections.abc import Iterable, Sequence
from typing import Protocol

from ezdxf.layouts.layout import Modelspace
from shapely.geometry.base import BaseGeometry

from floorplan_engine.drawing.callouts import reading
from floorplan_engine.drawing.ids import tagged
from floorplan_engine.drawing.layers import WIRE_INK, add_text, text_descender, text_width
from floorplan_engine.electrical.bundles import Bundle
from floorplan_engine.electrical.wiring_model import Run, Wiring, cable_parts
from floorplan_engine.model.geometry import Vec
from floorplan_engine.model.scale import sheet

MARK_MM = 1.8  # mark height on the sheet, as the length labels
MARK_OFFSET_MM = 1.2  # from the line to the near edge of the mark, sheet mm
SLOTS = (0.5, 0.3, 0.7, 0.15, 0.85)  # spots along a piece, fractions of its length
RETRY_SLOTS = tuple(k / 20 for k in range(1, 20))  # a group with no mark yet: more spots
RETRY_OFFSETS = (1.0, 2.0, 3.0)  # and wider offsets, times MARK_OFFSET_MM
_SECTION = re.compile(r"(\d+)\s*[xх×]\s*(\d+(?:[.,]\d+)?)")

Spot = tuple[Vec, Vec]  # text centre and reading direction, model mm


class Placer(Protocol):
    """The sheet's label placer (wiring_labels.Labels): the first free spot is taken."""

    def place(
        self, text: str, candidates: Iterable[Spot], inside: BaseGeometry | None = None
    ) -> tuple[str, Vec, float] | None: ...


def cable_text(mark: str) -> str:
    """Cable mark as on a drawing: "3x1.5" → "3×1,5"; a mark without sizes stays as it is. A line
    of several cables (wiring_model.cable_parts, decision 2026-12-18): the same ones as
    "2×(2×1,5)", different ones "3×1,5 + 2×1,5"."""
    parts = cable_parts(mark)
    if len(parts) > 1:
        texts = [cable_text(p) for p in parts]
        same = len(set(texts)) == 1
        return f"{len(texts)}×({texts[0]})" if same else " + ".join(texts)
    return _SECTION.sub(lambda m: f"{m[1]}×{m[2].replace('.', ',')}", mark)


def mark_text(run: Run) -> str:
    """ "QF3 3×1,5"; a low-voltage line — its cable only."""
    cable = cable_text(run.mark)
    return cable if run.circuit == "low" and not run.led else f"{run.group} {cable}"


def marked_runs(wiring: Wiring) -> list[list[int]]:
    """Marks to place, each with the lines that may carry it, in order: every line from the
    panel on its own; then per group each cable its lines from the panel do not have, on its
    legs longest first."""
    out: list[list[int]] = []
    given: set[tuple[str, str]] = set()
    for k, r in enumerate(wiring.runs):
        if r.source == "board":
            out.append([k])
            given.add((r.group, r.mark))
    legs: dict[tuple[str, str], list[int]] = {}
    for k, r in enumerate(wiring.runs):
        if (r.group, r.mark) not in given:
            legs.setdefault((r.group, r.mark), []).append(k)
    for lines in legs.values():
        out.append(sorted(lines, key=lambda k: -_plan_length(wiring.runs[k].path)))
    return out


def _shared(k: int, at: Vec, axis: str, bundles: Sequence[Bundle]) -> bool:
    """The spot of line k lies on a bundle piece it shares with other lines."""
    pos, cross = (at.x, at.y) if axis == "h" else (at.y, at.x)
    for b in bundles:
        if b.axis != axis or k not in b.runs or len(b.runs) < 2:
            continue
        if b.lo <= pos <= b.hi and b.band[0] - 1 <= cross - b.fixed <= b.band[1] + 1:
            return True
    return False


def spots(
    k: int,
    path: Sequence[Vec],
    text: str,
    bundles: Sequence[Bundle],
    slots: Sequence[float] = SLOTS,
    offsets: Sequence[float] = (1.0,),
) -> list[Spot]:
    """Candidate spots beside line k: on pieces long enough for the text, both sides; pieces
    where it runs alone first, then longer pieces first."""
    width = sheet(text_width(text, MARK_MM))
    h = sheet(MARK_MM)
    descender = sheet(text_descender(MARK_MM))
    ranked: list[tuple[bool, float, int, Spot]] = []
    order = itertools.count()
    for a, b in itertools.pairwise(path):
        length = (b - a).length()
        if length < width + 2 * sheet(MARK_OFFSET_MM):
            continue
        u = (b - a) * (1.0 / length)
        d, up = reading(u)
        axis = "h" if abs(u.y) < 1e-9 else "v" if abs(u.x) < 1e-9 else ""
        for t in slots:
            on = a + (b - a) * t
            shared = bool(axis) and _shared(k, on, axis, bundles)
            for f in offsets:
                gap = sheet(MARK_OFFSET_MM) * f
                for side in (up * (gap + h / 2 + descender), up * -(gap + h / 2)):
                    ranked.append((shared, -length, next(order), (on + side, d)))
    ranked.sort(key=lambda s: s[:3])
    return [s[3] for s in ranked]


def draw_marks(
    msp: Modelspace,
    wiring: Wiring,
    paths: Sequence[Sequence[Vec]],
    bundles: Sequence[Bundle],
    layers: Sequence[str],
    labels: Placer,
) -> list[str]:
    """Marks of the lines (marked_runs); returns the groups left without any mark."""
    marked: set[str] = set()

    def put(k: int, candidates: list[Spot]) -> bool:
        run = wiring.runs[k]
        placed = labels.place(mark_text(run), candidates, wiring.free)
        if placed is None:
            return False
        text, at, angle = placed
        with tagged(msp, "wire", run.id):
            add_text(msp, text, at, MARK_MM, layers[k], angle, color=WIRE_INK)
        marked.add(run.group)
        return True

    for lines in marked_runs(wiring):
        any(put(k, spots(k, paths[k], mark_text(wiring.runs[k]), bundles)) for k in lines)
    missing: list[str] = []
    for group in dict.fromkeys(r.group for r in wiring.runs):
        if group in marked:
            continue
        lines = [k for k, r in enumerate(wiring.runs) if r.group == group and len(paths[k]) > 1]
        lines.sort(key=lambda k: -_plan_length(paths[k]))
        text_of = {k: mark_text(wiring.runs[k]) for k in lines}
        if not any(
            put(k, spots(k, paths[k], text_of[k], bundles, RETRY_SLOTS, RETRY_OFFSETS))
            for k in lines
        ):
            missing.append(group)
    return missing


def _plan_length(path: Sequence[Vec]) -> float:
    return math.fsum((b - a).length() for a, b in itertools.pairwise(path))
