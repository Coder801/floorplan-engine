"""Plan drawing: walls, openings, dimensions, room names and areas.

Walls (one silhouette for all rooms, the fill by material) are drawn by walls.py, door leaves,
windows and sill labels by openings.py; this module assembles the plan and places its labels.
Wall codes ("2.C", model/wall_names.py) are not drawn on the plan (a
technical drawing has none there); they stay on the elevations, ceilings and in the viewer.
Labels (room names, sills, dimension numbers) do not sit on each other or on the linework; one
with no free spot nearby goes on a 45° leader (`draw_plan`, `callouts`).
"""

from __future__ import annotations

import math
from collections.abc import Sequence
from dataclasses import dataclass
from datetime import date

import numpy as np
import shapely
from ezdxf.entities.lwpolyline import LWPolyline
from ezdxf.enums import MTextEntityAlignment
from ezdxf.layouts.layout import Modelspace
from numpy.typing import NDArray
from shapely.geometry import Polygon
from shapely.geometry.base import BaseGeometry

from floorplan_engine.drawing.callouts import PAD_MM, Board, Kind, Obstacle
from floorplan_engine.drawing.dimensions import (
    Dim,
    dim_linework,
    dim_spots,
    draw_dimension,
    layout_dimensions,
)
from floorplan_engine.drawing.fields import add_area_field
from floorplan_engine.drawing.ids import tagged
from floorplan_engine.drawing.layers import (
    A_AREA,
    A_TEXT,
    TEXT_DIM_MM,
    TEXT_ROOM_MM,
    TEXT_STYLE,
    add_text,
    text_width,
)
from floorplan_engine.drawing.openings import (
    door_arc,
    door_swing,
    draw_openings,
    draw_sill,
    opening_gap,
)
from floorplan_engine.drawing.titleblock import StampText
from floorplan_engine.drawing.walls import WallPiece, draw_walls, wall_pieces
from floorplan_engine.model.geometry import (
    Contour,
    RoomGeometry,
    Vec,
    point_in_polygon,
    room_geometries,
    signed_area,
)
from floorplan_engine.model.scale import sheet, sheet_scale
from floorplan_engine.model.schema import OpeningType, Plan
from floorplan_engine.model.texts import tr
from floorplan_engine.model.zones import Floor, plan_floors

ROOM_LABEL_STEP_MM = 2.0  # search step around the room label point, over the floor, sheet mm
ROOM_LABEL_NEAR = 25  # spots nearest to the label point for a label wider than its floor
ROOM_LINE_GAP = 0.8  # room name above and area below the label point, in name heights
FRAME_MARGIN_MM = 3.0  # a moved label stays this close to the drawing extent
WALL_INSET_MM = 0.05  # walls as obstacles are this much thinner on each side, sheet mm
_ALL = frozenset({Kind.LINE, Kind.WALL, Kind.LABEL, Kind.LEADER, Kind.ZONE})
_NO_ZONES = frozenset({Kind.LINE, Kind.WALL, Kind.LABEL, Kind.LEADER})
_TEXTS = frozenset({Kind.LABEL, Kind.LEADER})


def polygon_centroid(points: Sequence[Vec]) -> Vec:
    area = signed_area(points)
    if abs(area) < 1e-9:
        n = len(points)
        return Vec(sum(p.x for p in points) / n, sum(p.y for p in points) / n)
    cx = cy = 0.0
    for i, a in enumerate(points):
        b = points[(i + 1) % len(points)]
        k = a.cross(b)
        cx += (a.x + b.x) * k
        cy += (a.y + b.y) * k
    return Vec(cx / (6 * area), cy / (6 * area))


def label_point(pts: Sequence[Vec]) -> Vec:
    """Label point of an outline: the centroid, or the nearest node inside if the centroid is
    outside (L shape).
    """
    c = polygon_centroid(pts)
    if point_in_polygon(c, pts):
        return c
    xs, ys = [p.x for p in pts], [p.y for p in pts]
    best: Vec | None = None
    steps = 20
    for i in range(1, steps):
        for j in range(1, steps):
            p = Vec(
                min(xs) + (max(xs) - min(xs)) * i / steps,
                min(ys) + (max(ys) - min(ys)) * j / steps,
            )
            if point_in_polygon(p, pts) and (
                best is None or (p - c).length() < (best - c).length()
            ):
                best = p
    return best if best is not None else c


@dataclass(frozen=True)
class RoomArea:
    """Floor area outline in the model (a room, or a zone of it) and its current area, for
    AutoCAD fields; name is the room schedule row."""

    contour: LWPolyline
    area_mm2: float
    name: str


def draw_area_contour(msp: Modelspace, floor: Floor) -> RoomArea:
    """Inner floor outline as a separate polyline: the area fields refer to it."""
    poly = msp.add_lwpolyline(
        [v.as_tuple() for v in floor.vertices], close=True, dxfattribs={"layer": A_AREA.name}
    )
    return RoomArea(poly, floor.area_mm2, floor.name)


