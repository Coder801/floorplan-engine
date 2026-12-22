"""Ceiling of a room on the "Elevations" sheets (decision 2026-11-12): one more plane next to the
room's walls, seen from above as on the plan, at the set's scale (electrical/ceilings.py:
ceiling_views; a floor route plane is drawn the same way).

The room: the inner outline thick, its walls light, wall codes outside, as on the elevations. The
lines of the plane: each on its own lane of the bundle (drawing/wiring.lay_out, as on the wiring
sheet), in the wiring ink (layers.WIRE_INK, 2026-12-10), cut by the room with its walls (a passage
through a wall shows up to the neighbour). Fixings (decision 2026-12-22, drawing/ceiling_rows.py):
the rows of electrical/fixing_layout.py — the axis dashed, a pad a filled square, a conduit clip a
ring, "×2" where the number side by side changes, the row number "Р3"; a wall drop a triangle at
the wall; the binding of the rows in a table beside the view (ceiling_rows.rows_table), not on
the drawing. A turn is drawn round with the radius the cable takes
(drawing/mounting.lane_turns; the lanes of a bundle concentric), signed at a bundle turn with the
radii of the inner and the outer line, "R130–160", at a single line's turn with its radius, "R115",
where there is room for it. Boxes "К3". Line ends: a ring with a dot is a drop down a wall (its
cable is on that wall's elevation), a ring with a cross a point on the ceiling, a square the panel;
the point numbers of the electrical sheet and the group beside. Below: offsets from the left wall,
on the right: from the bottom wall (ordinate dimensions as on the elevations), a dashed leader from
every dimensioned spot to its value; a value with its leaders and spots is its own object,
"dim:<room>.ceiling.x1450": hovering it in the viewer lights what it measures.

The whole view is the object "elevation:<room>.ceiling" (".floor" for a floor plane): the viewer
pages it with the walls; a row, a spot and a wall drop are objects of their own, "frow:…",
"fix:…", "clamp:…", as the cable lanes and the boxes. Cables, fixings and boxes are on their own
layers.
"""

from __future__ import annotations

from collections import defaultdict
from collections.abc import Callable, Mapping, Sequence

from ezdxf.colors import RGB
from ezdxf.entities.dxfgfx import DXFGraphic
from ezdxf.entities.lwpolyline import LWPolyline
from ezdxf.enums import TextEntityAlignment
from ezdxf.layouts.layout import Paperspace
from shapely.geometry import LineString, Point, Polygon
from shapely.ops import unary_union

from floorplan_engine.drawing.ceiling_rows import draw_labels, draw_marks
from floorplan_engine.drawing.elevations import (
    BOX,
    DARK,
    GREY,
    HEAD,
    JOG,
    LIGHT,
    LW_THIN,
    LW_WALL,
    ORD_GAP,
    SIDE_GAP,
    SIDE_H,
    TICK,
    TITLE_H,
    ElevationPanel,
    spread,
)
from floorplan_engine.drawing.ids import set_object_id, tagged
from floorplan_engine.drawing.layers import (
    BOX_TEXT_MM,
    E_ELEV,
    M_FIX,
    MIN_TEXT_MM,
    W_BOX,
    WIRE_INK,
    add_text,
    text_width,
)
from floorplan_engine.drawing.mounting import Turns, bend_label, rounded
from floorplan_engine.drawing.wire_style import LW_BOX, WireLook
from floorplan_engine.electrical.boxes import BOX_SIZE_MM
from floorplan_engine.electrical.ceilings import (
    CeilingEnd,
    CeilingView,
    box_key,
    dimension_key,
    dimension_spots,
    lane_key,
    view_offsets,
)
from floorplan_engine.electrical.fixing_layout import FixingRow, WallDrop
from floorplan_engine.electrical.mounting import text
from floorplan_engine.electrical.point_numbers import ranges
from floorplan_engine.electrical.wiring_model import Wiring
from floorplan_engine.model.geometry import Vec
from floorplan_engine.model.texts import Language

