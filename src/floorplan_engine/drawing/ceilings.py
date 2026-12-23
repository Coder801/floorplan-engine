"""Ceiling of a room on the "Elevations" sheets (decision 2026-11-12): one more plane next to the
room's walls, seen from above as on the plan, at the set's scale (electrical/ceilings.py:
ceiling_views; a floor route plane is drawn the same way). Decision 2026-12-23: the view reads as
a working drawing, the installer needs no viewer to follow it.

The heading as on an engineering sheet: "Спальня — потолок. План прокладки кабелей  М 1:25" in
large type, the size and which walls the offsets are counted from under it. The room for the
orientation (drawing/ceiling_room.py): its walls with their thickness, a light fill as on the
plan, the doors with their leaf and swing, the windows as on the plan (of this room and of its
neighbours, where they cut its walls); the wall codes outside in large type, a short wall's code
moved along it off its neighbour's.

The lines of the plane: each on its own lane of the bundle (drawing/wiring.lay_out, as on the
wiring sheet), in the wiring ink, cut by the room with its walls; the kind of a line is told by
its weight and pattern (wire_style.ceiling_look: lighting fine dots, sockets a thick solid line,
heavy lines a thick long dash, low voltage a dash, 12 V LED dash-dot-dot). Marks
(drawing/ceiling_marks.py): a cable running alone "QF3 3×1,5" along its line; a bundle a
stroke across it and a leader to a shelf listing its cables in the order of the lanes; a dense
bundle (a shelf of more than four lines) a framed mark "Ж1" beside it and a row in the table
"Пучки" beside the view (drawing/ceiling_bundles.py). A turn is drawn round with the radius the
cable takes (drawing/mounting.lane_turns); the usual radius of a single cable is not signed (it
is in the notes beside the view, common_radius), a bundle turn is, "R70–95", and a single cable
with a radius of its own, where there is room.

Fixings (drawing/ceiling_rows.py): the rows of
electrical/fixing_layout.py pale under the cables, without numbers; on a straight piece of a line
its step "шаг 500" where there is room (ceiling_rows.draw_steps), no rows table on the sheet.
Boxes "К3". Line ends: a ring with a dot is a drop down a wall (its
cable is on that wall's elevation), a ring with a cross a point on the ceiling, a square the
panel; beside them the point numbers of the electrical sheet (the group too if the line has no
mark on the view). The legend and the notes of the view are a block of their own beside it
(drawing/ceiling_legend.py).

No label lies on another label, a box, a line end or a fixing mark (decision 2026-12-22, counted by
drawing/clashes.py in the tests and scripts/check_layout.py): a label goes only where it is free,
else it is not drawn. A line end label goes beside its symbol, a step farther, then farther on a
thin leader. Below: offsets from the left wall, on the right: from the bottom wall (ordinate
dimensions as on the elevations, ceiling_room.draw_dims), a pale dashed leader from every
dimensioned spot to its value; a
value with its leaders and spots is its own object, "dim:<room>.ceiling.x1450": hovering it in the
viewer lights what it measures.

A part of a view (a big room in a room file, electrical/ceiling_parts.py) is drawn the same way,
its piece of the room only, with the offsets from the room's walls; "…, часть 1 из 2" in the
heading, under it a line per cut line, "Линия разреза А–А: продолжение на листе «Потолок, часть
2»", and the cut line itself across the room, a thick dash and dot with its letter at each end.

The whole view is the object "elevation:<room>.ceiling" (".floor" for a floor plane): the viewer
pages it with the walls; a line with its marks and shelf lines, a box, a row, a spot and a wall
drop are objects of their own, "lane:…", "vbox:…", "frow:…", "fix:…", "clamp:…". Cables, fixings
and boxes are on their own layers.
"""

from __future__ import annotations

from collections import Counter, defaultdict
from collections.abc import Mapping, Sequence

from ezdxf.colors import RGB
from ezdxf.entities.dxfgfx import DXFGraphic
from ezdxf.enums import TextEntityAlignment
from ezdxf.layouts.layout import Paperspace
from shapely.geometry import LineString, Point
from shapely.geometry import box as shape_box
from shapely.geometry.base import BaseGeometry
from shapely.ops import unary_union