def _room_label_half(floor: Floor) -> tuple[float, float]:
    """Half width and half height of the floor name and area spot (draw_room_label), model mm."""
    w = max(text_width(floor.name, TEXT_ROOM_MM), text_width("00,00 м²", TEXT_DIM_MM))
    # Two lines ROOM_LINE_GAP above and below the point, with the label margin
    return sheet(w / 2 + PAD_MM), sheet(TEXT_ROOM_MM * ROOM_LINE_GAP + TEXT_ROOM_MM / 2 + PAD_MM)


def _room_label_box(floor: Floor, at: Vec) -> Polygon:
    """Spot of the floor name and area (draw_room_label) at point at."""
    hw, hh = _room_label_half(floor)
    return Polygon(
        [
            (at.x - hw, at.y - hh),
            (at.x + hw, at.y - hh),
            (at.x + hw, at.y + hh),
            (at.x - hw, at.y + hh),
        ]
    )


def _room_label_spots(floor: Floor) -> tuple[list[Vec], list[tuple[Vec, Polygon]]]:
    """The ROOM_LABEL_NEAR points nearest to the label point over the floor (for a label wider
    than its floor), and every point where the label stays inside the floor, with its box,
    nearest first (none if it is wider). The grid has a cell every ROOM_LABEL_STEP_MM of the
    sheet: tens of thousands of points in a large room, so the boxes and the inside test go in
    one shapely call."""
    at = label_point(floor.vertices)
    room = Polygon([v.as_tuple() for v in floor.vertices])
    shapely.prepare(room)
    step = sheet(ROOM_LABEL_STEP_MM)
    x0, y0, x1, y1 = room.bounds
    ii, jj = np.meshgrid(
        np.arange(math.floor((x0 - at.x) / step), math.ceil((x1 - at.x) / step) + 1),
        np.arange(math.floor((y0 - at.y) / step), math.ceil((y1 - at.y) / step) + 1),
        indexing="ij",
    )
    i, j = ii.ravel(), jj.ravel()
    order = np.lexsort((j, i, i**2 + j**2))  # nearest first, then by (i, j)
    i, j = i[order], j[order]
    xs, ys = at.x + i * step, at.y + j * step  # as at + Vec(i * step, j * step)
    hw, hh = _room_label_half(floor)
    left, right, bottom, top = xs - hw, xs + hw, ys - hh, ys + hh
    corners = np.stack(
        [
            np.stack([left, bottom], axis=1),
            np.stack([right, bottom], axis=1),
            np.stack([right, top], axis=1),
            np.stack([left, top], axis=1),
        ],
        axis=1,
    )
    boxes: NDArray[np.object_] = np.asarray(shapely.polygons(corners))
    fits = np.flatnonzero(shapely.contains(room, boxes))
    near = [
        Vec(float(x), float(y))
        for x, y in zip(xs[:ROOM_LABEL_NEAR], ys[:ROOM_LABEL_NEAR], strict=True)
    ]
    inside = [(Vec(float(xs[k]), float(ys[k])), boxes[k]) for k in fits]
    return near, inside


def _place_room_label(board: Board, floor: Floor) -> Vec:
    """Point of the floor name and area: the label point (`label_point`) or the nearest point
    of the floor where the label stays inside the floor off linework, labels and door swings
    (then off linework and labels only); with none free, the point where it touches the fewest
    labels and leaders, then lines: inside the floor, or near the label point if the label is
    wider than its floor."""
    spots, inside = _room_label_spots(floor)
    best = next(
        (
            (c, box)
            for kinds in (_ALL, _NO_ZONES)
            for c, box in inside
            if not board.blocked(box, kinds)
        ),
        None,
    )
    if best is None:
        options = inside or [(c, _room_label_box(floor, c)) for c in spots]
        best = min(
            options,
            key=lambda o: 100 * board.count(o[1], _TEXTS) + board.count(o[1], _NO_ZONES),
        )
    board.add(Obstacle(best[1], Kind.LABEL, f"room:{floor.key}"))
    return best[0]


def _draw_room_label_at(msp: Modelspace, board: Board, floor: Floor, area: RoomArea) -> None:
    kind, _, object_id = floor.key.partition(":")
    at = _place_room_label(board, floor)
    with tagged(msp, kind, object_id):
        draw_room_label(msp, floor, area, at)


def draw_room_label(msp: Modelspace, floor: Floor, area: RoomArea, at: Vec | None = None) -> None:
    """Floor name and area at point at (the label point by default); the area is an AutoCAD
    field from the area outline."""
    doc = msp.doc
    assert doc is not None
    if at is None:
        at = label_point(floor.vertices)
    gap = sheet(TEXT_ROOM_MM) * ROOM_LINE_GAP
    add_text(msp, floor.name, at + Vec(0, gap), TEXT_ROOM_MM, A_TEXT.name)
    mtext = msp.add_mtext(
        "",
        dxfattribs={"layer": A_TEXT.name, "style": TEXT_STYLE, "char_height": sheet(TEXT_DIM_MM)},
    )
    mtext.set_location(
        (at - Vec(0, gap)).as_tuple(), attachment_point=MTextEntityAlignment.MIDDLE_CENTER
    )
    add_area_field(doc, mtext, area.contour, area.area_mm2, suffix=" м²")


