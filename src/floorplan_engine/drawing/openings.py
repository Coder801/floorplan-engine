"""Openings on the plan: door leaves and swings, windows and their sill labels, and the outlines
plan labels keep off (the gap in the wall, the leaf with its arc, the square the leaf sweeps).

The sill height sits inside its window, along it, on a white background; a window too small
for it gets the label in the room by the window, or on a 45° leader (`callouts`).
"""

from __future__ import annotations

import itertools
import math

import shapely
from ezdxf.colors import RGB
from ezdxf.layouts.base import BaseLayout
from ezdxf.layouts.layout import Modelspace
from shapely.geometry import Polygon
from shapely.geometry.base import BaseGeometry

from floorplan_engine.drawing.callouts import Board, Candidate, Label, Spot, reading
from floorplan_engine.drawing.ids import tagged
from floorplan_engine.drawing.layers import (
    A_DOOR,
    A_SILL,
    A_WIND,
    TEXT_SMALL_MM,
    add_text,
    text_width,
)
from floorplan_engine.drawing.walls import WHITE
from floorplan_engine.model.geometry import RoomGeometry, Vec, WallSegment
from floorplan_engine.model.scale import sheet, sheet_scale
from floorplan_engine.model.schema import Opening, OpeningType
from floorplan_engine.model.texts import Language, tr

SILL_DEPTHS = (1.2, 2.4, 3.6)  # sill label centre from the inner face, in text heights
SILL_ALONG_MM = (0.0, 2.0, -2.0, 4.0, -4.0, 6.0, -6.0)  # and along the window from its middle
SILL_PAD_MM = 0.4  # white background past the sill text inside the window, sheet mm
SWING_SAMPLES = 12  # points on a door arc for label checks


def draw_openings(msp: Modelspace, g: RoomGeometry) -> None:
    """Door leaves and swings, windows; sill labels are placed by `plan.draw_plan`
    (`draw_sill`)."""
    for op in g.room.openings:
        with tagged(msp, "opening", op.id):
            seg = g.contour.segment(op.wall)
            if op.type is OpeningType.DOOR:
                _draw_door(msp, g, seg, op)
            elif op.type is OpeningType.WINDOW:
                _draw_window(msp, seg, op)


def door_leaf(g: RoomGeometry, seg: WallSegment, op: Opening) -> tuple[Vec, Vec, Vec]:
    """Hinge, edge of the closed leaf and the opening direction of a door."""
    hinge_off, free_off = (
        (op.offset, op.offset + op.width)
        if op.hinge == "start"
        else (op.offset + op.width, op.offset)
    )
    if op.swing == "in":
        return seg.point_at(hinge_off), seg.point_at(free_off), seg.inward
    return g.outer_point(seg, hinge_off), g.outer_point(seg, free_off), seg.outward


def _draw_door(msp: Modelspace, g: RoomGeometry, seg: WallSegment, op: Opening) -> None:
    layer = {"layer": A_DOOR.name}
    hinge, closed, normal = door_leaf(g, seg, op)
    leaf_end = hinge + normal * op.width
    msp.add_line(hinge.as_tuple(), leaf_end.as_tuple(), dxfattribs=layer)
    a_closed = math.degrees(math.atan2(closed.y - hinge.y, closed.x - hinge.x))
    a_open = math.degrees(math.atan2(leaf_end.y - hinge.y, leaf_end.x - hinge.x))
    # ARC goes counter-clockwise from start_angle to end_angle
    if (closed - hinge).cross(leaf_end - hinge) > 0:
        start, end = a_closed, a_open
    else:
        start, end = a_open, a_closed
    msp.add_arc(hinge.as_tuple(), op.width, start, end, dxfattribs=layer)


def _draw_window(msp: Modelspace, seg: WallSegment, op: Opening) -> None:
    layer = {"layer": A_WIND.name}
    a, b = op.offset, op.offset + op.width
    for frac in (0.0, 0.5, 1.0):
        shift = seg.outward * (seg.thickness * frac)
        msp.add_line(
            (seg.point_at(a) + shift).as_tuple(),
            (seg.point_at(b) + shift).as_tuple(),
            dxfattribs=layer,
        )


def door_arc(g: RoomGeometry, op: Opening) -> shapely.LineString:
    """Leaf and swing arc of a door as one line (labels do not sit on them)."""
    hinge, closed, way = door_leaf(g, g.contour.segment(op.wall), op)
    radial = (closed - hinge) * (1 / op.width)
    pts: list[Vec] = []
    for k in range(SWING_SAMPLES + 1):
        t = math.pi / 2 * k / SWING_SAMPLES
        pts.append(hinge + (way * math.cos(t) + radial * math.sin(t)) * op.width)
    return shapely.LineString([hinge.as_tuple()] + [p.as_tuple() for p in pts])