from floorplan_engine.drawing.ceiling_bundles import BundleMark, bundle_marks, draw_bundle_marks
from floorplan_engine.drawing.ceiling_marks import Board, draw_line_marks
from floorplan_engine.drawing.ceiling_room import (
    CODE_GAP,
    CODE_MM,
    CODE_PAD,
    LABEL_MM,
    SOLID,
    Pen,
    draw_dims,
    draw_room,
)
from floorplan_engine.drawing.ceiling_rows import draw_axes, draw_marks, draw_steps
from floorplan_engine.drawing.ids import set_object_id, tagged
from floorplan_engine.drawing.layers import (
    BOX_TEXT_MM,
    E_ELEV,
    M_FIX,
    W_BOX,
    WIRE_INK,
    add_text,
    text_width,
)
from floorplan_engine.drawing.mounting import Bend, Turns, bend_label, rounded
from floorplan_engine.drawing.views import (
    BOX,
    DARK,
    GREY,
    JOG,
    LIGHT,
    LW_THIN,
    LW_WALL,
    TICK,
    ElevationPanel,
)
from floorplan_engine.drawing.wire_style import LW_BOX, WireLook
from floorplan_engine.electrical.boxes import BOX_SIZE_MM
from floorplan_engine.electrical.bundles import Bundle
from floorplan_engine.electrical.ceilings import (
    CeilingEnd,
    CeilingView,
    box_key,
    lane_key,
    view_offsets,
)
from floorplan_engine.electrical.fixing_layout import FixingRow, WallDrop
from floorplan_engine.electrical.mounting import text
from floorplan_engine.electrical.mounting_norms import PRACTICE
from floorplan_engine.electrical.point_numbers import ranges
from floorplan_engine.electrical.wiring_model import Wiring
from floorplan_engine.model.geometry import RoomGeometry, Vec
from floorplan_engine.model.texts import Language, tr

# The heading larger than the labels and the wall codes (ceiling_room), as on an engineering sheet
TITLE_MM = 3.5
SUB_MM = 2.0
HEAD = TITLE_MM + 1.2 + SUB_MM + 2.0  # the heading and the line under it, then a gap
SUB_STEP = SUB_MM + 1.0  # the cut note of a part under the line under the heading
CUT_MM = CODE_MM  # the cut letters "А" at the ends of a cut line, as large as the wall codes
LW_CUT = 50  # the cut line: a thick dash and dot, as on a drawing
CUT_DASH, CUT_GAP, CUT_DOT = 6.0, 1.0, 0.5  # sheet mm
CODE_SHIFTS = (0.0, 3.0, -3.0, 6.0, -6.0, 9.0, -9.0)  # a code along its wall, sheet mm
CODE_SPACE = 1.2  # between two codes, sheet mm
END_R = 0.75  # line end marker radius, sheet mm
DEFAULT_LOOK = WireLook(SOLID, 25)  # a line without a look of its own
BEND_GAPS = (2.0, 3.0, 4.5)  # from the corner to the radius label, nearest first, sheet mm
END_GAPS = (0.5, 1.8, 3.5, 5.5)  # from a line end to its label; the last two with a leader, mm
DIAGONAL = 0.7071  # a diagonal step: the same distance from the symbol as a straight one
SAME_RADIUS_MM = 12.0  # a single line's radius is not signed again this close, sheet mm
Box = tuple[float, float, float, float]  # x0, y0, x1, y1 in sheet mm