# Labels at the smallest printable height (GOST 2.304, printing.py checks it): the thin cables of
# a bundle need room
LABEL_MM = MIN_TEXT_MM
CODE_GAP = 1.2  # from the outer face of a wall to its code, sheet mm
CODE_PAD = CODE_GAP + 2 * LABEL_MM  # room around the walls for the codes, sheet mm
DASH, DASH_GAP = 0.8, 0.6  # dashed leaders to the scales, sheet mm (as on the elevations)
END_R = 0.7  # line end marker radius, sheet mm
SOLID = "Continuous"  # whatever the layer: the cable layers are dashed in the screed
DEFAULT_LOOK = WireLook(SOLID, 25)  # a line without a look of its own
LW_OUTLINE = 70  # the room's inner outline: thicker than the cables
BEND_GAP = 2.0  # from the corner to the radius label, sheet mm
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
) -> ElevationPanel:
    """The view of one plane of one room at 1:scale; paths are the line lanes (lay_out), turns
    their radii and fillets (lane_turns), cable_layers the layer of each line (wiring.cable_layer),
    looks its weight and pattern as on the wiring sheet (wire_style.run_looks), all of the whole
    wiring; rows and drops the fixing rows of this view and the wall drops it marks
    (fixing_layout: RoughIn.room_rows, RoughIn.view_drops); draw is from the block's top-left
    corner."""
    xs, ys = view_offsets(view, wiring)
    x0, y0, x1, y1 = view.clip.bounds
    w, h = (x1 - x0) / scale, (y1 - y0) / scale
    width = max(
        w + 2 * CODE_PAD + _ord_width(ys) + JOG,
        text_width(_title(view, scale, language), TITLE_H),
        text_width(_side(view, language), SIDE_H),
    )
    height = HEAD + CODE_PAD + h + CODE_PAD + _ord_width(xs) + JOG

    def draw(psp: Paperspace, top_left: Vec) -> None:
        origin = Vec(top_left.x + CODE_PAD, top_left.y - HEAD - CODE_PAD - h)
        with tagged(psp, "elevation", f"{view.room}.{view.plane}"):
            lanes = _draw(
                psp, view, wiring, paths, turns, cable_layers, looks, rows, drops, scale,
                language, top_left, origin,
            )  # fmt: skip
        # Each line's lanes are an object of their own (lane_key): its row in the side panel
        # lights it, the viewer pages it with the view (walls.ownerOf); so is each box with its
        # label (box_key): a click shows its hint with the box scheme; and each fixing row, spot
        # and wall drop (fixing_layout keys): hovering one shows its binding
        for entity, key in lanes:
            set_object_id(entity, *key.split(":", 1))
        _draw_dims(psp, view, wiring, scale, origin, (xs, ys))

    return ElevationPanel(width, height, draw)


def _title(view: CeilingView, scale: float, language: Language) -> str:
    size = view.size
    return text(
        "view_title",
        language,
        room=view.room_name,
        plane=text(f"plane_{view.plane}", language),
        w=f"{size.x:.0f}",
        h=f"{size.y:.0f}",
        scale=f"{scale:g}",
    )


def _side(view: CeilingView, language: Language) -> str:
    if view.left is not None and view.bottom is not None:
        return text("view_side", language, left=view.left, bottom=view.bottom)
    return text("view_side_corner", language)


def _ord_width(values: Sequence[float]) -> float:
    longest = max((text_width(f"{v:.0f}", LABEL_MM) for v in values), default=0.0)
    return TICK + JOG + 0.5 + longest


