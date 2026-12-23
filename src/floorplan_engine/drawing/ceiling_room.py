"""The room and the scales of a ceiling view (drawing/ceilings.py, decision 2026-12-23): the
walls with their thickness in a light fill as on the plan, the doors with their leaf and swing and
the windows cut in them (of the room and of its neighbours where they cut its walls), and the
ordinate scales below and on the right with pale dashed leaders to what they measure, so the
scales do not argue with the cables. The pen draws on the sheet in model mm of the plan.
"""

from __future__ import annotations

import math
from collections.abc import Sequence

from ezdxf.colors import RGB
from ezdxf.entities.lwpolyline import LWPolyline
from ezdxf.enums import TextEntityAlignment
from ezdxf.layouts.layout import Paperspace
from shapely.geometry import LineString, Polygon
from shapely.geometry.base import BaseGeometry
from shapely.ops import unary_union

from floorplan_engine.drawing.ids import tagged
from floorplan_engine.drawing.layers import E_ELEV, MIN_TEXT_MM, add_text
from floorplan_engine.drawing.openings import door_leaf, opening_gap
from floorplan_engine.drawing.views import (
    DARK,
    GREY,
    JOG,
    LIGHT,
    LW_THIN,
    LW_WALL,
    ORD_GAP,
    TICK,
    spread,
)
from floorplan_engine.electrical.ceilings import CeilingView, dimension_key, dimension_spots
from floorplan_engine.electrical.wiring_model import Wiring
from floorplan_engine.model.geometry import RoomGeometry, Vec
from floorplan_engine.model.schema import Opening, OpeningType

# Labels at 2 mm (2026-12-23: the GOST minimum 1,8 read poorly on A3), the wall codes larger
LABEL_MM = 2.0
CODE_MM = 2.5
CODE_GAP = 1.0  # from the outer face of a wall to its code, sheet mm
CODE_PAD = CODE_GAP + CODE_MM + 1.0  # room around the walls for the codes, sheet mm
DASH, DASH_GAP = 0.6, 1.0  # pale dashed leaders to the scales, sheet mm
DIM_INK = 0xE2DDD4  # the dashed leaders: paler than the walls, the cables stay in front
LW_DIM = 9
WALL_FILL = 0xE9E6E1  # the walls' body, light as on the plan
LW_FACE = 35  # the wall faces: thinner than a socket line, the room is the background here
LW_OPENING = 18
SWING_STEPS = 12  # pieces of a door swing arc
SOLID = "Continuous"  # whatever the layer: the cable layers are dashed in the screed


class Pen:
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

    def fill(self, geom: BaseGeometry, color: int) -> None:
        """A solid fill of a polygon (its holes left open), in model mm."""
        hatch = self.psp.add_hatch(dxfattribs={"layer": self.layer, "true_color": color})
        hatch.set_solid_fill(rgb=RGB((color >> 16) & 0xFF, (color >> 8) & 0xFF, color & 0xFF))
        for poly in polygons(geom):
            rings = [poly.exterior, *poly.interiors]
            for ring in rings:
                pts = [self.at(Vec(x, y)).as_tuple() for x, y in ring.coords]
                hatch.paths.add_polyline_path(pts, is_closed=True)


def draw_room(
    pen: Pen, view: CeilingView, inner: BaseGeometry, rooms: Sequence[RoomGeometry]
) -> list[LineString]:
    """The walls with their thickness, a light fill, the openings cut in them: doors with the
    leaf and its swing, windows as on the plan; returns the wall faces on the sheet (the labels
    keep off them)."""
    pen.layer = E_ELEV.name
    walls = view.clip.difference(inner)
    gaps: list[BaseGeometry] = []
    for g in rooms:
        for op in g.room.openings:
            gap = opening_gap(g, op)
            if gap.intersection(walls).area > 1.0:
                gaps.append(gap.buffer(0.5, join_style="mitre"))
    body = walls.difference(unary_union(gaps)) if gaps else walls
    pen.fill(body, WALL_FILL)
    faces: list[LineString] = []
    for poly in polygons(body):
        for ring in (poly.exterior, *poly.interiors):
            pts = [pen.at(Vec(x, y)) for x, y in ring.coords]
            pen.poly(pts, LW_FACE, DARK)  # open: a closed small outline would read as a panel end
            faces.append(LineString([p.as_tuple() for p in pts]))
    for g in rooms:
        for op in g.room.openings:
            if opening_gap(g, op).intersection(walls).area <= 1.0:
                continue
            seg = g.contour.segment(op.wall)
            if op.type is OpeningType.DOOR:
                faces += _draw_door(pen, view, g, op)
            elif op.type is OpeningType.WINDOW:
                a, b = op.offset, op.offset + op.width
                for frac in (0.0, 0.5, 1.0):
                    shift = seg.outward * (seg.thickness * frac)
                    p, q = seg.point_at(a) + shift, seg.point_at(b) + shift
                    # Of a part of the view, the piece in it (ceiling_parts.view_part)
                    line = LineString([p.as_tuple(), q.as_tuple()])
                    for part in _parts(line.intersection(view.clip.buffer(1.0))):
                        ends = [pen.at(Vec(x, y)) for x, y in part.coords]
                        pen.line(ends[0], ends[-1], LW_OPENING, DARK)
    return faces