def ceiling_panel(
    view: CeilingView,
    wiring: Wiring,
    paths: Sequence[Sequence[Vec]],
    turns: Turns,
    cable_layers: Mapping[str, str],
    looks: Mapping[str, WireLook],
    rows: Sequence[FixingRow],
    drops: Sequence[WallDrop],
    scale: float,
    language: Language,
    bundles: Sequence[Bundle] = (),
    rooms: Sequence[RoomGeometry] = (),
    marks: Sequence[BundleMark] | None = None,
) -> ElevationPanel:
    """The view of one plane of one room at 1:scale; paths are the line lanes and bundles their
    pieces (lay_out), turns their radii and fillets (lane_turns), cable_layers the layer of each
    line (wiring.cable_layer), looks its weight and pattern (wire_style.ceiling_looks), all of the
    whole wiring; rows and drops the fixing rows of this view and the wall drops it marks
    (fixing_layout: RoughIn.room_rows, RoughIn.view_drops); rooms the room geometries, for the
    doors and windows in its walls; marks the bundle marks (ceiling_bundles.bundle_marks), of the
    whole room for a part of it, so the parts number the bundles alike; draw is from the block's
    top-left corner."""
    xs, ys = view_offsets(view, wiring)
    x0, y0, x1, y1 = view.clip.bounds
    w, h = (x1 - x0) / scale, (y1 - y0) / scale
    notes = cut_notes(view, language)
    head = HEAD + SUB_STEP * len(notes)
    width = max(
        w + 2 * CODE_PAD + _ord_width(ys) + JOG,
        text_width(_title(view, scale, language), TITLE_MM),
        text_width(_sub(view, language), SUB_MM),
        *(text_width(n, SUB_MM) for n in notes),
    )
    height = head + CODE_PAD + h + CODE_PAD + _ord_width(xs) + JOG
    big = (
        list(marks)
        if marks is not None
        else bundle_marks(view, wiring, paths, bundles, scale, language)
    )

    def draw(psp: Paperspace, top_left: Vec) -> None:
        origin = Vec(top_left.x + CODE_PAD, top_left.y - HEAD - CODE_PAD - h)
        # The scales first: their light dashes and spots go under the cables, the boxes and the
        # labels (2026-12-22: over a box they crossed its "К3")
        draw_dims(psp, view, wiring, scale, origin, (xs, ys))
        with tagged(psp, "elevation", f"{view.room}.{view.plane}"):
            lanes = _draw(
                psp, view, wiring, paths, bundles, turns, cable_layers, looks, rows, drops,
                rooms, scale, language, top_left, origin, big,
            )  # fmt: skip
        # Each line's lanes and marks are an object of their own (lane_key): its row in the side
        # panel lights it, the viewer pages it with the view (walls.ownerOf); so is each box with
        # its label (box_key): a click shows its hint with the box scheme; and each fixing row,
        # spot and wall drop (fixing_layout keys): hovering one shows its binding
        for entity, key in lanes:
            set_object_id(entity, *key.split(":", 1))

    return ElevationPanel(width, height, draw)


def _title(view: CeilingView, scale: float, language: Language) -> str:
    plane = text(f"plane_{view.plane}", language)
    if view.part:
        part = tr("ceiling_part", language, n=view.part, of=view.parts)
        plane = f"{plane}, {part}"
    return tr("ceiling_view_title", language, room=view.room_name, plane=plane, scale=f"{scale:g}")


def part_tab(plane: str, part: int, language: Language) -> str:
    """The tab of a part of a view in a room file: "Стеля, частина 2"; the cut notes name it."""
    tab = tr("room_tab_ceiling" if plane == "ceiling" else "room_tab_floor", language)
    return tr("room_tab_part", language, tab=tab, n=part)


def cut_notes(view: CeilingView, language: Language) -> list[str]:
    """A line per cut line of a part, under the heading: "Лінія розрізу А–А — продовження на
    аркуші «Стеля, частина 2»"."""
    return [
        tr(
            "ceiling_cut_note",
            language,
            letter=c.letter,
            sheet=part_tab(view.plane, c.other, language),
        )
        for c in view.cuts
    ]


def _sub(view: CeilingView, language: Language) -> str:
    size = view.size
    if view.left is not None and view.bottom is not None:
        side = text("view_side", language, left=view.left, bottom=view.bottom)
    else:
        side = text("view_side_corner", language)
    return tr("ceiling_view_size", language, w=f"{size.x:.0f}", h=f"{size.y:.0f}", side=side)


def _ord_width(values: Sequence[float]) -> float:
    longest = max((text_width(f"{v:.0f}", LABEL_MM) for v in values), default=0.0)
    return TICK + JOG + 0.5 + longest


def common_radius(view: CeilingView, turns: Turns) -> float:
    """The usual bend radius of a single cable on the view, model mm: the one most of its single
    turns in the room take (the smaller of equally many); without such turns the bare cable's
    norm. It is in the notes, not on the drawing; a single turn with another radius is signed."""
    inner = view.inner
    here = set(view.runs)
    radii = Counter(
        round(b.radii[0])
        for b in turns.bends
        if len(b.radii) == 1 and b.runs[0] in here and inner.contains(Point(b.at.x, b.at.y))
    )
    if not radii:
        return PRACTICE.bare_bend
    return float(min(radii, key=lambda r: (-radii[r], r)))


