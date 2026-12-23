"""Bundle marks on a ceiling view (decision 2026-12-23: a dense bundle by a mark and a table, not a
long shelf). A bundle stretch whose shelf (ceiling_marks.shelf_lines, the same marks one after
another folded into "— 3 шт.") would have more than MAX_SHELF lines gets no leader: a short mark
"Ж1" in a frame beside the bundle, and its cables are a row of the table "Пучки — <room>,
<plane>" beside the view (bundles_table): the mark, the cables in the order of the lanes, how
many. Smaller bundles keep their leader (ceiling_marks.py).

Numbering per view, the same for the drawing and the table: the sets of cables in reading order
of where their stretches lie (left to right, then top to bottom, by the middle of the longest
piece), "Ж1", "Ж2"…; stretches with the same cables share the mark, so a long bundle broken by a
turn or a passage carries it more than once; a changed set is a new mark. A room drawn in parts
(electrical/ceiling_parts.py) is numbered as a whole: each part shows and lists its marks under
the room's numbers (shown_marks), a bundle crossing the cut line has one mark on both.

The mark goes beside the bundle, off every line and label, at spots along its longest pieces;
with no such room it goes over the bundle itself on a white ground. Its frame and text are part
of the object of the bundle's first cable (lane_key): hovering it lights that line; the clash
count (drawing/clashes.py) counts its text.
"""

from __future__ import annotations

from collections.abc import Sequence
from dataclasses import dataclass

from ezdxf.colors import RGB
from ezdxf.enums import TextEntityAlignment
from ezdxf.layouts.layout import Paperspace

from floorplan_engine.drawing.ceiling_marks import (
    MARK_MM,
    SLOTS,
    At,
    Board,
    Stretch,
    Tagged,
    lane_crosses,
    shelf_lines,
    stretch_lanes,
    stretches,
)
from floorplan_engine.drawing.layers import TEXT_DIM_MM, WIRE_INK, add_text, text_width
from floorplan_engine.drawing.tables import CELL_PAD, TEXT_GAP, Column, Table
from floorplan_engine.electrical.bundles import Bundle
from floorplan_engine.electrical.ceilings import CeilingView, lane_key
from floorplan_engine.electrical.mounting import text
from floorplan_engine.electrical.wiring_model import Wiring
from floorplan_engine.model.geometry import Vec
from floorplan_engine.model.texts import Language, tr

MAX_SHELF = 4  # a shelf of more lines than this is a bundle mark and a table row
FRAME_PAD = 0.5  # from the text to its frame, sheet mm
GAPS = (0.6, 1.6)  # from the outer lane to the frame, sheet mm
LW_FRAME = 25
ROW_H = 5.5  # table rows
CABLES_MM = 90.0  # the cable lines on one row of the table, sheet mm
Box = tuple[float, float, float, float]


@dataclass(frozen=True)
class BundleMark:
    """A bundle mark of a view: its label, its cables (line numbers in the wiring), the lines of
    the table in lane order (text, first cable) and how many cables."""

    label: str
    runs: frozenset[int]
    lines: tuple[tuple[str, int], ...]
    count: int


def bundle_marks(
    view: CeilingView,
    wiring: Wiring,
    paths: Sequence[Sequence[Vec]],
    bundles: Sequence[Bundle],
    scale: float,
    language: Language,
) -> list[BundleMark]:
    """The bundle marks of the view in their order (1:scale): one per set of cables whose shelf
    would be longer than MAX_SHELF."""
    index = {r.id: k for k, r in enumerate(wiring.runs)}
    here = [index[rid] for rid in view.runs]
    places: dict[frozenset[int], tuple[float, float]] = {}
    found: dict[frozenset[int], list[tuple[str, int]]] = {}
    for s in stretches(view, bundles, lambda p: p * (1 / scale), here):
        lines = found.get(s.runs) or shelf_lines(wiring, stretch_lanes(s, paths), language)
        if len(lines) <= MAX_SHELF:
            continue
        _, p, q = s.pieces[0]
        mid = (p + q) * 0.5
        place = (float(round(mid.x)), float(-round(mid.y)))
        found.setdefault(s.runs, lines)
        places[s.runs] = min(place, places.get(s.runs, place))
    prefix = tr("bundle_prefix", language)
    ordered = sorted(found, key=lambda runs: (places[runs], sorted(runs)))
    return [
        BundleMark(f"{prefix}{n}", runs, tuple(found[runs]), len(runs))
        for n, runs in enumerate(ordered, 1)
    ]


def shown_marks(
    view: CeilingView,
    wiring: Wiring,
    paths: Sequence[Sequence[Vec]],
    bundles: Sequence[Bundle],
    marks: Sequence[BundleMark],
    scale: float,
) -> list[BundleMark]:
    """Of the marks of a whole room (bundle_marks), those with a stretch on view at 1:scale (a
    part of the room, electrical/ceiling_parts.py): its table lists them, under the same labels as
    on the other parts."""
    index = {r.id: k for k, r in enumerate(wiring.runs)}
    here = [index[rid] for rid in view.runs]
    on = {s.runs for s in stretches(view, bundles, lambda p: p * (1 / scale), here)}
    return [m for m in marks if m.runs in on]


