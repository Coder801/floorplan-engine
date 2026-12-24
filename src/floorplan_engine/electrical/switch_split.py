"""Several switches of one share of a room, none of them told by the source what it turns on:
the lights are split between them, each light to one switch (switch_links).

Before, every such switch took all the lights of its group in the room: five switches of a hall
turned on the same five lamps, and a plain switch shared its lamps with a pass pair, which no
wiring can do. The split is still a guess (the link stays assumed, and the question "which key
turns on what" stays open), but a guess the crew can wire.

The lights fall into pieces by kind (ceiling lights, pendants, wall lamps, LED outputs); while there
are fewer pieces than switches, the biggest piece is cut at its widest gap on the plan (without the
plan — in half, in file order). Each switch, in file order, first takes the nearest piece; the
pieces left go to the nearest switch with a free key, or to the nearest one. A switch left with
no piece (more switches than lights) shares the nearest one.
"""

from __future__ import annotations

from collections.abc import Mapping, Sequence
from dataclasses import dataclass

from floorplan_engine.model.geometry import Vec
from floorplan_engine.model.schema import ElectricalPoint, PointType

# Kinds of light that go to one key, in this order
KINDS: tuple[frozenset[PointType], ...] = (
    frozenset({PointType.DOWNLIGHT, PointType.LIGHT}),
    frozenset({PointType.PENDANT}),
    frozenset({PointType.SCONCE}),
    frozenset({PointType.LED_OUTPUT}),
)


@dataclass(frozen=True)
class Unit:
    """Who gets a share: one plain switch, or the pass and cross switches of one set."""

    keys: int  # keys of a plain switch times its count; 1 for a set
    spots: tuple[Vec, ...]  # where its switches are; empty without the plan
    eligible: frozenset[str]  # the lights it may turn on


def _kind(p: ElectricalPoint) -> int:
    return next((k for k, kinds in enumerate(KINDS) if p.type in kinds), len(KINDS))


def _cut(piece: list[ElectricalPoint], spot: Mapping[str, Vec]) -> list[list[ElectricalPoint]]:
    """A piece in two: at the widest gap along its longer side on the plan, or in half."""
    if not all(p.id in spot for p in piece):
        half = len(piece) // 2
        return [piece[:half], piece[half:]]
    xs = [spot[p.id].x for p in piece]
    ys = [spot[p.id].y for p in piece]
    axis = 0 if max(xs) - min(xs) >= max(ys) - min(ys) else 1
    line = sorted(piece, key=lambda p: (spot[p.id].as_tuple()[axis], piece.index(p)))
    at = [spot[p.id].as_tuple()[axis] for p in line]
    gap = max(range(1, len(line)), key=lambda k: (at[k] - at[k - 1], -k))
    order = {p.id: k for k, p in enumerate(piece)}
    return [sorted(part, key=lambda p: order[p.id]) for part in (line[:gap], line[gap:])]


def _pieces(
    units: Sequence[Unit], lights: Sequence[ElectricalPoint], spot: Mapping[str, Vec]
) -> list[list[ElectricalPoint]]:
    by: dict[tuple[int, tuple[int, ...]], list[ElectricalPoint]] = {}
    for p in lights:
        who = tuple(k for k, u in enumerate(units) if p.id in u.eligible)
        by.setdefault((_kind(p), who), []).append(p)
    pieces = [by[key] for key in sorted(by)]
    while len(pieces) < len(units):
        big = max(range(len(pieces)), key=lambda k: (len(pieces[k]), -k))
        if len(pieces[big]) < 2:
            break
        pieces[big : big + 1] = _cut(pieces[big], spot)
    return pieces


def _distance(u: Unit, piece: Sequence[ElectricalPoint], spot: Mapping[str, Vec]) -> float:
    far = [(a - spot[p.id]).length() for a in u.spots for p in piece if p.id in spot]
    return min(far, default=0.0)


def split_lights(
    units: Sequence[Unit], lights: Sequence[ElectricalPoint], spot: Mapping[str, Vec]
) -> list[tuple[str, ...]]:
    """The lights of each unit, in the order of `lights`; every light goes to one unit."""
    pieces = _pieces(units, lights, spot)

    def fits(u: Unit, piece: Sequence[ElectricalPoint]) -> bool:
        return all(p.id in u.eligible for p in piece)

    mine: list[list[int]] = [[] for _ in units]
    free = list(range(len(pieces)))
    for k, u in enumerate(units):  # each switch first takes the nearest piece
        can = [j for j in free if fits(u, pieces[j])]
        if can:
            j = min(can, key=lambda j: (_distance(u, pieces[j], spot), j))
            mine[k].append(j)
            free.remove(j)
    for j in free:  # the rest — to the nearest switch with a free key, or to the nearest one
        can = [k for k, u in enumerate(units) if fits(u, pieces[j])]
        room = [k for k in can if len(mine[k]) < units[k].keys] or can
        k = min(room, key=lambda k: (_distance(units[k], pieces[j], spot), k))
        mine[k].append(j)
    for k, u in enumerate(units):  # more switches than lights: share the nearest piece
        if not mine[k]:
            can = [j for j in range(len(pieces)) if fits(u, pieces[j])]
            if can:
                mine[k].append(min(can, key=lambda j: (_distance(u, pieces[j], spot), j)))
    order = {p.id: n for n, p in enumerate(lights)}
    return [
        tuple(sorted((p.id for j in js for p in pieces[j]), key=order.__getitem__)) for js in mine
    ]