def _draw(
    psp: Paperspace,
    view: CeilingView,
    wiring: Wiring,
    paths: Sequence[Sequence[Vec]],
    bundles: Sequence[Bundle],
    turns: Turns,
    cable_layers: Mapping[str, str],
    looks: Mapping[str, WireLook],
    rows: Sequence[FixingRow],
    drops: Sequence[WallDrop],
    rooms: Sequence[RoomGeometry],
    scale: float,
    language: Language,
    top_left: Vec,
    origin: Vec,
    big: Sequence[BundleMark],
) -> list[tuple[DXFGraphic, str]]:
    """Draw the view; returns the primitives with objects of their own: the cable lanes and their
    marks (lane_key), the boxes with their labels (box_key), the fixing rows, spots and wall
    drops."""
    bx0, by0, _, _ = view.clip.bounds
    pen = Pen(psp, origin, bx0, by0, scale)
    at = pen.at
    inner = view.inner
    taken: list[Box] = []

    pen.label(_title(view, scale, language), Vec(top_left.x, top_left.y - TITLE_MM / 2), TITLE_MM)
    sub_at = Vec(top_left.x, top_left.y - TITLE_MM - 1.2 - SUB_MM / 2)
    pen.label(_sub(view, language), sub_at, SUB_MM, color=GREY)
    for k, note in enumerate(cut_notes(view, language), 1):
        pen.label(note, sub_at - Vec(0, SUB_STEP * k), SUB_MM)
    faces = draw_room(pen, view, inner, rooms)
    # The cut lines of a part, their letters before the wall codes: the codes keep off them
    codes: list[Box] = _draw_cuts(pen, view, faces)
    taken += codes
    for wall in view.walls:
        mid = (wall.start + wall.end) * 0.5
        spot = at(mid + wall.outward * wall.thickness) + wall.outward * (CODE_GAP + CODE_MM / 2)
        # A short wall's code next to its neighbour's: moved along the wall, else left out (the
        # codes are on the plan and the elevations)
        tw, th = text_width(wall.code, CODE_MM) / 2, CODE_MM / 2
        along = (wall.end - wall.start) * (1 / (wall.end - wall.start).length())
        for shift in CODE_SHIFTS:
            c = spot + along * shift
            code_box = (c.x - tw, c.y - th, c.x + tw, c.y + th)
            if not any(_hit(_grown(code_box, CODE_SPACE), b) for b in codes):
                break
        else:
            continue
        pen.label(wall.code, c, CODE_MM, align=TextEntityAlignment.MIDDLE_CENTER, color=GREY)
        # The labels by the walls keep off the codes (2026-12-22: an end label pushed off the
        # fixing marks went over them)
        codes.append(code_box)
        taken.append(code_box)

    # Lines on their lanes, turns round, cut by the room with its walls
    index = {r.id: k for k, r in enumerate(wiring.runs)}
    fillets: dict[int, dict[int, float]] = defaultdict(dict)
    for (k, i), r in turns.fillets.items():
        fillets[k][i] = r
    # The fixing row axes under the cables
    lanes: list[tuple[DXFGraphic, str]] = draw_axes(psp, at, rows, M_FIX.name)
    wires: list[LineString] = []  # the cables on the sheet: the labels keep off them
    for rid in view.runs:
        k = index[rid]
        lane = rounded(paths[k], fillets.get(k, {}))
        if len(lane) < 2:
            continue
        pen.layer = cable_layers.get(rid, E_ELEV.name)
        look = looks.get(rid, DEFAULT_LOOK)
        for part in _parts(LineString([p.as_tuple() for p in lane]).intersection(view.clip)):
            pts = [at(Vec(x, y)) for x, y in part.coords]
            poly = pen.poly(pts, look.lineweight, WIRE_INK, linetype=look.linetype)
            lanes.append((poly, lane_key(view, rid)))
            wires.append(LineString([p.as_tuple() for p in pts]))

    # The fixing rows pale under the boxes (a box square is larger than the box, a spot by it
    # hides under the white square), before every label: the labels keep off the marks
    lanes += draw_marks(psp, at, rows, drops, M_FIX.name, taken)

    # Boxes: every white square first, then the labels, so no square hides another box's label
    pen.layer = W_BOX.name
    half = BOX_SIZE_MM / 2  # one square for every size, as on the wiring sheet (2026-11-17)
    squares = []
    for b in view.boxes:
        c = at(b.at)
        rect = (c.x - half, c.y - half, c.x + half, c.y + half)
        start = len(psp)
        # White over the lines, with the label inside, as on the wiring sheet (2026-11-18)
        back = psp.add_hatch(dxfattribs={"layer": pen.layer, "true_color": 0xFFFFFF})
        back.set_solid_fill(rgb=RGB(255, 255, 255))
        back.paths.add_polyline_path([p.as_tuple() for p in _corners(rect)], is_closed=True)
        pen.poly(_corners(rect), LW_BOX, BOX, close=True)
        taken.append(rect)
        squares.append((b, c))
        lanes += [(psp[k], box_key(view, b.id)) for k in range(start, len(psp))]
    for b, c in squares:
        start = len(psp)
        centred = TextEntityAlignment.MIDDLE_CENTER
        add_text(psp, b.label, c, BOX_TEXT_MM, pen.layer, align=centred, color=BOX, scale=1.0)
        lanes += [(psp[k], box_key(view, b.id)) for k in range(start, len(psp))]

    # Every line end symbol before the labels: a label keeps off the ends drawn after it too
    for end in view.ends:
        first = end.runs[0] if end.runs else ""
        pen.layer = W_BOX.name if end.kind == "board" else cable_layers.get(first, E_ELEV.name)
        _draw_end(pen, end, at(end.at), taken)

    # What the labels keep off: the cables and the wall faces; they stay on the room with its
    # walls, not out over the scales
    lines = unary_union([*wires, *faces])
    lo, hi = at(Vec(bx0, by0)), at(Vec(*view.clip.bounds[2:]))
    frame = (lo.x, lo.y, hi.x, hi.y)
    board = Board(taken, lines, frame)
    pen.layer = E_ELEV.name
    # Dense bundles first: a short mark "Ж1" by the bundle (ceiling_bundles.py), then the marks of
    # single cables and the leaders of the other bundles (ceiling_marks.py)
    lanes += draw_bundle_marks(psp, at, view, wiring, paths, bundles, big, E_ELEV.name, board)
    marks, marked = draw_line_marks(
        psp, at, view, wiring, paths, bundles, cable_layers, E_ELEV.name, board, language,
        {m.runs for m in big},
    )  # fmt: skip
    lanes += marks
    for end in view.ends:
        first = end.runs[0] if end.runs else ""
        pen.layer = W_BOX.name if end.kind == "board" else cable_layers.get(first, E_ELEV.name)
        unmarked = any(r not in marked for r in end.runs)
        _place(_end_label(end, unmarked), at(end.at), END_R, taken, pen, board.lines, frame)

    # Turn radii inside the turn, only where they are free of everything signed and of the
    # cables (2026-12-22): a bundle turn, and a single cable's turn only with a radius other than
    # the usual one of the view (common_radius: in the notes, 2026-12-23)
    pen.layer = M_FIX.name
    usual = common_radius(view, turns)
    signed: list[tuple[Vec, str]] = []
    for bend in sorted(turns.bends, key=lambda b: -len(b.radii)):
        if not _signed(bend, inner, usual):
            continue
        s = bend_label(bend)
        tw, th = text_width(s, LABEL_MM), LABEL_MM
        corner = at(bend.at)
        if any(s == t and (corner - p).length() < SAME_RADIUS_MM for p, t in signed):
            continue
        spots = [corner + bend.inside * (gap + tw / 2) for gap in BEND_GAPS]
        boxes = [(c.x - tw / 2, c.y - th / 2, c.x + tw / 2, c.y + th / 2) for c in spots]
        box = next((b for b in boxes if _free(b, taken, board.lines)), None)
        if box is None:
            continue
        c = Vec((box[0] + box[2]) / 2, (box[1] + box[3]) / 2)
        taken.append(box)
        signed.append((corner, s))
        pen.label(s, c, align=TextEntityAlignment.MIDDLE_CENTER, color=GREY)

    # The step of the fixings on the lines, last: where a mark, an end or a radius left room
    lanes += draw_steps(psp, at, rows, M_FIX.name, board, language)
    return lanes


