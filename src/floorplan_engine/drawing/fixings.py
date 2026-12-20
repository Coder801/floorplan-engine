"""The rough-in sheets "Разметка: <помещение>" (decisions 2026-12-20): one sheet per room, the
room large, so the installer carries one page, marks out and shoots the junction boxes and every
fixing by it, then pulls cable.

What and where is electrical/fixing_layout.py; here is how one room is drawn on its sheet, seen
from above as on the plan, at the largest scale that fits the sheet (`fitting_plate`, 1:10 …
1:50), straight on the sheet (paperspace) like the ceiling views (drawing/ceilings.py):

- the room: its walls light, the inner outline thick, the openings (a door with its swing, a
  window), the wall codes outside the walls;
- the junction boxes "К3" (white squares, as on the wiring sheet) and the panel;
- a row of fixings: its axis a thin dashed line, each spot a mark — a filled square for a pad (a
  stack of flat cables), a ring for a conduit clip; "×2" by a spot where the number of pads
  (clips) side by side changes along the row;
- the row binding, every row (2026-12-20): "Р3: Y 1450 от 1.B · X 300 от 1.A · шаг 500 · ×8"
  along the row on a free side; where the row has no room for it, in the nearest free spot of
  the room with a thin leader to the row; only for want of any free spot over something (the
  plate reports it, `RoomPlate.crowded`);
- a drop along a wall: a filled triangle at the wall with the number of its fixings, in conduit
  with the clip Ø, "6 · Ø20"; the heights are on the wall elevation.

Objects (ids.py): a row "frow:<room>.<plane>.Р3" (axis and binding), each spot
"fix:<room>.<plane>.Р3.2", each drop "clamp:<room>.<wall>.<x>", the boxes "box:<id>", the panel
"board:board", the room "room:<id>"; the viewer shows their cards (epd/fixing_cards.py).
"""

from __future__ import annotations

import math
from collections.abc import Callable, Mapping, Sequence
from dataclasses import dataclass, replace

from ezdxf.colors import RGB, int2rgb
from ezdxf.enums import TextEntityAlignment
from ezdxf.layouts.base import BaseLayout
from ezdxf.layouts.layout import Paperspace
from shapely.geometry import LineString, Point, Polygon, box
from shapely.geometry.base import BaseGeometry

from floorplan_engine.drawing.elevations import DARK, GREY, LIGHT, SIDE_GAP, TITLE_GAP, TITLE_H
from floorplan_engine.drawing.ids import tagged
from floorplan_engine.drawing.layers import (
    A_DOOR,
    A_WIND,
    BOX_TEXT_MM,
    E_BOARD,
    E_ELEV,
    R_CUT,
    R_FIX,
    R_MARK,
    R_ROW,
    TEXT_ROOM_MM,
    TEXT_SMALL_MM,
    W_BOX,
    WIRE_INK,
    add_text,
    text_width,
)
from floorplan_engine.drawing.openings import door_arc, opening_gap
from floorplan_engine.drawing.sample_legend import (
    LEGEND_SAMPLE_MM,
    LegendDraw,
    LegendRow,
    legend_variants,
)
from floorplan_engine.drawing.wire_style import LW_BOX, SYMBOL_GREY
from floorplan_engine.electrical.boxes import BOX_SIZE_MM
from floorplan_engine.electrical.ceilings import CeilingView
from floorplan_engine.electrical.fixing_layout import FixingRow, RoughIn, SpotMark, WallDrop
from floorplan_engine.electrical.fixing_parts import RoomPart, room_parts, whole
from floorplan_engine.electrical.mounting import text
from floorplan_engine.electrical.mounting_fixings import CLIP
from floorplan_engine.model.geometry import Contour, Vec, room_geometries
from floorplan_engine.model.schema import OpeningType, Plan
from floorplan_engine.model.texts import Language, tr

