"""Walls on the plan: solid pieces between openings, one silhouette for all rooms and the fill by
material.

The walls of all rooms are merged into one silhouette: a partition shared by two rooms is drawn
once, and where a partition meets an exterior wall there are no inner lines. The silhouette
boundary is drawn as segments by coordinates, openings are gaps. Fill (decision 2026-12-03, as in
the reference ЭОМ sets): white under thin orange lines; load-bearing walls are cross-hatched
(ANSI37) with a 1.5× step, so the net stays as light as the diagonals; partitions (and walls not
marked load-bearing) have single diagonals (ANSI31); where a load-bearing wall meets a partition,
a material boundary line remains.
"""

from __future__ import annotations

import itertools
from collections.abc import Sequence
from dataclasses import dataclass

import shapely
from ezdxf.colors import RGB
from ezdxf.layouts.base import BaseLayout
from ezdxf.layouts.layout import Modelspace
from shapely.geometry import Polygon
from shapely.geometry.base import BaseGeometry

from floorplan_engine.drawing.dimensions import wall_gaps
from floorplan_engine.drawing.ids import tagged
from floorplan_engine.drawing.layers import A_WALL
from floorplan_engine.model.geometry import RoomGeometry, WallSegment
from floorplan_engine.model.scale import sheet_scale
from floorplan_engine.model.schema import Room

# Hatch scale at 1:50; at another sheet scale it is proportional, so the step on paper
# stays the same
HATCH_REF_SCALE = 50.0  # the scale the hatch scales below are given for
HATCH_SCALE = 24.0  # ANSI31 line step 3.175 × 24 ≈ 76 mm, 1.5 mm on the sheet
HATCH_SCALE_CROSS = 36.0  # ANSI37 net step ≈ 114 mm, 2.3 mm on the sheet: two directions, sparser
HATCH_LINEWEIGHT = 35  # hatch lines 0.35 mm (DXF hundredths of a mm)
WHITE = 0xFFFFFF
HATCH_ORANGE = 0xFF7F00  # wall hatch lines, as in the reference sets


@dataclass(frozen=True)
class WallStyle:
    """Wall fill on the plan: a solid colour under a pattern of another colour (true colours)."""

    fill: int
    pattern: str
    color: int
    scale: float  # pattern scale at HATCH_REF_SCALE


BEARING_STYLE = WallStyle(WHITE, "ANSI37", HATCH_ORANGE, HATCH_SCALE_CROSS)  # cross-hatch
PARTITION_STYLE = WallStyle(WHITE, "ANSI31", HATCH_ORANGE, HATCH_SCALE)  # single diagonals
GRID = 0.1  # wall coordinate grid, mm: shared faces of neighbouring rooms match exactly
MIN_AREA = 1.0  # mm²: smaller pieces are noise and are not hatched


def _solid_intervals(
    lo: float, hi: float, gaps: Sequence[tuple[float, float]]
) -> list[tuple[float, float]]:
    """Parts of the segment [lo, hi] without openings."""
    result: list[tuple[float, float]] = []
    pos = lo
    for a, b in gaps:
        if a > pos:
            result.append((pos, min(a, hi)))
        pos = max(pos, b)
    if pos < hi:
        result.append((pos, hi))
    return [(a, b) for a, b in result if b - a > 1e-6]


@dataclass(frozen=True)
class WallPiece:
    """Solid wall piece between openings.

    polygon is a quadrilateral from the inner face to the outer one with mitred ends: these
    make up the wall silhouette (outline). body is the wall body for hatching: a rectangle
    extended at convex corners by the thickness of the neighbouring wall. A corner belongs
    entirely to one wall, the neighbour butts into it at 90°, so plan joints are square,
    with no mitre seam (a load-bearing wall is continuous, a partition butts into it).
    """

    tag: str  # "room.wall": the FLOORPLAN_ENGINE tag
    bearing: bool
    polygon: BaseGeometry
    body: BaseGeometry


