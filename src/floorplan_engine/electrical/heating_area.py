"""Heated area of a floor heating zone (floor_heating.py, step 1): the floor of the room or of its
zone, WALL_GAP from the walls, less the exclusions, the plumbing fixtures on the floor and the
solid furniture; the cut-outs as the sheet shows them.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Literal

from shapely.geometry import Polygon, box
from shapely.geometry.base import BaseGeometry
from shapely.ops import unary_union

from floorplan_engine.model.geometry import Contour, Vec
from floorplan_engine.model.plumbing import TYPICAL_SPOT
from floorplan_engine.model.schema import FloorHeating, HeatingExclude, Plan
from floorplan_engine.model.zones import zone_outline

WALL_GAP = 100.0  # mm: no cable closer to the walls (assumption)
MIN_PART_MM2 = 50_000.0  # pieces of the heated area smaller than this are dropped (0.05 m²)


def _rect(origin: tuple[float, float], ex: HeatingExclude) -> Polygon:
    x, y = origin[0] + ex.at[0], origin[1] + ex.at[1]
    return box(x, y, x + ex.size[0], y + ex.size[1])


def floor_outline(plan: Plan, contours: dict[str, Contour], fh: FloorHeating) -> list[Vec] | None:
    """Outline of the room floor or of its zone; None when the room or zone is not there."""
    room = next((r for r in plan.rooms if r.id == fh.room), None)
    if room is None or fh.room not in contours:
        return None
    contour = contours[fh.room]
    if fh.zone is None:
        return contour.vertices
    zone = next((z for z in room.zones if z.name == fh.zone), None)
    return zone_outline(contour, zone) if zone is not None else None


SpotKind = Literal["exclude", "fixture", "furniture"]


@dataclass(frozen=True)
class BlockedSpot:
    """A cut-out on the floor as the sheet shows it (decision 2026-11-17: a thin outline with a
    label, no hatching): its shape inside the floor, where it comes from — an `exclude` of
    electrical.yaml, a fixture or obstacle of plumbing.yaml, a piece of furniture.yaml — and its
    name: the exclude's note (may be empty), else the id of the fixture or piece."""

    shape: BaseGeometry
    kind: SpotKind
    name: str


@dataclass(frozen=True)
class HeatedArea:
    """The floor of a zone, its heated area and what is cut out of it, model mm; furniture is the
    ids of the solid furniture among the cut-outs (notes "furniture.yaml: id"), typical — of the
    fixtures cut out by their typical size (TYPICAL_SPOT, an assumption)."""

    floor: BaseGeometry
    area: BaseGeometry
    blocked: tuple[BlockedSpot, ...]
    furniture: tuple[str, ...] = ()
    typical: tuple[str, ...] = ()  # fixtures cut out by their typical size (TYPICAL_SPOT)


def _cut_id(ex: HeatingExclude) -> str:
    return (ex.note or "").rpartition(": ")[2]


def heated_area(plan: Plan, contours: dict[str, Contour], fh: FloorHeating) -> HeatedArea | None:
    """The zone's floor less the wall gap and the cut-outs; None without the room or zone."""
    outline = floor_outline(plan, contours, fh)
    if outline is None or len(outline) < 3:
        return None
    room = next(r for r in plan.rooms if r.id == fh.room)
    floor = Polygon([v.as_tuple() for v in outline]).buffer(0)
    blocked: list[BlockedSpot] = []
    furniture: list[str] = []
    typical: list[str] = []
    # Each cut-out with its kind and the list its id goes to when it really stands on this floor
    tagged: list[tuple[HeatingExclude, SpotKind, list[str] | None]] = [
        *((ex, "exclude", None) for ex in fh.exclude),
        *(
            (ex, "fixture", typical if (ex.note or "").startswith(TYPICAL_SPOT) else None)
            for ex in fh.fixtures
        ),
        *((ex, "furniture", furniture) for ex in fh.furniture),
    ]
    for ex, kind, named in tagged:
        b = _rect(room.origin, ex).intersection(floor)
        if b.is_empty:
            continue
        name = (ex.note or "") if kind == "exclude" else _cut_id(ex)
        blocked.append(BlockedSpot(b, kind, name))
        if named is not None and b.area > 1.0:
            named.append(_cut_id(ex))
    # The cable keeps WALL_GAP from the walls and goes right up to a cut-out (feedback
    # 2026-11-17: no gap round a WC or a bath)
    inner: BaseGeometry = floor.buffer(-WALL_GAP, join_style="mitre")
    for spot in blocked:
        inner = inner.difference(spot.shape)
    parts = [p for p in getattr(inner, "geoms", [inner]) if p.area >= MIN_PART_MM2]
    area = unary_union(parts) if parts else Polygon()
    return HeatedArea(floor, area, tuple(blocked), tuple(furniture), tuple(typical))