def bundles_table(
    view: CeilingView, marks: Sequence[BundleMark], language: Language
) -> Table | None:
    """The table "Пучки" beside the view: a mark's cable lines in lane order, one after another
    on a row, "QF6 3×1,5; QF14 3×2,5;", as many as fit CABLES_MM, then the next row; the mark
    and the count on its first row (2026-12-23: a row per cable made a room's table taller than
    the sheet); None without marks."""
    if not marks:
        return None
    rows: list[tuple[str, str, str]] = []
    for m in marks:
        for n, s in enumerate(cable_rows([s for s, _ in m.lines])):
            rows.append((m.label, s, str(m.count)) if n == 0 else ("", s, ""))
    titles = (
        tr("bundles_mark", language),
        tr("bundles_cables", language),
        tr("bundles_count", language),
    )
    columns = tuple(
        Column(t, _width([t, *(r[k] for r in rows)]), "left" if k == 1 else "center")
        for k, t in enumerate(titles)
    )
    plane = text(f"plane_{view.plane}", language)
    title = tr("bundles_title", language, room=view.room_name, plane=plane)
    return Table(title, columns, tuple(rows), row_h=ROW_H)


def cable_rows(lines: Sequence[str]) -> list[str]:
    """The cable lines of a mark on table rows, in order: on a row as many as fit CABLES_MM,
    "; " between, a row that goes on ends with ";"."""
    rows: list[list[str]] = []
    for s in lines:
        if rows and text_width("; ".join([*rows[-1], s]) + ";", TEXT_DIM_MM) <= CABLES_MM:
            rows[-1].append(s)
        else:
            rows.append([s])
    return ["; ".join(r) + (";" if k + 1 < len(rows) else "") for k, r in enumerate(rows)]


def _width(texts: Sequence[str]) -> float:
    return max(text_width(t, TEXT_DIM_MM) for t in texts) + 2 * CELL_PAD + TEXT_GAP


def draw_bundle_marks(
    psp: Paperspace,
    at: At,
    view: CeilingView,
    wiring: Wiring,
    paths: Sequence[Sequence[Vec]],
    bundles: Sequence[Bundle],
    marks: Sequence[BundleMark],
    layer: str,
    board: Board,
) -> Tagged:
    """A mark on each stretch of a marked set: beside the bundle where it is free, else over it
    on white; none free of the labels — not on this stretch."""
    if not marks:
        return []
    by_runs = {m.runs: m for m in marks}
    index = {r.id: k for k, r in enumerate(wiring.runs)}
    here = [index[rid] for rid in view.runs]
    out: Tagged = []
    for s in stretches(view, bundles, at, here):
        mark = by_runs.get(s.runs)
        if mark is None:
            continue
        spots = _spots(at, paths, s, mark.label)
        found = next((b for strict in (True, False) for b, over in spots
                      if over != strict and board.free(b, strict)), None)  # fmt: skip
        if found is None:
            continue
        board.taken.append(found)
        start = len(psp)
        _draw_mark(psp, mark.label, found, layer)
        first = wiring.runs[mark.lines[0][1]].id
        out += [(psp[k], lane_key(view, first)) for k in range(start, len(psp))]
    return out


def _spots(
    at: At, paths: Sequence[Sequence[Vec]], s: Stretch, label: str
) -> list[tuple[Box, bool]]:
    """Frames for the mark along the stretch's pieces, longest first: beside the outer lanes on
    either side (over = False), then centred over the bundle (over = True)."""
    w = text_width(label, MARK_MM) + 2 * FRAME_PAD
    h = MARK_MM + 2 * FRAME_PAD
    beside: list[tuple[Box, bool]] = []
    over: list[tuple[Box, bool]] = []
    for b, p, q in s.pieces:
        for t in SLOTS:
            m = p + (q - p) * t
            crosses = lane_crosses(b, m, paths)
            if crosses is None:
                continue
            lo, hi = min(c for _, c in crosses), max(c for _, c in crosses)
            if b.axis == "h":
                a, z = at(Vec(m.x, lo)), at(Vec(m.x, hi))
                for g in GAPS:
                    beside.append(((a.x - w / 2, z.y + g, a.x + w / 2, z.y + g + h), False))
                    beside.append(((a.x - w / 2, a.y - g - h, a.x + w / 2, a.y - g), False))
            else:
                a, z = at(Vec(lo, m.y)), at(Vec(hi, m.y))
                for g in GAPS:
                    beside.append(((z.x + g, a.y - h / 2, z.x + g + w, a.y + h / 2), False))
                    beside.append(((a.x - g - w, a.y - h / 2, a.x - g, a.y + h / 2), False))
            c = (a + z) * 0.5
            over.append(((c.x - w / 2, c.y - h / 2, c.x + w / 2, c.y + h / 2), True))
    return beside + over


def _draw_mark(psp: Paperspace, label: str, box: Box, layer: str) -> None:
    x0, y0, x1, y1 = box
    corners = [(x0, y0), (x1, y0), (x1, y1), (x0, y1)]
    back = psp.add_hatch(dxfattribs={"layer": layer, "true_color": 0xFFFFFF})
    back.set_solid_fill(rgb=RGB(255, 255, 255))
    back.paths.add_polyline_path(corners, is_closed=True)
    attribs = {
        "layer": layer,
        "lineweight": LW_FRAME,
        "true_color": WIRE_INK,
        "linetype": "Continuous",
    }
    psp.add_lwpolyline(corners, close=True, dxfattribs=attribs)
    centre = Vec((x0 + x1) / 2, (y0 + y1) / 2)
    add_text(psp, label, centre, MARK_MM, layer, align=TextEntityAlignment.MIDDLE_CENTER,
             color=WIRE_INK, scale=1.0)  # fmt: skip