LABEL_MM = TEXT_ROOM_MM  # a row binding: one GOST size above the small labels
SMALL_MM = TEXT_SMALL_MM  # "×2", the drops, the wall codes
SIDE_MM = TEXT_SMALL_MM
HEAD = TITLE_H + SIDE_GAP + SIDE_MM + TITLE_GAP  # the heading above the room
CODE_GAP = 1.2  # from the outer face of a wall to its code, sheet mm
CODE_PAD = CODE_GAP + 2 * SMALL_MM  # room around the walls for the codes
PAD_MM = 1.6  # side of a pad mark, sheet mm
CLIP_R_MM = 0.9  # radius of a clip mark
DROP_MM = 2.2  # side of a wall drop triangle
GAP_MM = 0.8  # from a mark or an axis to its label
BOARD_MM = 3.0  # the panel square
LW_MARK = 25
LW_ROW = 13
LW_OUTLINE = 70
LW_THIN = 13
LW_LEADER = 13
ROOM_INSET = 0.6  # labels keep this far inside the room's inner outline, sheet mm
# Scales of a room sheet, largest first (GOST 2.302): the room as large as the sheet allows
SCALES = (5.0, 10.0, 15.0, 20.0, 25.0, 50.0)
# A room that does not fit its sheet at 1:10 goes in fragments, at most MAX_PARTS (room_split)
SPLIT_SCALES = (10.0, 15.0, 20.0, 25.0)
MAX_PARTS = 3
INTO_MM = 100.0  # model mm into the room from a drop: the side of the wall it is drawn on
LW_CUT = 50  # the cut line of a fragment
MARGIN_MM = 60.0  # free sheet around the room, where it fits: bindings on leaders
LEADER_STEP = 4.0  # the search rings for a binding with a leader, sheet mm
LEADER_RINGS = 60
SHORT_RINGS = 12  # first a leader no longer than this many rings, off the other rows' axes
LEADER_ANGLES = 24

Op = Callable[[Paperspace, Vec], None]  # draws with the plate's top-left corner


@dataclass(frozen=True)
class OpeningShape:
    """An opening on the plan, model mm: the gap in the wall body and a door's leaf with its swing
    (None for a window or a passage)."""

    id: str
    kind: OpeningType
    gap: Polygon
    swing: LineString | None


@dataclass(frozen=True)
class RoomPlate:
    """One room drawn for its sheet at 1:scale: size in sheet mm, draw from the top-left corner;
    led: the rows whose binding stands off the row on a leader; crowded: the labels put over
    something for want of a free spot (object keys)."""

    room: str
    width: float
    height: float
    scale: float
    draw: Op
    led: tuple[str, ...]
    crowded: tuple[str, ...]


def opening_shapes(plan: Plan, contours: dict[str, Contour]) -> list[OpeningShape]:
    """Every opening of the plan: a room sheet draws those in its walls (a door between two rooms
    is described in one of them)."""
    out: list[OpeningShape] = []
    for g in room_geometries(plan, contours):
        for op in g.room.openings:
            swing = door_arc(g, op) if op.type is OpeningType.DOOR else None
            out.append(OpeningShape(op.id, op.type, opening_gap(g, op), swing))
    return out


def plate_size(
    view: CeilingView, scale: float, language: Language, part: RoomPart | None = None
) -> tuple[float, float]:
    """The plate of a room (or of its part) at 1:scale: the room with its walls, the codes
    around, the heading."""
    x0, y0, x1, y1 = (part.clip if part is not None else view.clip).bounds
    title = _title(view, scale, language, part)
    width = max((x1 - x0) / scale + 2 * CODE_PAD, text_width(title, TITLE_H))
    return width, HEAD + 2 * CODE_PAD + (y1 - y0) / scale


def room_split(
    view: CeilingView, language: Language, width: float, height: float
) -> list[RoomPart]:
    """The room in parts that each fit width × height, sheet mm (decision 2026-12-20: a room too
    large for its sheet at 1:10 goes in fragments, fixing_parts.room_parts). At most MAX_PARTS:
    a room that would need more at 1:10 (a small sheet) is tried at 1:15, 1:20, 1:25; failing
    all, the room stays whole at the scale that fits."""
    # The clip of a part fits if its plate at the scale does (the heading is about as wide)
    extra_w, extra_h = 2 * CODE_PAD, HEAD + 2 * CODE_PAD
    for scale in SPLIT_SCALES:

        def fits(w: float, h: float, scale: float = scale) -> bool:
            return w / scale + extra_w <= width and h / scale + extra_h <= height

        parts = room_parts(view, fits, MAX_PARTS)
        if parts is not None:
            return parts
    return [whole(view)]


def fitting_plate(
    rough: RoughIn,
    room: str,
    openings: Sequence[OpeningShape],
    language: Language,
    width: float,
    height: float,
    part: RoomPart | None = None,
    sheets: Mapping[int, int] | None = None,
) -> RoomPlate | None:
    """The room (or its part) at the largest scale whose plate fits width × height, sheet mm
    (SCALES); None if none does. sheets: the sheet number of each part, for the match lines
    (filled before the sheets are drawn)."""
    view = rough.views[room]
    scale = fitting_scale(view, language, width, height, part)
    if scale is None:
        return None
    w, h = plate_size(view, scale, language, part)
    margin = max(0.0, min(MARGIN_MM, (width - w) / 2, (height - h) / 2))
    return room_plate(rough, room, openings, language, scale, margin, part, sheets)