def _draw_cuts(pen: Pen, view: CeilingView, faces: list[LineString]) -> list[Box]:
    """The cut lines of a part along its edges, a thick dash and dot past the walls, a letter
    at each end out of the room; the line goes to faces (the labels keep off it). Returns the
    letters' boxes."""
    x0, y0, x1, y1 = view.clip.bounds
    lo, hi = pen.at(Vec(x0, y0)), pen.at(Vec(x1, y1))
    reach = CODE_GAP  # past the outer faces of the walls
    out: list[Box] = []
    pen.layer = E_ELEV.name
    for cut in view.cuts:
        if cut.axis == "x":
            c = pen.at(Vec(cut.at, y0)).x
            a, b = Vec(c, lo.y - reach), Vec(c, hi.y + reach)
            ends = [Vec(c, b.y + CUT_MM / 2 + 0.3), Vec(c, a.y - CUT_MM / 2 - 0.3)]
        else:
            c = pen.at(Vec(x0, cut.at)).y
            a, b = Vec(lo.x - reach, c), Vec(hi.x + reach, c)
            w = text_width(cut.letter, CUT_MM) / 2
            ends = [Vec(a.x - w - 0.3, c), Vec(b.x + w + 0.3, c)]
        _chain(pen, a, b)
        faces.append(LineString([a.as_tuple(), b.as_tuple()]))
        tw, th = text_width(cut.letter, CUT_MM) / 2, CUT_MM / 2
        for e in ends:
            pen.label(cut.letter, e, CUT_MM, align=TextEntityAlignment.MIDDLE_CENTER)
            out.append((e.x - tw, e.y - th, e.x + tw, e.y + th))
    return out


