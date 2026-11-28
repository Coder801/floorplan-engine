"""Cold lead and sensor conduit of a floor heating zone (floor_heating.py, step 4): from the
controller down its wall, along the wall LEAD_GAP from it and into the zone from outside its edge;
from a controller in another room over the floor through the door openings (routing.Router). The
sensor goes into the gap between two laid runs nearest the controller, SENSOR_DEPTH deep.
"""

from __future__ import annotations

from collections.abc import Callable, Sequence
from dataclasses import dataclass
from itertools import accumulate, pairwise

from floorplan_engine.electrical.heating_layout import Serpentine
from floorplan_engine.electrical.route_bands import free_area
from floorplan_engine.electrical.route_grid import simplify
from floorplan_engine.electrical.route_search import End
from floorplan_engine.electrical.routing import Router
from floorplan_engine.model.geometry import Contour, Vec, room_geometries
from floorplan_engine.model.schema import ElectricalPoint, FloorHeating, Plan

SENSOR_DEPTH = 500.0  # mm: the sensor tip this far into the zone (assumption)
LEAD_GAP = 50.0  # mm: the cold lead and the sensor conduit run this far from the wall face
EDGE_OUT = 40.0  # mm: and come into the zone from this far outside its edge
DIM_AWAY = 3  # the pitch dimension is this many run pairs away from the sensor


@dataclass(frozen=True)
class ControllerWall:
    at: Vec  # the controller on the wall face
    inward: Vec
    along: Vec
    height: float  # mm from the floor
    same_room: bool


# A way over the floor to a target, entering along out (floor_way); None — no way
FloorWay = Callable[[Vec, Vec], list[Vec] | None]


def lead_path(w: ControllerWall, target: Vec, out: Vec) -> list[Vec]:
    """From the controller along the wall (LEAD_GAP from it) and into target from outside the
    zone along out (unit, pointing out of the zone): right angles only."""
    p0 = w.at + w.inward * LEAD_GAP
    outside = target + out * EDGE_OUT
    corner = p0 + w.along * (outside - p0).dot(w.along)
    path = [w.at, p0, corner, outside, target]
    return [p for k, p in enumerate(path) if k == 0 or (p - path[k - 1]).length() > 1e-6]


def path_length(path: Sequence[Vec]) -> float:
    return sum((b - a).length() for a, b in pairwise(path))


def sensor_path(
    route: Serpentine, laid_mm: float, w: ControllerWall, way: FloorWay | None = None
) -> tuple[list[Vec], tuple[Vec, Vec] | None]:
    """Sensor conduit into the gap between two laid neighbouring runs nearest the controller,
    and the pitch dimension on a pair nearest the middle, at least DIM_AWAY pairs from the
    sensor (their labels must not meet). way is for a controller in another room: the conduit
    goes over the floor through the door (floor_way)."""
    visits = route.visits
    r = route.pitch / 2
    ends = list(accumulate(p.length for p in route.pieces))
    # Run i is piece 2i; a pair counts when the second run is laid whole
    laid = [i for i in range(len(visits) - 1) if ends[min(2 * i + 2, len(ends) - 1)] <= laid_mm]
    if not laid:
        return [], None
    best: tuple[float, list[Vec], int] | None = None
    for i in laid:
        a, b = visits[i], visits[i + 1]
        if abs(b.v - a.v) < 1e-6:
            continue
        sign = 1.0 if a.u1 >= a.u0 else -1.0  # run i goes this way from the open side
        edge = min(a.u0, b.u1) if sign > 0 else max(a.u0, b.u1)
        u_edge = edge - sign * r
        depth = min(SENSOR_DEPTH, abs(a.u1 - a.u0) / 2, abs(b.u1 - b.u0) / 2)
        v = (a.v + b.v) / 2
        entry, tip = route.xy(u_edge, v), route.xy(u_edge + sign * (r + depth), v)
        out = Vec(-sign, 0.0) if route.along_x else Vec(0.0, -sign)
        if way is not None:
            found = way(entry, out)
            if found is None:
                continue
            path = [*found, tip]
        else:
            path = [*lead_path(w, entry, out), tip]
        d = (entry - w.at).length()
        if best is None or d < best[0] - 1e-6:
            best = (d, path, i)
    centre = laid[len(laid) // 2]
    away = [i for i in laid if best is None or abs(i - best[2]) >= DIM_AWAY]
    mid = min(away, key=lambda i: (abs(i - centre), i)) if away else centre
    a, b = visits[mid], visits[mid + 1]
    lo = max(min(a.u0, a.u1), min(b.u0, b.u1))
    hi = min(max(a.u0, a.u1), max(b.u0, b.u1))
    dim = None
    if hi > lo:
        u = lo + (hi - lo) / 3
        dim = (route.xy(u, a.v), route.xy(u, b.v))
    return (best[1] if best is not None else []), dim


# --- Zones ---------------------------------------------------------------------------------------


def controller_wall(
    plan: Plan, contours: dict[str, Contour], fh: FloorHeating, points: Sequence[ElectricalPoint]
) -> ControllerWall | None:
    p = next((p for p in points if p.id == fh.thermostat), None)
    if p is None or p.wall is None or p.offset is None or p.room not in contours:
        return None
    try:
        seg = contours[p.room].segment(p.wall)
    except StopIteration:
        return None
    return ControllerWall(
        seg.point_at(p.offset), seg.inward, seg.direction, p.height or 0.0, p.room == fh.room
    )


def floor_way(plan: Plan, contours: dict[str, Contour], w: ControllerWall) -> FloorWay:
    """Ways from a controller in another room: off its wall, over the floor through door openings
    (CLEARANCE from walls, routing.Router; one search for all targets) and into a target from
    outside the zone along out (unit, out of the zone); None when there is no way."""
    geoms = room_geometries(plan, contours)
    p0 = w.at + w.inward * LEAD_GAP
    router = Router(free_area(geoms), End(p0, abs(w.along.x) < 0.5))

    def way(target: Vec, out: Vec) -> list[Vec] | None:
        end = End(target + out * EDGE_OUT, abs(out.x) > 0.5)
        if router.cost(end.node) == float("inf"):
            return None
        return simplify([w.at, *router.route(end), target])

    return way