def fitting_scale(
    view: CeilingView,
    language: Language,
    width: float,
    height: float,
    part: RoomPart | None = None,
) -> float | None:
    """The largest scale (SCALES) at which the room's (part's) plate fits width × height."""
    for scale in SCALES:
        w, h = plate_size(view, scale, language, part)
        if w <= width and h <= height:
            return scale
    return None


class _Plate:
    """Drawing operations of one plate in sheet mm from its top-left corner, with the object each
    belongs to; the labels' areas taken so far."""

    def __init__(self, view: CeilingView, part: RoomPart, scale: float, margin: float) -> None:
        self.view, self.part, self.scale, self.margin = view, part, scale, margin
        x0, _, _, y1 = part.clip.bounds
        self.x0, self.y1 = x0, y1
        self.ops: list[tuple[str | None, Op]] = []
        self.key: str | None = None
        self.labels: list[Polygon] = []  # the areas of the labels placed so far

    def at(self, p: Vec) -> Vec:
        """Model mm → sheet mm from the top-left corner of the plate."""
        k = 1 / self.scale
        m = self.margin
        return Vec(m + CODE_PAD + (p.x - self.x0) * k, -HEAD - m - CODE_PAD - (self.y1 - p.y) * k)

    def add(self, op: Op) -> None:
        self.ops.append((self.key, op))

    def poly(
        self, pts: Sequence[Vec], layer: str, lw: int, color: int, close: bool = False
    ) -> None:
        attribs = {"layer": layer, "lineweight": lw, "true_color": color}
        local = [p.as_tuple() for p in pts]

        def op(psp: Paperspace, o: Vec) -> None:
            psp.add_lwpolyline(
                [(x + o.x, y + o.y) for x, y in local], close=close, dxfattribs=attribs
            )

        self.add(op)

    def line(self, a: Vec, b: Vec, layer: str, lw: int, color: int | None = None) -> None:
        attribs: dict[str, object] = {"layer": layer, "lineweight": lw}
        if color is not None:
            attribs["true_color"] = color

        def op(psp: Paperspace, o: Vec) -> None:
            psp.add_line((a + o).as_tuple(), (b + o).as_tuple(), dxfattribs=attribs)

        self.add(op)

    def circle(self, c: Vec, r: float, layer: str, color: int, lw: int = LW_MARK) -> None:
        attribs = {"layer": layer, "true_color": color, "lineweight": lw}

        def op(psp: Paperspace, o: Vec) -> None:
            psp.add_circle((c + o).as_tuple(), r, dxfattribs=attribs)

        self.add(op)

    def fill(self, pts: Sequence[Vec], layer: str, color: int) -> None:
        def op(psp: Paperspace, o: Vec) -> None:
            _fill(psp, [(p.x + o.x, p.y + o.y) for p in pts], layer, color)

        self.add(op)

    def text(
        self,
        s: str,
        c: Vec,
        size: float,
        color: int,
        angle: float = 0.0,
        align: TextEntityAlignment = TextEntityAlignment.MIDDLE_CENTER,
        layer: str = R_MARK.name,
    ) -> None:
        def op(psp: Paperspace, o: Vec) -> None:
            add_text(psp, s, c + o, size, layer, angle, align, color=color, scale=1.0)

        self.add(op)

    def draw(self, psp: Paperspace, top_left: Vec) -> None:
        for key, op in self.ops:
            if key is None:
                op(psp, top_left)
                continue
            with tagged(psp, *key.split(":", 1)):
                op(psp, top_left)