def _chain(pen: Pen, a: Vec, b: Vec) -> None:
    """A dash and dot line as separate pieces: it looks the same in DXF, PNG and the viewer."""
    length = (b - a).length()
    d = (b - a) * (1 / length)
    t = 0.0
    while t < length:
        pen.line(a + d * t, a + d * min(t + CUT_DASH, length), LW_CUT, DARK)
        t += CUT_DASH + CUT_GAP
        if t < length:
            pen.line(a + d * t, a + d * min(t + CUT_DOT, length), LW_CUT, DARK)
        t += CUT_DOT + CUT_GAP


def _signed(bend: Bend, inner: BaseGeometry, usual: float) -> bool:
    """A turn worth a radius label: in the room, a bundle or a single cable off the usual."""
    if not inner.contains(Point(bend.at.x, bend.at.y)):
        return False
    return len(bend.radii) > 1 or round(bend.radii[0]) != round(usual)


def _draw_end(pen: Pen, end: CeilingEnd, c: Vec, taken: list[Box]) -> None:
    """A drop: a ring with a dot (the cable goes down); a ceiling point: a ring with a cross;
    the panel: a square."""
    color = WIRE_INK if end.groups else DARK
    r = END_R
    if end.kind == "board":
        pen.poly(_corners((c.x - r, c.y - r, c.x + r, c.y + r)), LW_WALL, DARK, close=True)
    else:
        pen.circle(c, r, color)
        if end.kind == "drop":
            pen.circle(c, r / 3, color)
        else:
            d = r * 0.7
            pen.line(Vec(c.x - d, c.y - d), Vec(c.x + d, c.y + d), LW_THIN, color)
            pen.line(Vec(c.x - d, c.y + d), Vec(c.x + d, c.y - d), LW_THIN, color)
    taken.append((c.x - r, c.y - r, c.x + r, c.y + r))


def _end_label(end: CeilingEnd, groups: bool = True) -> str:
    """The point numbers, "↓5", with the groups, "↓5 · QF1", if a line of the end has no mark on
    the view (groups); the panel its name. Placed where it is free (_place); with nowhere free it
    is not drawn: the point numbers are on the electrical sheet and on the wall elevation the
    drop goes down, the line with its groups and points is the card of its lane in the viewer
    (lane_key) and its row in the side panel."""
    arrow = "↓" if end.kind == "drop" else ""
    nums = ranges(list(end.numbers)) if end.numbers else ""
    names = ", ".join(end.groups)
    if not nums:
        return names
    return f"{arrow}{nums} · {names}" if groups else f"{arrow}{nums}"


