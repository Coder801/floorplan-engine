"""Which points of a group in a room share a junction box, and how a box feeds them.

- lights of one set (decision 2026-11-18, lamp_sets: one kind, the same switches) share one
  cable behind a box: the box feeds the nearest of them, the cable goes on from light to light
  (lamp_runs);
- a light set whole with the switches that turn it on is one unit (decision 2026-11-28, room_units):
  a switch and its light never sit in different boxes;
- in an open-plan room with zones (decision 2026-12-09, zone_parts) the points of one box are
  from one zone; the units of each zone are cut into boxes by geometry and merged to as few as
  the cap allows (decision 2026-12-18, box_zones); a light from several places stays whole;
- one cable of a group comes into a room (wiring_context.one_feed): the box nearest to the
  panel is fed from it, every next one from the nearest box already fed (box_feeders).

The links themselves are built in wiring_links.py.
"""

from __future__ import annotations

from collections.abc import Sequence

from floorplan_engine.electrical.boxes import (
    BOX_BRANCHES,
    merge_zones,
    split_points,
    split_weighted,
)
from floorplan_engine.electrical.switch_links import switch_links
from floorplan_engine.electrical.wiring_context import LAMP_TYPES, LIGHT_TYPES, Context
from floorplan_engine.electrical.wiring_model import JunctionBox
from floorplan_engine.model.geometry import Vec
from floorplan_engine.model.schema import (
    TRAVELLER_TYPES,
    Electrical,
    ElectricalPoint,
    Plan,
    PointType,
    Room,
)
from floorplan_engine.model.zones import place_of

BOX_LINES_MAX = BOX_BRANCHES + 1  # lines in a 150×110 box: no more feeds from a full one

LampSet = tuple[object, ...]
# Points of a room that share a box (indices into the room's points) and the lines they take
Unit = tuple[list[int], int]


def lamp_sets(elec: Electrical, plan: Plan, pts: Sequence[ElectricalPoint]) -> dict[str, LampSet]:
    """Light set of each light of a group (decision 2026-11-18): lights of one kind turned on by
    the same switches (switch_links) light up together, so behind a box they share one cable.
    LED outputs are not in a set: each has its own supply."""
    ids = {p.id for p in pts}
    by: dict[str, set[str]] = {}
    for lk in switch_links(elec, plan):
        for t in lk.targets:
            if t in ids:
                by.setdefault(t, set()).add(lk.switch)
    return {
        p.id: (p.type.value, tuple(sorted(by.get(p.id, ()))))
        for p in pts
        if p.type in LAMP_TYPES and p.type is not PointType.LED_OUTPUT
    }


def lamp_runs(
    ctx: Context,
    box: JunctionBox,
    part: Sequence[ElectricalPoint],
    sets: dict[str, LampSet],
) -> list[list[ElectricalPoint]]:
    """Branches of a box (decision 2026-11-18): one per point, except the lights of one set
    (lamp_sets), which go in a chain: the box feeds the light of the set nearest to it, the
    cable goes on to the nearest light not yet taken. A box joins different sets, switches and
    outputs; it does not split one set into branches."""
    out: list[list[ElectricalPoint]] = []
    grouped: dict[LampSet, list[ElectricalPoint]] = {}
    for p in part:
        key = sets.get(p.id)
        if key is None:
            out.append([p])
        else:
            grouped.setdefault(key, []).append(p)
    for left in grouped.values():
        out.append(ctx.nearest_chain(box.anchor.node, left, box.route))
    order = {p.id: k for k, p in enumerate(part)}
    return sorted(out, key=lambda r: order[r[0].id])


def room_units(
    here: Sequence[ElectricalPoint],
    sets: dict[str, LampSet],
    on: dict[str, tuple[str, ...]],
) -> list[Unit]:
    """Points of a room that share a box (decision 2026-11-28): a light set whole, with the
    switches that turn it on (switch_links); a switch and its lights are never split between
    boxes, or the switched phase would have no core between them. Each unit with its weight —
    the lines it takes in a box: one per set (it goes on in a chain), one per other point."""
    parent = list(range(len(here)))

    def root(i: int) -> int:
        while parent[i] != i:
            parent[i] = parent[parent[i]]
            i = parent[i]
        return i

    def join(a: int, b: int) -> None:
        parent[root(a)] = root(b)

    index = {p.id: i for i, p in enumerate(here)}
    first: dict[LampSet, int] = {}
    for i, p in enumerate(here):
        key = sets.get(p.id)
        if key is not None:
            join(i, first.setdefault(key, i))
        for t in on.get(p.id, ()):
            if t in index:
                join(i, index[t])
    groups: dict[int, list[int]] = {}
    for i in range(len(here)):
        groups.setdefault(root(i), []).append(i)
    out: list[Unit] = []
    for members in groups.values():
        keys = {sets[here[i].id] for i in members if here[i].id in sets}
        rest = sum(1 for i in members if here[i].id not in sets)
        out.append((members, len(keys) + rest))
    return out