def room_plate(
    rough: RoughIn,
    room: str,
    openings: Sequence[OpeningShape],
    language: Language,
    scale: float,
    margin: float = 0.0,
    part: RoomPart | None = None,
    sheets: Mapping[int, int] | None = None,
) -> RoomPlate:
    """One room (or its part, fixing_parts.RoomPart) of the rough-in at 1:scale: the room, its
    boxes and panel, its rows with their bindings and its wall drops; margin: free sheet mm around
    the room for bindings on leaders; sheets: the sheet number of each part (match lines). A row
    on a part shows its spots there with its whole binding, from the room's own walls."""
    view = rough.views[room]
    part = part if part is not None else whole(view)
    plate = _Plate(view, part, scale, margin)
    at = plate.at
    rows = [r for r in (_on_part(row, part) for row in rough.room_rows(room)) if r is not None]
    full = {r.key: r for r in rough.room_rows(room)}
    # A drop belongs to the part its mark goes into: the side of the wall inside the room
    drops = [
        d for d in rough.room_drops(room) if part.holds((d.at + d.inward * INTO_MM).as_tuple())
    ]
    width, height = plate_size(view, scale, language, part)
    width, height = width + 2 * margin, height + 2 * margin
    room_inner = Polygon([v.as_tuple() for v in view.outline]).buffer(0)
    inner = _sheet(room_inner.intersection(part.area), at)
    inside = inner.buffer(-ROOM_INSET)
    # A binding on a leader may also stand outside the room, beyond its walls, on the plate
    walls = _sheet(part.clip, at)
    head = box(margin, -margin - HEAD, width - margin, -margin).buffer(GAP_MM * 2)
    beyond = box(0.0, -height, width, 0.0).difference(walls.buffer(CODE_PAD)).difference(head)
    around = inside.union(beyond)
    taken: list[BaseGeometry] = []  # what labels keep off

    _heading(plate, view, scale, language)
    _room(plate, view, openings, taken)
    _boxes(plate, view, taken)
    _cuts(plate, language, sheets, taken, inside)
    for row in rows:
        _draw_row(plate, row, taken)
    for d in drops:
        plate.key = d.key
        _draw_drop(plate, d, taken)
    plate.key = None

    crowded: list[str] = []
    for d in drops:
        plate.key = d.key
        tip = at(d.at) + d.inward * (DROP_MM * 1.0)
        if not _near(plate, d.mark, tip, d.inward, taken, inside):
            crowded.append(d.key)
    for row in rows:
        crowded += _count_labels(plate, row, taken, inside)
    # What labels keep off if they can: the other rows' axes
    axes = {
        row.key: [
            LineString([at(a).as_tuple(), at(b).as_tuple()]).buffer(0.3) for a, b in row.guide
        ]
        for row in rows
    }

    def others(row: FixingRow) -> list[BaseGeometry]:
        return [g for key, gs in axes.items() if key != row.key for g in gs]

    # Every row's binding: along the row (off the other rows' axes, then over them), else on a
    # leader in the nearest free spot of the room; the longest rows first
    left = sorted(rows, key=lambda r: (-len(r.spots), r.label))
    for strict in (True, False):
        rest = []
        for row in left:
            keep_off = [*taken, *others(row)] if strict else taken
            if not _bind_row(plate, row, full[row.key].binding(language), keep_off, inside, taken):
                rest.append(row)
        left = rest
    led: list[str] = []
    for row in left:
        s = full[row.key].binding(language)
        if (
            _lead_row(plate, row, s, [*taken, *others(row)], around, taken, rings=SHORT_RINGS)
            or _lead_row(plate, row, s, taken, around, taken)
            or _lead_row(plate, row, s, taken, around, taken, cross=True)
            or _lead_row(plate, row, s, list(plate.labels), around, taken, cross=True)
        ):
            led.append(row.key)
            continue
        _force_row(plate, row, s, taken)
        crowded.append(row.key)
    plate.key = None
    return RoomPlate(room, width, height, scale, plate.draw, tuple(led), tuple(crowded))


def _title(
    view: CeilingView, scale: float, language: Language, part: RoomPart | None = None
) -> str:
    size = view.size
    out = text(
        "rough_view",
        language,
        room=view.room_name,
        w=f"{size.x:.0f}",
        h=f"{size.y:.0f}",
        scale=f"{scale:g}",
    )
    if part is not None and part.count > 1:
        out += text("rough_part", language, i=part.index, n=part.count)
    return out


def _sheet(geom: BaseGeometry, at: Callable[[Vec], Vec]) -> BaseGeometry:
    """A model polygon (or several) on the sheet."""
    polys = [geom] if isinstance(geom, Polygon) else list(getattr(geom, "geoms", []))
    out: BaseGeometry = Polygon()
    for g in polys:
        if isinstance(g, Polygon) and not g.is_empty:
            ring = [at(Vec(x, y)).as_tuple() for x, y in g.exterior.coords]
            out = out.union(Polygon(ring).buffer(0))
    return out


def _on_part(row: FixingRow, part: RoomPart) -> FixingRow | None:
    """The row as far as it lies on the part: its spots there and its axis cut by the part; None
    if none of its spots is there."""
    spots = tuple(s for s in row.spots if part.holds(s.at.as_tuple()))
    if not spots:
        return None
    if part.count == 1:
        return row
    guide: list[tuple[Vec, Vec]] = []
    for a, b in row.guide:
        cut = LineString([a.as_tuple(), b.as_tuple()]).intersection(part.area)
        for piece in getattr(cut, "geoms", [cut]):
            if isinstance(piece, LineString) and piece.length > 1.0:
                (x0, y0), (x1, y1) = piece.coords[0], piece.coords[-1]
                guide.append((Vec(x0, y0), Vec(x1, y1)))
    return replace(row, spots=spots, guide=tuple(guide))