def _place(
    s: str,
    c: Vec,
    half: float,
    taken: list[Box],
    pen: Pen,
    lines: BaseGeometry,
    frame: Box | None = None,
) -> bool:
    """A label next to a symbol: right, left, above, below, then diagonally; then a step farther
    out (the fixing marks by the line end, 2026-12-22); then farther still with a thin leader to
    the symbol. The first place free of taken and off the lines (cables, room outline), else the
    free one crossing the least of the lines; nowhere free — no label (2026-12-22: never over
    another label or mark). A place out of the frame (the room with its walls on the sheet) does
    not count. Returns whether it is drawn."""
    tw, th = text_width(s, LABEL_MM), LABEL_MM
    options: list[tuple[Box, bool]] = []
    for gap in END_GAPS:
        far = gap > END_GAPS[1]
        g = half + gap
        options += [
            ((c.x + g, c.y - th / 2, c.x + g + tw, c.y + th / 2), far),
            ((c.x - g - tw, c.y - th / 2, c.x - g, c.y + th / 2), far),
            ((c.x - tw / 2, c.y + g, c.x + tw / 2, c.y + g + th), far),
            ((c.x - tw / 2, c.y - g - th, c.x + tw / 2, c.y - g), far),
        ]
        d = g * DIAGONAL
        options += [
            ((c.x + d, c.y + d, c.x + d + tw, c.y + d + th), far),
            ((c.x - d - tw, c.y + d, c.x - d, c.y + d + th), far),
            ((c.x + d, c.y - d - th, c.x + d + tw, c.y - d), far),
            ((c.x - d - tw, c.y - d - th, c.x - d, c.y - d), far),
        ]
    if frame is not None:
        options = [o for o in options if _within(o[0], frame)]
    found = next((o for o in options if _free(o[0], taken, lines)), None)
    if found is None:
        # Free of taken but on the lines: where it crosses the least of them, the nearest first
        free = [o for o in options if _free(o[0], taken, lines, strict=False)]
        if not free:
            return False
        found = min(free, key=lambda o: lines.intersection(shape_box(*o[0])).length)
    box, far = found
    taken.append(box)
    if far:
        _leader(pen, c, half, box)
    pen.label(s, Vec(box[0], (box[1] + box[3]) / 2), color=WIRE_INK)
    return True


def _leader(pen: Pen, c: Vec, half: float, box: Box) -> None:
    """A thin leader from the symbol's edge to the nearest point of its label."""
    near = Vec(min(max(c.x, box[0]), box[2]), min(max(c.y, box[1]), box[3]))
    d = near - c
    n = d.length()
    if n <= half:
        return
    pen.line(c + d * (half / n), near, LW_THIN, LIGHT)


def _free(box: Box, taken: Sequence[Box], lines: BaseGeometry | None, strict: bool = True) -> bool:
    """Free of every taken box and, if strict, of the lines."""
    if any(_hit(box, t) for t in taken):
        return False
    return not (strict and lines is not None and lines.intersects(shape_box(*box)))


def _within(a: Box, b: Box) -> bool:
    return b[0] <= a[0] and b[1] <= a[1] and a[2] <= b[2] and a[3] <= b[3]


def _grown(b: Box, by: float) -> Box:
    return (b[0] - by, b[1] - by, b[2] + by, b[3] + by)


def _hit(a: Box, b: Box) -> bool:
    return a[0] < b[2] and b[0] < a[2] and a[1] < b[3] and b[1] < a[3]


def _corners(b: Box) -> list[Vec]:
    x0, y0, x1, y1 = b
    return [Vec(x0, y0), Vec(x1, y0), Vec(x1, y1), Vec(x0, y1)]


def _parts(geom: object) -> list[LineString]:
    if isinstance(geom, LineString):
        return [geom] if not geom.is_empty else []
    parts = getattr(geom, "geoms", ())
    return [g for p in parts for g in _parts(p)]