def convex(a: WallSegment, b: WallSegment) -> bool:
    """The corner between wall a and the next wall b is convex (clockwise walk turns right)."""
    return a.direction.x * b.direction.y - a.direction.y * b.direction.x < 0


def _snap(geometry: BaseGeometry) -> BaseGeometry:
    # A short wall at a reflex corner can produce a "bow tie": fix it, then snap to the grid
    return shapely.set_precision(shapely.make_valid(geometry), GRID)


def _open_at_end(room: Room, seg: WallSegment) -> bool:
    """The wall's opening reaches the wall end."""
    return any(b >= seg.length - 1e-6 for _, b in wall_gaps(room, seg.id))


def _open_at_start(room: Room, seg: WallSegment) -> bool:
    """The wall's opening starts at the wall start."""
    return any(a <= 1e-6 for a, _ in wall_gaps(room, seg.id))


def wall_pieces(g: RoomGeometry) -> list[WallPiece]:
    out: list[WallPiece] = []
    segs = g.contour.segments
    for seg in segs:
        prev, nxt = segs[seg.index - 1], segs[(seg.index + 1) % len(segs)]
        pieces = _solid_intervals(0.0, seg.length, wall_gaps(g.room, seg.id))
        for k, (a, b) in enumerate(pieces):
            first = k == 0 and a == 0.0
            last = k == len(pieces) - 1 and abs(b - seg.length) < 1e-6
            inner_a, inner_b = seg.point_at(a), seg.point_at(b)
            outer_a = g.outer_start(seg) if first else g.outer_point(seg, a)
            outer_b = g.outer_end(seg) if last else g.outer_point(seg, b)
            # The neighbour's window or door reaches the convex corner: the corner belongs wholly to
            # this wall, with a square end rather than a mitre
            if first and convex(prev, seg) and _open_at_end(g.room, prev):
                inner_a = seg.point_at(-prev.thickness)
                outer_a = g.outer_point(seg, -prev.thickness)
            if last and convex(seg, nxt) and _open_at_start(g.room, nxt):
                inner_b = seg.point_at(seg.length + nxt.thickness)
                outer_b = g.outer_point(seg, seg.length + nxt.thickness)
            quad = Polygon(
                [inner_a.as_tuple(), inner_b.as_tuple(), outer_b.as_tuple(), outer_a.as_tuple()]
            )
            lo = a - (prev.thickness if first and convex(prev, seg) else 0.0)
            hi = b + (nxt.thickness if last and convex(seg, nxt) else 0.0)
            out_dir = seg.outward * seg.thickness
            body = Polygon(
                [
                    seg.point_at(lo).as_tuple(),
                    seg.point_at(hi).as_tuple(),
                    (seg.point_at(hi) + out_dir).as_tuple(),
                    (seg.point_at(lo) + out_dir).as_tuple(),
                ]
            )
            out.append(WallPiece(f"{g.room.id}.{seg.id}", seg.bearing, _snap(quad), _snap(body)))
    return out


def _owned(
    geoms: Sequence[RoomGeometry],
) -> tuple[list[WallPiece], BaseGeometry, BaseGeometry, list[BaseGeometry]]:
    """Wall pieces, the silhouette, the load-bearing part and what each piece owns on the plan."""
    # Load-bearing walls first: at a joint with a partition the spot goes to the load-bearing wall
    pieces = sorted((p for g in geoms for p in wall_pieces(g)), key=lambda p: not p.bearing)
    total = shapely.unary_union([p.polygon for p in pieces])
    bearing = shapely.unary_union([p.body for p in pieces if p.bearing]).intersection(total)
    covered: BaseGeometry = Polygon()
    owned: list[BaseGeometry] = []
    for p in pieces:
        # The wall body, not the mitred piece: the joint with the next wall is at 90°
        body = p.body.intersection(total)
        area = body.intersection(bearing) if p.bearing else body.difference(bearing)
        owned.append(area.difference(covered))
        covered = covered.union(area)
    return pieces, total, bearing, owned