class _Pen:
    """Drawing on the sheet in model mm of the plan, on the current layer."""

    def __init__(self, psp: Paperspace, origin: Vec, x0: float, y0: float, scale: float) -> None:
        self.psp, self.origin, self.x0, self.y0, self.scale = psp, origin, x0, y0, scale
        self.layer = E_ELEV.name

    def at(self, p: Vec) -> Vec:
        o, k = self.origin, 1 / self.scale
        return Vec(o.x + (p.x - self.x0) * k, o.y + (p.y - self.y0) * k)

    def line(self, a: Vec, b: Vec, lw: int = LW_THIN, color: int = DARK) -> None:
        attribs = {"layer": self.layer, "lineweight": lw, "true_color": color, "linetype": SOLID}
        self.psp.add_line(a.as_tuple(), b.as_tuple(), dxfattribs=attribs)

    def poly(
        self,
        pts: Sequence[Vec],
        lw: int,
        color: int,
        close: bool = False,
        linetype: str = SOLID,
    ) -> LWPolyline:
        # Solid whatever the layer, but a cable: it is drawn as on the wiring sheet (2026-12-10)
        return self.psp.add_lwpolyline(
            [p.as_tuple() for p in pts],
            close=close,
            dxfattribs={
                "layer": self.layer,
                "lineweight": lw,
                "true_color": color,
                "linetype": linetype,
            },
        )

    def circle(self, c: Vec, r: float, color: int, lw: int = LW_WALL) -> None:
        attribs = {"layer": self.layer, "lineweight": lw, "true_color": color, "linetype": SOLID}
        self.psp.add_circle(c.as_tuple(), r, dxfattribs=attribs)

    def label(
        self,
        s: str,
        p: Vec,
        hgt: float = LABEL_MM,
        angle: float = 0.0,
        align: TextEntityAlignment = TextEntityAlignment.MIDDLE_LEFT,
        color: int = DARK,
    ) -> None:
        size = max(hgt, MIN_TEXT_MM)
        add_text(self.psp, s, p, size, self.layer, angle, align, color=color, scale=1.0)