def centre(nodes: Sequence[Vec]) -> Vec:
    return Vec(sum(v.x for v in nodes) / len(nodes), sum(v.y for v in nodes) / len(nodes))


def zone_parts(
    ctx: Context,
    room: Room,
    here: Sequence[ElectricalPoint],
    units: Sequence[Unit],
) -> list[list[int]]:
    """Units (room_units) of a room by zone (decision 2026-12-09): the units of each zone, zones in
    room.yaml order, the points on walls of no zone last. A unit spanning zones goes to the zone
    of most of its points (a tie — the first zone). A zone with no light and a single point
    joins the zone with the nearest centre: it gets no box of its own. A room without zones is
    one part, as before."""
    if not room.zones:
        return [list(range(len(units)))]
    order = list(dict.fromkeys([*(z.name for z in room.zones), room.name]))
    place = {p.id: place_of(ctx.plan, p) for p in here}
    by: dict[str, list[int]] = {}
    for u, (members, _) in enumerate(units):
        names = [place[here[i].id] for i in members]
        best = min(order, key=lambda n: (-names.count(n), order.index(n)))
        by.setdefault(best, []).append(u)
    parts = [by[n] for n in order if n in by]

    def points(part: list[int]) -> list[ElectricalPoint]:
        return [here[i] for u in part for i in units[u][0]]

    def lone(part: list[int]) -> bool:
        pts = points(part)
        return len(pts) < 2 and not any(p.type in LIGHT_TYPES for p in pts)

    keep = [part for part in parts if not lone(part)]
    if not keep:
        return [sorted(u for part in parts for u in part)]

    def middle(part: list[int]) -> Vec:
        return centre([ctx.anchors[p.id].node for p in points(part)])

    for part in parts:
        if lone(part):
            c = middle(part)
            near = min(range(len(keep)), key=lambda k: ((middle(keep[k]) - c).length(), k))
            keep[near] = sorted(keep[near] + part)
    return keep


def box_zones(
    ctx: Context,
    room: Room,
    here: Sequence[ElectricalPoint],
    units: Sequence[Unit],
    cap: int,
) -> list[list[int]]:
    """The points of each box of the group in the room (indices into here), at most cap lines a
    box. Points of one box are from one zone of the room (decision 2026-12-09, zone_parts); in a
    zone, as few boxes as the cap allows (decision 2026-12-18): the cut by geometry, merged. A
    switch stays in the box of its lights (room_units); a unit too big for a box is split by points,
    except a light from several places with its switches (decision 2026-12-18): its travellers
    join only in its box; too many lines for a box — a warning (box_joints.set_notes)."""
    centres = [centre([ctx.anchors[here[i].id].node for i in m]) for m, _ in units]
    zones: list[list[int]] = []
    for in_zone in zone_parts(ctx, room, here, units):
        weights = [units[u][1] for u in in_zone]
        spots = [centres[u] for u in in_zone]
        for split in merge_zones(spots, weights, split_weighted(spots, weights, cap), cap):
            zone = [in_zone[k] for k in split]
            members = sorted(i for u in zone for i in units[u][0])
            travellers = sum(here[i].type in TRAVELLER_TYPES for i in members)
            if len(zone) == 1 and units[zone[0]][1] > cap and travellers < 2:
                nodes = [ctx.anchors[here[i].id].node for i in members]
                zones += [[members[k] for k in z] for z in split_points(nodes, cap)]
            else:
                zones.append(members)
    return zones


def box_feeders(
    ctx: Context, made: Sequence[tuple[JunctionBox, Sequence[ElectricalPoint]]]
) -> dict[str, JunctionBox]:
    """Which box feeds each box of a group in a room: the one nearest to the panel is fed from
    the panel (it is not in the result), every next one from the nearest box already fed that
    still has a free entry (BOX_LINES_MAX)."""
    if len(made) < 2:
        return {}
    lines = {b.id: len(part) + 1 for b, part in made}
    left = sorted(
        (b for b, _ in made),
        key=lambda b: (ctx.from_source("board", b.route).cost(b.anchor.node), b.id),
    )
    fed = [left.pop(0)]
    out: dict[str, JunctionBox] = {}
    while left:
        free = [a for a in fed if lines[a.id] < BOX_LINES_MAX] or fed
        a, b = min(
            ((a, b) for a in free for b in left),
            key=lambda ab: ((ab[0].anchor.node - ab[1].anchor.node).length(), ab[0].id, ab[1].id),
        )
        out[b.id] = a
        lines[a.id] += 1
        left.remove(b)
        fed.append(b)
    return out