def _draw_door(pen: Pen, view: CeilingView, g: RoomGeometry, op: Opening) -> list[LineString]:
    """A door: its leaf open at 90° and the swing arc, where they lie on this view."""
    hinge, closed, normal = door_leaf(g, g.contour.segment(op.wall), op)
    radial = (closed - hinge) * (1 / op.width)
    arc = [
        hinge + (normal * math.cos(t) + radial * math.sin(t)) * op.width
        for t in (math.pi / 2 * k / SWING_STEPS for k in range(SWING_STEPS + 1))
    ]
    out: list[LineString] = []
    for pts in ([hinge, arc[0]], arc):
        line = LineString([p.as_tuple() for p in pts]).intersection(view.clip.buffer(1.0))
        for part in _parts(line):
            sheet = [pen.at(Vec(x, y)) for x, y in part.coords]
            pen.poly(sheet, LW_OPENING, GREY)
            out.append(LineString([p.as_tuple() for p in sheet]))
    return out


def polygons(geom: BaseGeometry) -> list[Polygon]:
    if isinstance(geom, Polygon):
        return [geom] if not geom.is_empty else []
    return [g for p in getattr(geom, "geoms", ()) for g in polygons(p)]


SPOT_R = 0.35  # a dimensioned spot on its leader, sheet mm


def draw_dims(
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
    pen = Pen(psp, origin, bx0, by0, scale)
    at = pen.at
    base_x = origin.y - CODE_PAD
    base_y = origin.x + (bx1 - bx0) / scale + CODE_PAD
    lows, rights = dimension_spots(view, wiring)
    o = at(view.origin)
    th = LABEL_MM
    xs, ys = offsets
    x_lo, x_hi, y_lo, y_hi = view.span  # of a part, its piece of the room
    wanted = [o.x + v / scale for v in xs]
    places = spread(wanted, th + ORD_GAP, o.x + x_lo / scale - th, o.x + x_hi / scale + th)
    for v, want, place in zip(xs, wanted, places, strict=True):
        with tagged(psp, *dimension_key(view, "x", v).split(":", 1)):
            for p in lows.get(v, ()):
                a = at(p)
                _dashed(pen, Vec(a.x, a.y - SPOT_R), Vec(a.x, base_x))
                pen.circle(a, SPOT_R, LIGHT, LW_DIM)
            pen.line(Vec(want, base_x), Vec(want, base_x - TICK))
            pen.line(Vec(want, base_x - TICK), Vec(place, base_x - TICK - JOG))
            pen.label(
                f"{v:.0f}",
                Vec(place, base_x - TICK - JOG - 0.5),
                angle=90.0,
                align=TextEntityAlignment.MIDDLE_RIGHT,
            )
    wanted = [o.y + v / scale for v in ys]
    places = spread(wanted, th + ORD_GAP, o.y + y_lo / scale - th, o.y + y_hi / scale + th)
    for v, want, place in zip(ys, wanted, places, strict=True):
        with tagged(psp, *dimension_key(view, "y", v).split(":", 1)):
            for p in rights.get(v, ()):
                a = at(p)
                _dashed(pen, Vec(a.x + SPOT_R, a.y), Vec(base_y, a.y))
                pen.circle(a, SPOT_R, LIGHT, LW_DIM)
            pen.line(Vec(base_y, want), Vec(base_y + TICK, want))
            pen.line(Vec(base_y + TICK, want), Vec(base_y + TICK + JOG, place))
            pen.label(f"{v:.0f}", Vec(base_y + TICK + JOG + 0.5, place))


def _dashed(pen: Pen, a: Vec, b: Vec) -> None:
    """Dashes as separate segments, so the line looks the same in DXF, PNG and the viewer."""
    length = (b - a).length()
    if length < 1e-6:
        return
    step = (b - a) * (1 / length)
    t = 0.0
    while t < length:
        pen.line(a + step * t, a + step * min(t + DASH, length), LW_DIM, DIM_INK)
        t += DASH + DASH_GAP


def _parts(geom: object) -> list[LineString]:
    if isinstance(geom, LineString):
        return [geom] if not geom.is_empty else []
    parts = getattr(geom, "geoms", ())
    return [g for p in parts for g in _parts(p)]