def _draw(
    psp: Paperspace,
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
    top_left: Vec,
    origin: Vec,
) -> list[tuple[DXFGraphic, str]]:
    """Draw the view; returns the primitives with objects of their own: the cable lanes
    (lane_key), the boxes with their labels (box_key), the fixing rows, spots and wall drops."""
    bx0, by0, _, _ = view.clip.bounds
    pen = _Pen(psp, origin, bx0, by0, scale)
    at = pen.at
    inner = Polygon([v.as_tuple() for v in view.outline]).buffer(0)
    taken: list[Box] = []

    pen.label(_title(view, scale, language), Vec(top_left.x, top_left.y - TITLE_H / 2), TITLE_H)
    side_at = Vec(top_left.x, top_left.y - TITLE_H - SIDE_GAP - SIDE_H / 2)
    pen.label(_side(view, language), side_at, SIDE_H)
    # The room: walls light, the inner outline thick, wall codes outside
    pen.poly([at(Vec(x, y)) for x, y in view.clip.exterior.coords], LW_THIN, LIGHT, close=True)
    pen.poly([at(v) for v in view.outline], LW_OUTLINE, DARK, close=True)
    for wall in view.walls:
        mid = (wall.start + wall.end) * 0.5
        spot = at(mid + wall.outward * wall.thickness) + wall.outward * (CODE_GAP + LABEL_MM / 2)
        pen.label(wall.code, spot, align=TextEntityAlignment.MIDDLE_CENTER, color=GREY)
        # The labels by the walls keep off the codes (2026-12-22: an end label pushed off the
        # fixing marks went over them)
        tw, th = text_width(wall.code, LABEL_MM) / 2, max(LABEL_MM, MIN_TEXT_MM) / 2
        taken.append((spot.x - tw, spot.y - th, spot.x + tw, spot.y + th))

    # Lines on their lanes, turns round, cut by the room with its walls
    index = {r.id: k for k, r in enumerate(wiring.runs)}
    fillets: dict[int, dict[int, float]] = defaultdict(dict)
    for (k, i), r in turns.fillets.items():
        fillets[k][i] = r
    lanes: list[tuple[DXFGraphic, str]] = []
    wires: list[LineString] = []  # the cables on the sheet: the fixing labels keep off them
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

    # The fixing rows: the axes and the marks under the boxes (a box square is larger than the
    # box, a spot by it hides under the white square) and before the end labels and the turn
    # radii, which keep off the marks; the row numbers and "×2" last, off everything signed
    lanes += draw_marks(psp, at, rows, drops, M_FIX.name, taken)

    pen.layer = W_BOX.name
    for b in view.boxes:
        c = at(b.at)
        half = BOX_SIZE_MM / 2  # one square for every size, as on the wiring sheet (2026-11-17)
        rect = (c.x - half, c.y - half, c.x + half, c.y + half)
        start = len(psp)
        # White over the lines, with the label inside, as on the wiring sheet (2026-11-18)
        back = psp.add_hatch(dxfattribs={"layer": pen.layer, "true_color": 0xFFFFFF})
        back.set_solid_fill(rgb=RGB(255, 255, 255))
        back.paths.add_polyline_path([p.as_tuple() for p in _corners(rect)], is_closed=True)
        pen.poly(_corners(rect), LW_BOX, BOX, close=True)
        centred = TextEntityAlignment.MIDDLE_CENTER
        add_text(psp, b.label, c, BOX_TEXT_MM, pen.layer, align=centred, color=BOX, scale=1.0)
        taken.append(rect)
        lanes += [(psp[k], box_key(view, b.id)) for k in range(start, len(psp))]

    for end in view.ends:
        first = end.runs[0] if end.runs else ""
        pen.layer = W_BOX.name if end.kind == "board" else cable_layers.get(first, E_ELEV.name)
        _draw_end(pen, end, at(end.at), taken)

    # Turn radii inside the turn: a bundle's always; a single line's where there is room and the
    # same radius is not signed close by
    pen.layer = M_FIX.name
    signed: list[tuple[Vec, str]] = []
    for bend in sorted(turns.bends, key=lambda b: -len(b.radii)):
        if not inner.contains(Point(bend.at.x, bend.at.y)):
            continue
        s = bend_label(bend)
        tw, th = text_width(s, LABEL_MM), max(LABEL_MM, MIN_TEXT_MM)
        c = at(bend.at) + bend.inside * (BEND_GAP + tw / 2)
        box = (c.x - tw / 2, c.y - th / 2, c.x + tw / 2, c.y + th / 2)
        if len(bend.radii) == 1 and (
            any(_hit(box, t) for t in taken)
            or any(s == t and (c - p).length() < SAME_RADIUS_MM for p, t in signed)
        ):
            continue
        taken.append(box)
        signed.append((c, s))
        pen.label(s, c, align=TextEntityAlignment.MIDDLE_CENTER)
    lines = unary_union(wires) if wires else None
    lanes += draw_labels(psp, at, rows, M_FIX.name, taken, lines)
    return lanes


SPOT_R = 0.35  # a dimensioned spot on its leader, sheet mm