def _cuts(
    plate: _Plate,
    language: Language,
    sheets: Mapping[int, int] | None,
    taken: list[BaseGeometry],
    room: BaseGeometry,
) -> None:
    """The cut lines of a part, dash-dot and thick, each with its match-line mark along it on this
    part's side: "лінія розриву — продовження на арк. 6" (the sheet number is filled when the
    sheet is drawn, sheets)."""
    plate.key = None
    centre = plate.at(Vec(*plate.part.area.centroid.coords[0]))
    for line, other in plate.part.cuts:
        pts = [plate.at(Vec(x, y)) for x, y in line.coords]
        a, b = pts[0], pts[-1]
        plate.line(a, b, R_CUT.name, LW_CUT, DARK)
        along = (b - a) * (1 / max((b - a).length(), 1e-9))
        angle = _angle(along)
        if angle == 90.0:
            along = Vec(0.0, 1.0)
        side = Vec(-along.y, along.x)
        mid = (a + b) * 0.5
        if (centre - mid).dot(side) < 0:
            side = side * -1.0
        probe = text("rough_cut", language, sheet="00")
        c = mid + side * (GAP_MM + SMALL_MM)
        area = _rect(c, probe, SMALL_MM, angle)

        def note(
            psp: Paperspace, o: Vec, c: Vec = c, other: int = other, angle: float = angle
        ) -> None:
            sheet = (sheets or {}).get(other)
            s = text("rough_cut", language, sheet=sheet if sheet is not None else "—")
            add_text(psp, s, c + o, SMALL_MM, R_MARK.name, angle, color=DARK, scale=1.0)

        plate.add(note)
        taken.append(area)
        plate.labels.append(area)


def _heading(plate: _Plate, view: CeilingView, scale: float, language: Language) -> None:
    title = _title(view, scale, language, plate.part)
    if view.left is not None and view.bottom is not None:
        side = text("rough_side", language, left=view.left, bottom=view.bottom)
    else:
        side = text("rough_side_corner", language)
    left, m = TextEntityAlignment.MIDDLE_LEFT, plate.margin
    plate.text(title, Vec(m, -m - TITLE_H / 2), TITLE_H, DARK, align=left, layer=E_ELEV.name)
    side_at = Vec(m, -m - TITLE_H - SIDE_GAP - SIDE_MM / 2)
    plate.text(side, side_at, SIDE_MM, DARK, align=left, layer=E_ELEV.name)


def _room(
    plate: _Plate,
    view: CeilingView,
    openings: Sequence[OpeningShape],
    taken: list[BaseGeometry],
) -> None:
    """The walls light, the inner outline thick, the openings in the walls, the wall codes."""
    at = plate.at
    part = plate.part
    plate.key = f"room:{view.room}"
    plate.poly([at(Vec(x, y)) for x, y in part.clip.exterior.coords], E_ELEV.name, LW_THIN, LIGHT)
    outline = LineString([v.as_tuple() for v in (*view.outline, view.outline[0])])
    for piece in _pieces(outline.intersection(part.area) if part.count > 1 else outline):
        plate.poly([at(Vec(x, y)) for x, y in piece.coords], E_ELEV.name, LW_OUTLINE, DARK)
    for op in openings:
        if op.gap.intersection(part.clip).area < op.gap.area / 2:
            continue  # an opening of a neighbour's wall that only touches this room (part)
        plate.key = f"opening:{op.id}"
        ring = [at(Vec(x, y)) for x, y in op.gap.exterior.coords]
        plate.fill(ring, A_DOOR.name, 0xFFFFFF)
        layer = A_WIND.name if op.kind is OpeningType.WINDOW else A_DOOR.name
        plate.poly(ring, layer, LW_THIN, GREY)
        # A door's leaf and swing only where it opens into this room: off the plate otherwise
        if op.swing is not None and part.clip.contains(op.swing.interpolate(0.5, normalized=True)):
            pts = [at(Vec(x, y)) for x, y in op.swing.coords]
            plate.poly(pts, A_DOOR.name, LW_THIN, GREY)
            taken.append(LineString([p.as_tuple() for p in pts]).buffer(0.2))
    for wall in view.walls:
        seen = LineString([wall.start.as_tuple(), wall.end.as_tuple()]).intersection(part.area)
        if seen.length < 1.0:
            continue
        plate.key = f"wall:{wall.id}"
        (mx, my) = seen.interpolate(0.5, normalized=True).coords[0]
        mid = Vec(mx, my)
        spot = at(mid + wall.outward * wall.thickness) + wall.outward * (CODE_GAP + SMALL_MM / 2)
        plate.text(wall.code, spot, SMALL_MM, SYMBOL_GREY)
        area = _rect(spot, wall.code, SMALL_MM, 0.0)
        taken.append(area)
        plate.labels.append(area)
    plate.key = None