def wall_areas(geoms: Sequence[RoomGeometry]) -> dict[str, BaseGeometry]:
    """Plan area of each wall, tag → area, as hatched; a wall covered by its neighbour (the top
    of a pylon inside a thick wall) has none."""
    pieces, _, _, owned = _owned(geoms)
    by_tag: dict[str, list[BaseGeometry]] = {}
    for p, own in zip(pieces, owned, strict=True):
        by_tag.setdefault(p.tag, []).append(own)
    areas = {tag: shapely.unary_union(parts) for tag, parts in by_tag.items()}
    return {tag: area for tag, area in areas.items() if area.area > 0}


def draw_walls(msp: Modelspace, geoms: Sequence[RoomGeometry]) -> None:
    """Walls of all rooms: hatching by material and the shared silhouette boundary."""
    pieces, total, bearing, owned = _owned(geoms)
    for p, own in zip(pieces, owned, strict=True):
        with tagged(msp, "wall", p.tag):
            for part in shapely.get_parts(own):
                if isinstance(part, Polygon) and part.area >= MIN_AREA:
                    wall_fill(msp, part, BEARING_STYLE if p.bearing else PARTITION_STYLE)
    # Silhouette boundary and the "load-bearing | partition" line; shared parts drawn once
    edges = shapely.unary_union([total.boundary, bearing.boundary])
    by_tag: dict[str, list[shapely.LineString]] = {}
    for line in shapely.get_parts(edges):
        for a, b in itertools.pairwise(line.coords):
            seg = shapely.LineString([a, b])
            owner = _owner(pieces, seg.interpolate(0.5, normalized=True))
            by_tag.setdefault(owner, []).append(seg)
    layer = {"layer": A_WALL.name}
    for tag, segs in by_tag.items():
        merged = shapely.line_merge(shapely.MultiLineString(segs))
        with tagged(msp, "wall", tag):
            for line in shapely.get_parts(merged):
                # Collinear points (joints of pieces) are removed: one line from corner to corner
                pts = list(line.simplify(GRID / 2).coords)
                for a, b in itertools.pairwise(pts):
                    msp.add_line(a, b, dxfattribs=layer)


def _owner(pieces: Sequence[WallPiece], at: BaseGeometry) -> str:
    """The wall whose face contains the point; load-bearing walls are checked first."""
    for p in pieces:
        if p.polygon.boundary.distance(at) <= GRID or p.body.boundary.distance(at) <= GRID:
            return p.tag
    return min(pieces, key=lambda p: p.polygon.distance(at)).tag


def wall_fill(
    layout: BaseLayout, area: Polygon, style: WallStyle, scale: float | None = None
) -> None:
    """Wall fill of an area: the solid colour, then the pattern over it. scale is drawing units
    per sheet mm, as in add_text: None is model space, 1 is the sheet itself (legend sample)."""
    if scale is None:
        scale = sheet_scale()
    rings = [list(area.exterior.coords)[:-1], *(list(r.coords)[:-1] for r in area.interiors)]
    solid = layout.add_hatch(dxfattribs={"layer": A_WALL.name, "true_color": style.fill})
    solid.set_solid_fill(rgb=RGB.from_hex(f"#{style.fill:06x}"))
    pattern = layout.add_hatch(
        dxfattribs={
            "layer": A_WALL.name,
            "true_color": style.color,
            "lineweight": HATCH_LINEWEIGHT,
        }
    )
    pattern.set_pattern_fill(style.pattern, scale=style.scale * scale / HATCH_REF_SCALE)
    for hatch in (solid, pattern):
        hatch.paths.add_polyline_path(rings[0], is_closed=True)
        for hole in rings[1:]:
            hatch.paths.add_polyline_path(hole, is_closed=True, flags=0)