# --- Assembly ----------------------------------------------------------------


def draw_plan(msp: Modelspace, plan: Plan, contours: dict[str, Contour]) -> dict[str, RoomArea]:
    """Plan in the model at 1:1: walls, openings, area outlines, labels, dimensions.

    Labels go in two passes. First every wall gets its dimension rows (`layout_dimensions`):
    they keep off walls and room names at their label points (door swings do not count: in a
    hallway with three doors the rows would otherwise have nowhere to go). Then, with all
    linework known (walls, openings, door leaves, every dimension and extension line), labels
    are placed one by one, each off the linework and the labels before it, the most tied first:
    room names wider than their floor (by the label point), dimension numbers (larger rooms
    first), sills, the other room names (anywhere in their floor). Dimension numbers and sills
    with no free spot nearby go on a 45° leader (`callouts`).

    Returns the area outlines by floor key (`zones.plan_floors`: a room, or each zone of an
    open-plan room), in schedule order: the room schedule fields refer to them.
    """
    geoms = room_geometries(plan, contours)
    floors = plan_floors(plan, contours)
    areas: dict[str, RoomArea] = {}
    draw_walls(msp, geoms)
    for g in geoms:
        draw_openings(msp, g)
    for f in floors:
        kind, _, object_id = f.key.partition(":")
        with tagged(msp, kind, object_id):
            areas[f.key] = draw_area_contour(msp, f)
    pieces = [p for g in geoms for p in wall_pieces(g)]
    taken: list[BaseGeometry] = [_room_label_box(f, label_point(f.vertices)) for f in floors]
    taken += [p.polygon for p in pieces]
    dims = layout_dimensions(geoms, taken)
    board = _board(geoms, pieces, dims)
    # A name wider than its floor crosses lines anyway: it goes first, by its label point, so
    # that dimension numbers keep off it
    wide = {f.key for f in floors if not _room_label_spots(f)[1]}
    for f in floors:
        if f.key in wide:
            _draw_room_label_at(msp, board, f, areas[f.key])
    for dim in dims:
        spot = board.place(dim.label(), dim_spots(dim))
        with tagged(msp, "dimension", dim.key):
            draw_dimension(msp, dim, spot)
    for g in geoms:
        for op in g.room.openings:
            if op.type is OpeningType.WINDOW and op.sill is not None:
                with tagged(msp, "opening", op.id):
                    draw_sill(msp, board, g, op, plan.language)
    for f in floors:
        if f.key not in wide:
            _draw_room_label_at(msp, board, f, areas[f.key])
    return areas


def _board(
    geoms: Sequence[RoomGeometry], pieces: Sequence[WallPiece], dims: Sequence[Dim]
) -> Board:
    """Obstacles for plan labels: walls, openings in them, door leaves and arcs, every dimension
    line, extension line and tick; door swings as zones (only room names keep off them). The
    frame is the extent of all that plus a margin: a moved label stays inside, so the view does
    not grow."""
    # Walls a hair thinner: a leader starting at a wall face may run along the next wall's face
    inset = -sheet(WALL_INSET_MM)
    fixed = [
        Obstacle(p.polygon.buffer(inset), Kind.WALL, f"wall:{p.tag}", f"wall:{p.tag}")
        for p in pieces
    ]
    for g in geoms:
        for op in g.room.openings:
            owner = f"opening:{op.id}"
            gap = opening_gap(g, op).buffer(inset)
            fixed.append(Obstacle(gap, Kind.WALL, owner, owner))
            if op.type is OpeningType.DOOR:
                fixed.append(Obstacle(door_arc(g, op), Kind.LINE, owner, owner))
                fixed.append(Obstacle(door_swing(g, op), Kind.ZONE, owner, owner))
    for dim in dims:
        fixed += dim_linework(dim)
    x0, y0, x1, y1 = shapely.unary_union([o.geom for o in fixed]).bounds
    frame = shapely.box(x0, y0, x1, y1).buffer(sheet(FRAME_MARGIN_MM), join_style="mitre")
    return Board(fixed, frame)


def plan_stamp(
    plan: Plan, image_key: str, sheet_no: int = 1, sheets: int = 1, today: date | None = None
) -> StampText:
    """Sheet title block; image_key is the drawing title key in texts.TEXTS."""
    object_name = plan.sheet.object if plan.sheet.object is not None else plan.name
    image = tr(image_key, plan.language, scale=f"{sheet_scale():g}")
    return StampText(plan.sheet, object_name, image, sheet_no, sheets, today, plan.language)