def _boxes(plate: _Plate, view: CeilingView, taken: list[BaseGeometry]) -> None:
    """The junction boxes, white squares with "К3" as on the wiring sheet, and the panel."""
    half = BOX_SIZE_MM / 2
    for b in view.boxes:
        if not plate.part.holds(b.at.as_tuple()):
            continue
        plate.key = f"box:{b.id}"
        c = plate.at(b.at)
        corners = [
            Vec(c.x - half, c.y - half),
            Vec(c.x + half, c.y - half),
            Vec(c.x + half, c.y + half),
            Vec(c.x - half, c.y + half),
        ]
        plate.fill(corners, W_BOX.name, 0xFFFFFF)
        plate.poly(corners, W_BOX.name, LW_BOX, WIRE_INK, close=True)
        plate.text(b.label, c, BOX_TEXT_MM, WIRE_INK, layer=W_BOX.name)
        taken.append(box(c.x - half, c.y - half, c.x + half, c.y + half).buffer(0.3))
    for end in view.ends:
        if end.kind != "board" or not plate.part.holds(end.at.as_tuple()):
            continue
        plate.key = "board:board"
        c, h = plate.at(end.at), BOARD_MM / 2
        corners = [
            Vec(c.x - h, c.y - h),
            Vec(c.x + h, c.y - h),
            Vec(c.x + h, c.y + h),
            Vec(c.x - h, c.y + h),
        ]
        plate.fill(corners, E_BOARD.name, SYMBOL_GREY)
        taken.append(box(c.x - h, c.y - h, c.x + h, c.y + h).buffer(0.3))
    plate.key = None


def _draw_row(plate: _Plate, row: FixingRow, taken: list[BaseGeometry]) -> None:
    """The axis (dashed) and the marks: a pad a filled square, a clip a ring."""
    plate.key = row.key
    for a, b in row.guide:
        plate.line(plate.at(a), plate.at(b), R_ROW.name, LW_ROW)
    for s in row.spots:
        plate.key = row.spot_key(s)
        c = plate.at(s.at)
        if _is_clip(s):
            plate.circle(c, CLIP_R_MM, R_FIX.name, WIRE_INK)
        else:
            h = PAD_MM / 2
            corners = [
                Vec(c.x - h, c.y - h),
                Vec(c.x + h, c.y - h),
                Vec(c.x + h, c.y + h),
                Vec(c.x - h, c.y + h),
            ]
            plate.fill(corners, R_FIX.name, WIRE_INK)
        taken.append(Point(c.x, c.y).buffer(PAD_MM * 0.9))
    plate.key = None


def _pieces(geom: BaseGeometry) -> list[LineString]:
    if isinstance(geom, LineString):
        return [] if geom.is_empty else [geom]
    return [g for part in getattr(geom, "geoms", []) for g in _pieces(part)]


def _is_clip(s: SpotMark) -> bool:
    return all(key.startswith(f"{CLIP}.") for key in s.keys)


def _draw_drop(plate: _Plate, d: WallDrop, taken: list[BaseGeometry]) -> None:
    """A filled triangle at the wall, its point on the wall face: the cable goes down there."""
    tip = plate.at(d.at)
    side = Vec(-d.inward.y, d.inward.x)
    base = tip + d.inward * DROP_MM
    corners = [tip, base + side * (DROP_MM / 2), base - side * (DROP_MM / 2)]
    plate.fill(corners, R_FIX.name, WIRE_INK)
    taken.append(Polygon([p.as_tuple() for p in corners]).buffer(0.3))


def _fill(
    layout: BaseLayout, corners: Sequence[tuple[float, float]], layer: str, color: int
) -> None:
    """A solid shape."""
    fill = layout.add_hatch(dxfattribs={"layer": layer, "true_color": color})
    fill.set_solid_fill(rgb=RGB(*int2rgb(color)))
    fill.paths.add_polyline_path(corners, is_closed=True)


def _rect(c: Vec, s: str, size: float, angle: float) -> Polygon:
    """The area of a label centred at c, sheet mm."""
    w, h = text_width(s, size), size * 1.35
    if abs(angle) % 180 > 45:
        w, h = h, w
    return box(c.x - w / 2, c.y - h / 2, c.x + w / 2, c.y + h / 2)


def _fits(area: Polygon, keep_off: Sequence[BaseGeometry], room: BaseGeometry) -> bool:
    return room.contains(area) and not any(area.intersects(t) for t in keep_off)