def opening_gap(g: RoomGeometry, op: Opening) -> Polygon:
    """The opening in the wall body, from the inner face to the outer one."""
    seg = g.contour.segment(op.wall)
    a, b = op.offset, op.offset + op.width
    out = seg.outward * seg.thickness
    corners = [seg.point_at(a), seg.point_at(b), seg.point_at(b) + out, seg.point_at(a) + out]
    return Polygon([c.as_tuple() for c in corners])


def door_swing(g: RoomGeometry, op: Opening) -> BaseGeometry:
    """Square the door leaf sweeps (holds its arc), in whichever room it opens into."""
    hinge, edge, way = door_leaf(g, g.contour.segment(op.wall), op)
    reach = way * op.width
    return Polygon(
        [hinge.as_tuple(), edge.as_tuple(), (edge + reach).as_tuple(), (hinge + reach).as_tuple()]
    )


def sill_in_window(seg: WallSegment, op: Opening, text: str) -> tuple[Vec, Polygon] | None:
    """Sill label inside the window, along it: the text centre (the middle of the window across
    the wall) and its white background, the text with a margin; None if the window is too
    narrow or the wall too thin for it."""
    h, width, pad = sheet(TEXT_SMALL_MM), sheet(text_width(text, TEXT_SMALL_MM)), sheet(SILL_PAD_MM)
    if width + 2 * pad > op.width or h + 2 * pad > seg.thickness:
        return None
    centre = seg.point_at(op.offset + op.width / 2) + seg.outward * (seg.thickness / 2)
    d = seg.direction
    corners = [
        centre + d * (sx * (width / 2 + pad)) + seg.outward * (sy * (h / 2 + pad))
        for sx, sy in ((-1, -1), (1, -1), (1, 1), (-1, 1))
    ]
    return centre, Polygon([c.as_tuple() for c in corners])


def draw_sill_in_window(
    layout: BaseLayout, text: str, centre: Vec, background: Polygon, angle: float, scale: float
) -> None:
    """White background over the window lines, then the text in the window colour on A-SILL."""
    hatch = layout.add_hatch(dxfattribs={"layer": A_SILL.name, "true_color": WHITE})
    hatch.set_solid_fill(rgb=RGB(255, 255, 255))
    hatch.paths.add_polyline_path(list(background.exterior.coords)[:-1], is_closed=True)
    add_text(layout, text, centre, TEXT_SMALL_MM, A_SILL.name, angle, scale=scale)


def draw_sill(
    msp: Modelspace, board: Board, g: RoomGeometry, op: Opening, language: Language
) -> None:
    """Sill label of a window: inside the window along it on a white background
    (`sill_in_window`); in a window too small for it, inside the room by the middle of the
    window, else beside it or deeper in the room, else on a 45° leader from the window. On
    A-SILL: the other sheets take windows, but a sill is not for them."""
    seg = g.contour.segment(op.wall)
    text = tr("sill", language, sill=f"{op.sill:g}")
    inside = sill_in_window(seg, op, text)
    if inside is not None:
        centre, background = inside
        draw_sill_in_window(msp, text, centre, background, seg.angle_deg, sheet_scale())
        return
    d, up = reading(seg.direction)
    anchor = seg.point_at(op.offset + op.width / 2)
    h = sheet(TEXT_SMALL_MM)
    width = sheet(text_width(text, TEXT_SMALL_MM))
    label = Label(width, h, d, up, anchor, f"opening:{op.id}")
    spots = [
        Candidate(anchor + seg.inward * (h * depth) + d * sheet(along))
        for depth in SILL_DEPTHS
        for along in SILL_ALONG_MM
    ]
    room = Polygon([v.as_tuple() for v in g.contour.vertices])
    spot = board.place(label, spots, within=room, prefer=room)
    add_text(msp, text, spot.centre, TEXT_SMALL_MM, A_SILL.name, seg.angle_deg)
    _draw_leader(msp, spot, A_SILL.name)


def _draw_leader(msp: Modelspace, spot: Spot, layer: str) -> None:
    for a, b in itertools.pairwise(spot.leader):
        msp.add_line(a.as_tuple(), b.as_tuple(), dxfattribs={"layer": layer})