def _draw_dims(
    psp: Paperspace,
    view: CeilingView,
    wiring: Wiring,
    scale: float,
    origin: Vec,
    offsets: tuple[list[float], list[float]],
) -> None:
    """The scales: offsets from the left wall below the view, from the bottom wall on the right;
    from every dimensioned spot a dashed leader to its value. A value with its leaders and spots
    is one object (dimension_key): hovering it in the viewer lights what it measures."""
    bx0, by0, bx1, _ = view.clip.bounds
    pen = _Pen(psp, origin, bx0, by0, scale)
    at = pen.at
    base_x = origin.y - CODE_PAD
    base_y = origin.x + (bx1 - bx0) / scale + CODE_PAD
    lows, rights = dimension_spots(view, wiring)
    o = at(view.origin)
    th = max(LABEL_MM, MIN_TEXT_MM)
    xs, ys = offsets
    wanted = [o.x + v / scale for v in xs]
    places = spread(wanted, th + ORD_GAP, o.x - th, o.x + view.size.x / scale + th)
    for v, want, place in zip(xs, wanted, places, strict=True):
        with tagged(psp, *dimension_key(view, "x", v).split(":", 1)):
            for p in lows.get(v, ()):
                a = at(p)
                _dashed(pen, Vec(a.x, a.y - SPOT_R), Vec(a.x, base_x))
                pen.circle(a, SPOT_R, GREY, LW_THIN)
            pen.line(Vec(want, base_x), Vec(want, base_x - TICK))
            pen.line(Vec(want, base_x - TICK), Vec(place, base_x - TICK - JOG))
            pen.label(
                f"{v:.0f}",
                Vec(place, base_x - TICK - JOG - 0.5),
                angle=90.0,
                align=TextEntityAlignment.MIDDLE_RIGHT,
            )
    wanted = [o.y + v / scale for v in ys]
    places = spread(wanted, th + ORD_GAP, o.y - th, o.y + view.size.y / scale + th)
    for v, want, place in zip(ys, wanted, places, strict=True):
        with tagged(psp, *dimension_key(view, "y", v).split(":", 1)):
            for p in rights.get(v, ()):
                a = at(p)
                _dashed(pen, Vec(a.x + SPOT_R, a.y), Vec(base_y, a.y))
                pen.circle(a, SPOT_R, GREY, LW_THIN)
            pen.line(Vec(base_y, want), Vec(base_y + TICK, want))
            pen.line(Vec(base_y + TICK, want), Vec(base_y + TICK + JOG, place))
            pen.label(f"{v:.0f}", Vec(base_y + TICK + JOG + 0.5, place))


def _dashed(pen: _Pen, a: Vec, b: Vec) -> None:
    """Dashes as separate segments, so the line looks the same in DXF, PNG and the viewer."""
    length = (b - a).length()
    if length < 1e-6:
        return
    step = (b - a) * (1 / length)
    t = 0.0
    while t < length:
        pen.line(a + step * t, a + step * min(t + DASH, length), LW_THIN, LIGHT)
        t += DASH + DASH_GAP


def _draw_end(pen: _Pen, end: CeilingEnd, c: Vec, taken: list[Box]) -> None:
    """A drop: a ring with a dot (the cable goes down); a ceiling point: a ring with a cross;
    the panel: a square. The label is the point numbers and the groups."""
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
    arrow = "↓" if end.kind == "drop" else ""
    nums = ranges(list(end.numbers)) if end.numbers else ""
    groups = ", ".join(end.groups)
    _place(f"{arrow}{nums} · {groups}" if nums else groups, c, r, taken, pen.label, WIRE_INK)
    taken.append((c.x - r, c.y - r, c.x + r, c.y + r))


def _place(
    s: str, c: Vec, half: float, taken: list[Box], label: Callable[..., None], color: int
) -> None:
    """A label next to a symbol: right, left, above or below, wherever is free; then a step
    farther out (the fixing marks by the line end, 2026-12-22); else where it covers the least."""
    tw, th = text_width(s, LABEL_MM), max(LABEL_MM, MIN_TEXT_MM)
    options: list[Box] = []
    for gap in (0.5, 1.8):
        options += [
            (c.x + half + gap, c.y - th / 2, c.x + half + gap + tw, c.y + th / 2),
            (c.x - half - gap - tw, c.y - th / 2, c.x - half - gap, c.y + th / 2),
            (c.x - tw / 2, c.y + half + gap, c.x + tw / 2, c.y + half + gap + th),
            (c.x - tw / 2, c.y - half - gap - th, c.x + tw / 2, c.y - half - gap),
        ]
    free = next((b for b in options if not any(_hit(b, t) for t in taken)), None)
    choice = free if free is not None else min(options, key=lambda b: _covered(b, taken))
    taken.append(choice)
    label(s, Vec(choice[0], (choice[1] + choice[3]) / 2), color=color)


def _covered(b: Box, taken: Sequence[Box]) -> float:
    """How much of taken the box covers, sheet mm²."""
    out = 0.0
    for t in taken:
        w, h = min(b[2], t[2]) - max(b[0], t[0]), min(b[3], t[3]) - max(b[1], t[1])
        out += w * h if w > 0 and h > 0 else 0.0
    return out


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