def _along(row: FixingRow) -> Vec:
    if row.axis == "h":
        return Vec(1.0, 0.0)
    if row.axis == "v":
        return Vec(0.0, 1.0)
    d = row.spots[-1].at - row.spots[0].at
    n = d.length()
    return d * (1 / n) if n > 0 else Vec(1.0, 0.0)


def _angle(along: Vec) -> float:
    """Text along the row: horizontal rows read left to right, vertical ones bottom to top."""
    return 0.0 if abs(along.x) >= abs(along.y) else 90.0


def _bind_row(
    plate: _Plate,
    row: FixingRow,
    s: str,
    keep_off: Sequence[BaseGeometry],
    room: BaseGeometry,
    taken: list[BaseGeometry],
) -> bool:
    """The binding along the row on a free side, up to three label heights off its axis: centred
    on the row, at either end, sliding along it, past either end. True if it found a spot."""
    along = _along(row)
    angle = _angle(along)
    if angle == 90.0:
        along = Vec(0.0, 1.0)
    across = Vec(-along.y, along.x)
    first, last = plate.at(row.spots[0].at), plate.at(row.spots[-1].at)
    mid = (first + last) * 0.5
    half = text_width(s, LABEL_MM) / 2
    span = (last - first).length()
    spots = [mid, first + along * half, last - along * half]
    spots += [first + along * (span * t) for t in (0.25, 0.75)]
    spots += [first - along * (half + GAP_MM * 2), last + along * (half + GAP_MM * 2)]
    off = GAP_MM + PAD_MM / 2 + LABEL_MM * 0.7
    for n in (1.0, 1.7, 2.6):
        for c0 in spots:
            for side in (1.0, -1.0):
                c = c0 + across * (off * n * side)
                area = _rect(c, s, LABEL_MM, angle)
                if _fits(area, keep_off, room):
                    plate.key = row.key
                    plate.text(s, c, LABEL_MM, WIRE_INK, angle)
                    plate.key = None
                    taken.append(area)
                    plate.labels.append(area)
                    return True
    return False


def _lead_row(
    plate: _Plate,
    row: FixingRow,
    s: str,
    keep_off: Sequence[BaseGeometry],
    room: BaseGeometry,
    taken: list[BaseGeometry],
    cross: bool = False,
    rings: int = LEADER_RINGS,
) -> bool:
    """The binding in the nearest free spot of the room or beyond its walls, horizontal, with a
    thin leader from its nearest edge to the nearest spot of the row: the leader crosses no label;
    with cross, the spot whose leader crosses the fewest labels, then the nearest."""
    marks = [plate.at(sp.at) for sp in row.spots]
    centre = (marks[0] + marks[-1]) * 0.5
    best: tuple[int, int, Vec, Vec, Vec, Polygon] | None = None
    for ring in range(1, rings + 1):
        r = ring * LEADER_STEP
        for k in range(LEADER_ANGLES):
            t = 2 * math.pi * k / LEADER_ANGLES
            c = centre + Vec(math.cos(t), math.sin(t)) * r
            area = _rect(c, s, LABEL_MM, 0.0)
            if not _fits(area, keep_off, room):
                continue
            target = min(marks, key=lambda m: Point(m.x, m.y).distance(area))
            edge = area.exterior.interpolate(area.exterior.project(Point(target.x, target.y)))
            start = Vec(edge.x, edge.y)
            stop = target + (start - target) * (PAD_MM / max((start - target).length(), 1e-9))
            leader = LineString([start.as_tuple(), stop.as_tuple()])
            hits = sum(1 for lb in plate.labels if leader.intersects(lb))
            if hits and not cross:
                continue
            if best is None or (hits, ring) < best[:2]:
                best = (hits, ring, c, start, stop, area)
            if hits == 0:
                break
        if best is not None and best[0] == 0:
            break
    if best is None:
        return False
    _, _, c, start, stop, area = best
    plate.key = row.key
    if (stop - start).length() > GAP_MM:  # right by the row: no leader needed
        plate.line(start, stop, R_MARK.name, LW_LEADER, WIRE_INK)
    plate.text(s, c, LABEL_MM, WIRE_INK)
    plate.key = None
    taken.append(area)
    plate.labels.append(area)
    return True


def _force_row(plate: _Plate, row: FixingRow, s: str, taken: list[BaseGeometry]) -> None:
    """No free spot anywhere: beside the first spot all the same."""
    along = _along(row)
    angle = _angle(along)
    across = Vec(-along.y, along.x) if angle == 0.0 else Vec(-1.0, 0.0)
    c = plate.at(row.spots[0].at) + across * (GAP_MM + LABEL_MM)
    plate.key = row.key
    plate.text(s, c, LABEL_MM, WIRE_INK, angle)
    plate.key = None
    taken.append(_rect(c, s, LABEL_MM, angle))
    plate.labels.append(_rect(c, s, LABEL_MM, angle))


def _count_labels(
    plate: _Plate, row: FixingRow, taken: list[BaseGeometry], room: BaseGeometry
) -> list[str]:
    """ "×2" by a spot where the number of pads (clips) side by side changes along the row."""
    along = _along(row)
    across = Vec(-along.y, along.x)
    before = 1
    crowded: list[str] = []
    for s in row.spots:
        if s.count > 1 and s.count != before:
            plate.key = row.spot_key(s)
            if not _near(plate, f"×{s.count}", plate.at(s.at), across, taken, room):
                crowded.append(row.spot_key(s))
        before = s.count
    plate.key = None
    return crowded


def _near(
    plate: _Plate,
    s: str,
    at: Vec,
    toward: Vec,
    taken: list[BaseGeometry],
    room: BaseGeometry,
) -> bool:
    """A short label next to a mark: toward, away, then to either side, wherever is free; else
    toward all the same (False)."""
    half = text_width(s, SMALL_MM) / 2 + GAP_MM + PAD_MM / 2
    side = Vec(-toward.y, toward.x)
    tries = [
        d * (half * n)
        for n in (1.0, 1.8, 2.6)
        for d in (toward, toward * -1.0, side, side * -1.0, (toward + side) * 0.7)
    ]
    for d in tries:
        area = _rect(at + d, s, SMALL_MM, 0.0)
        if _fits(area, taken, room):
            plate.text(s, at + d, SMALL_MM, WIRE_INK)
            taken.append(area)
            plate.labels.append(area)
            return True
    c = at + toward * half
    plate.text(s, c, SMALL_MM, WIRE_INK)
    taken.append(_rect(c, s, SMALL_MM, 0.0))
    plate.labels.append(_rect(c, s, SMALL_MM, 0.0))
    return False


def fixings_legend(language: Language) -> list[tuple[float, float, LegendDraw]]:
    """The legend of the sheet: a row axis, a pad, a clip, a wall drop, a box, drawn as on the
    sheet (sheet mm)."""
    mid_x = LEGEND_SAMPLE_MM / 2

    def square(psp: Paperspace, c: Vec, h: float, color: int) -> None:
        corners = [(c.x - h, c.y - h), (c.x + h, c.y - h), (c.x + h, c.y + h), (c.x - h, c.y + h)]
        _fill(psp, corners, R_FIX.name, color)

    def pad(psp: Paperspace, mid: Vec) -> None:
        square(psp, Vec(mid.x + mid_x, mid.y), PAD_MM / 2, WIRE_INK)

    def clip(psp: Paperspace, mid: Vec) -> None:
        attribs = {"layer": R_FIX.name, "true_color": WIRE_INK, "lineweight": LW_MARK}
        psp.add_circle((mid.x + mid_x, mid.y), CLIP_R_MM, dxfattribs=attribs)

    def drop(psp: Paperspace, mid: Vec) -> None:
        tip = Vec(mid.x + mid_x, mid.y - DROP_MM / 2)
        attribs = {"layer": R_FIX.name, "true_color": DARK, "lineweight": LW_OUTLINE}
        psp.add_line((tip.x - 3.0, tip.y), (tip.x + 3.0, tip.y), dxfattribs=attribs)
        corners = [
            (tip.x, tip.y),
            (tip.x - DROP_MM / 2, tip.y + DROP_MM),
            (tip.x + DROP_MM / 2, tip.y + DROP_MM),
        ]
        _fill(psp, corners, R_FIX.name, WIRE_INK)

    def row(psp: Paperspace, mid: Vec) -> None:
        attribs = {"layer": R_ROW.name, "lineweight": LW_ROW}
        psp.add_line(mid.as_tuple(), (mid.x + LEGEND_SAMPLE_MM, mid.y), dxfattribs=attribs)
        pad(psp, mid)

    def junction(psp: Paperspace, mid: Vec) -> None:
        h = BOX_SIZE_MM / 2
        c = Vec(mid.x + mid_x, mid.y)
        corners = [(c.x - h, c.y - h), (c.x + h, c.y - h), (c.x + h, c.y + h), (c.x - h, c.y + h)]
        attribs = {"layer": W_BOX.name, "true_color": WIRE_INK, "lineweight": LW_BOX}
        psp.add_lwpolyline(corners, close=True, dxfattribs=attribs)

    rows: list[LegendRow] = [
        (text("legend_row", language), row),
        (text("legend_pad", language), pad),
        (text("legend_clip", language), clip),
        (text("legend_drop", language), drop),
        (text("legend_box", language), junction),
    ]
    return legend_variants(tr("legend", language), rows)
