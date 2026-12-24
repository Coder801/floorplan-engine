"""Which switch turns on what: the "switch → light" link for the lighting
sheet and for lights wired in a chain without boxes (wiring.py).

The link comes from the switch's `controls` (only from the source). Without it, the link is
guessed by group and room: a switch belongs to the group of the lights it controls (CLAUDE.md
rule) and turns on the lights of its group in its room. Such a link is an assumption marked
"*": for a two-key switch the code does not know which key does what.

A light named in the `controls` of a plain switch is not guessed onto another switch: the source
said which switch turns it on, so a switch without `controls` takes the rest ("кухня / зал" in the
hall no longer takes the hall lights of the hall switch). In an
open-plan room with zones a plain switch without controls guesses only
the lights of its share of the room: its zone, and the zones with no plain switch of the group,
each light to the zone of the nearest such switch. Before, every switch of the kitchen-living
room took all its lights, the box rule "a switch and its lights in one box" made one unit of
the whole group, and it was cut into boxes by geometry, a light set into pieces. A pass
or a cross switch's `controls` claim their lights only from plain switches (a plain switch is not
guessed into a light from several places): the other pass and cross switches of its set turn on the
same lights.
"""

from __future__ import annotations

from collections.abc import Callable, Sequence
from dataclasses import dataclass
from typing import Any

from floorplan_engine.electrical.master import is_master, master_on
from floorplan_engine.electrical.switch_split import Unit, split_lights
from floorplan_engine.model.geometry import Vec, trace_contour
from floorplan_engine.model.schema import (
    LIGHT_TYPES,
    SWITCH_TYPES,
    TRAVELLER_TYPES,
    Electrical,
    ElectricalPoint,
    Plan,
    PointType,
)
from floorplan_engine.model.zones import point_spot, zone_of

# Lights a switch in one post with them turns on: a bedside switch and its lamp
POST_LIGHTS = frozenset({PointType.SCONCE, PointType.LED_OUTPUT})


@dataclass(frozen=True)
class SwitchLink:
    switch: str
    targets: tuple[str, ...]  # ids of lights, LED outputs and strips
    assumed: bool  # from group and room, not from controls


# Words in a switch label → which light it turns on (word stems, ru and uk)
KEYWORDS: tuple[tuple[tuple[str, ...], frozenset[PointType]], ...] = (
    (("бра",), frozenset({PointType.SCONCE})),
    (("підвіс", "подвес"), frozenset({PointType.PENDANT})),
    (("підсвіт", "подсвет", "led", "стрічк", "лент"), frozenset({PointType.LED_OUTPUT})),
    (
        ("стел", "потол", "точков", "основн"),
        frozenset({PointType.DOWNLIGHT, PointType.LIGHT}),
    ),
)


def _words(note: str | None) -> set[str]:
    return {w for w in (note or "").lower().replace(",", " ").split() if len(w) >= 4}


def _by_note(s: ElectricalPoint, candidates: Sequence[ElectricalPoint]) -> list[str]:
    """Lights a switch turns on according to its label: by kind ("бра" → wall lamp) or by a word
    shared with the light's label ("підсвітка кухні"). No hint gives []."""
    note = (s.note or "").lower()
    kinds: set[PointType] = set()
    for stems, types in KEYWORDS:
        if any(stem in note for stem in stems):
            kinds |= types
    words = _words(s.note)
    return [c.id for c in candidates if c.type in kinds or (words and words & _words(c.note))]


def _zone_shares(elec: Electrical, plan: Plan) -> dict[str, str]:
    """Plain switch and light ids → their share of an open-plan room: the
    zone of the switch; a light in a zone with no such switch goes to the zone of the nearest
    one (a tie — the first in electrical.yaml). Only plain switches without controls of a group,
    and only in a room where they stand in two zones or more; elsewhere nothing changes."""
    out: dict[str, str] = {}
    for room in plan.rooms:
        if not room.zones:
            continue
        contour = trace_contour(room, plan.default_wall_thickness)
        here = [p for p in elec.points if p.room == room.id and p.group]
        groups = dict.fromkeys(p.group for p in here)
        for group in groups:
            switches = [
                p
                for p in here
                if p.group == group
                and p.type is PointType.SWITCH
                and not p.controls
                and not (is_master(p) and master_on(elec))
            ]
            zone = {s.id: zone_of(room, contour, s) for s in switches}
            if len(set(zone.values())) < 2:
                continue
            spot = {s.id: point_spot(room, contour, s) for s in switches}
            for p in here:
                if p.group != group or p.type not in LIGHT_TYPES:
                    continue
                own = zone_of(room, contour, p)
                if own not in zone.values():
                    at = point_spot(room, contour, p)
                    near = min(switches, key=lambda s: (spot[s.id] - at).length())
                    own = zone[near.id]
                out[p.id] = f"{room.id}#{own}"
            out |= {sid: f"{room.id}#{z}" for sid, z in zone.items()}
    return out


def _spots(elec: Electrical, plan: Plan | None) -> dict[str, Vec]:
    """Point id → where it is on the plan (point_spot); empty without the plan."""
    if plan is None:
        return {}
    out: dict[str, Vec] = {}
    for room in plan.rooms:
        here = [p for p in elec.points if p.room == room.id]
        if not here:
            continue
        contour = trace_contour(room, plan.default_wall_thickness)
        for p in here:
            if p.wall is None and p.ceiling is None:
                continue
            if p.wall is not None and p.wall not in {seg.id for seg in contour.segments}:
                continue
            out[p.id] = point_spot(room, contour, p)
    return out


def _by_post(s: ElectricalPoint, candidates: Sequence[ElectricalPoint]) -> list[str]:
    """Wall lamps and LED outputs in the post of the switch (same wall and offset): a switch by
    the bed with its lamp above. Only a plain switch on a wall."""
    if s.type is not PointType.SWITCH or s.wall is None:
        return []
    return [
        c.id
        for c in candidates
        if c.type in POST_LIGHTS and c.room == s.room and c.wall == s.wall and c.offset == s.offset
    ]


def _split(
    group: list[tuple[ElectricalPoint, list[ElectricalPoint]]],
    taken: set[str],
    spot: dict[str, Vec],
) -> list[SwitchLink]:
    """The switches of one share without a hint split the lights left after the hinted ones
    (switch_split); the pass and cross switches of the share are one set and get one piece. A
    pass switch joining a set named in controls (its candidates hold that set's lights) takes
    every light it may, as before. Nothing left — all candidates, as before."""
    out: list[SwitchLink] = []
    rest = {s.id: [c for c in cs if c.id not in taken] or cs for s, cs in group}
    members: list[list[ElectricalPoint]] = []
    travellers: list[ElectricalPoint] = []
    for s, _ in group:
        if s.type in TRAVELLER_TYPES:
            travellers.append(s)
            if len(travellers) == 1:
                members.append(travellers)
        else:
            members.append([s])
    units = [
        Unit(
            keys=sum(s.keys * s.count for s in m) if m is not travellers else 1,
            spots=tuple(spot[s.id] for s in m if s.id in spot),
            eligible=frozenset(c.id for s in m for c in rest[s.id]),
        )
        for m in members
    ]
    lights = list({c.id: c for s, _ in group for c in rest[s.id]}.values())
    shares = split_lights(units, lights, spot) if len(units) > 1 else [tuple(c.id for c in lights)]
    for m, share in zip(members, shares, strict=True):
        for s in m:
            mine = tuple(c for c in share if c in {x.id for x in rest[s.id]})
            out.append(SwitchLink(s.id, mine or tuple(c.id for c in rest[s.id]), True))
    return out


def switch_links(elec: Electrical, plan: Plan | None) -> list[SwitchLink]:
    """What each switch turns on. From controls, as is. Otherwise an assumption: the lights of its
    group in its room; if the switch label hints at a kind or a shared word ("бра", "стеля",
    "підсвітка кухні"), only those lights, and a plain switch in one post with wall lamps of its
    group (same wall and offset) turns on those lamps. Switches without a hint split whatever the
    hinted ones did not take, each light to one of them (_split; if everything is taken, all
    lights of the group). Lights named in the controls of a plain switch are left out, unless
    nothing else is left.
    A switch whose group has no light in its room (by the door outside)
    takes, by the same rules, the lights of its group in the rooms with no switch of that group:
    the wiring taps it into the box of those lights (wiring_links.group_links). In a room with
    zones a plain switch takes only its share of the room (_zone_shares);
    plan None (a wiring built by hand in a test) — rooms without zones, split in file order.
    No controls and no group: nothing; the master switch (master.py) drives the panel, not a light.
    A link is never invented."""
    out: list[SwitchLink] = []
    pending: dict[tuple[str, str], list[tuple[ElectricalPoint, list[ElectricalPoint]]]] = {}
    claimed: dict[tuple[str, str], set[str]] = {}
    switched_rooms = {(p.group, p.room) for p in elec.points if p.type in SWITCH_TYPES}
    # Lights a plain switch turns on by the source: not guessed onto another
    named = {c for s in elec.points if s.type is PointType.SWITCH for c in s.controls}
    # A plain switch neither takes the lights a pass or a cross switch names: they belong to that
    # set; a pass switch without controls still may
    in_sets = {c for s in elec.points if s.type in TRAVELLER_TYPES for c in s.controls}
    shares = _zone_shares(elec, plan) if plan is not None else {}
    spot = _spots(elec, plan)
    for s in elec.points:
        if s.type not in SWITCH_TYPES:
            continue
        if s.controls:
            out.append(SwitchLink(s.id, tuple(s.controls), False))
            continue
        if s.group is None or (is_master(s) and master_on(elec)):
            continue  # the master switch drives the panel contactor, not a light
        candidates = [
            p
            for p in elec.points
            if p.type in LIGHT_TYPES and p.group == s.group and p.room == s.room
        ]
        scope = s.room
        if not candidates:  # outside the door: the lights of rooms with no switch of the group
            scope = ""
            candidates = [
                p
                for p in elec.points
                if p.type in LIGHT_TYPES
                and p.group == s.group
                and (p.group, p.room) not in switched_rooms
            ]
        taken = named | in_sets if s.type is PointType.SWITCH else named
        candidates = [c for c in candidates if c.id not in taken] or candidates
        share = shares.get(s.id)
        if share is not None:  # its share of an open-plan room
            mine = [c for c in candidates if shares.get(c.id) == share]
            if mine:
                candidates, scope = mine, share
        hinted = _by_note(s, candidates) or _by_post(s, candidates)
        if hinted:
            out.append(SwitchLink(s.id, tuple(hinted), True))
            claimed.setdefault((s.group, scope), set()).update(hinted)
        elif candidates:
            pending.setdefault((s.group, scope), []).append((s, candidates))
    for key, group in pending.items():
        # A pass switch joining a set named in controls takes all it may, apart from the split
        joining = [
            (s, cs) for s, cs in group if s.type in TRAVELLER_TYPES and in_sets & {c.id for c in cs}
        ]
        for s, cs in joining:
            out.append(SwitchLink(s.id, tuple(c.id for c in cs), True))
        rest = [(s, cs) for s, cs in group if (s, cs) not in joining]
        if rest:
            out.extend(_split(rest, claimed.get(key, set()), spot))
    order = {p.id: k for k, p in enumerate(elec.points)}
    return sorted(out, key=lambda lk: order[lk.switch])


def pass_sets(
    switches: Sequence[ElectricalPoint], on: dict[str, list[str]]
) -> list[list[ElectricalPoint]]:
    """Pass and cross switches that share a light are one set (light from
    three places and more — pass switches at the ends, cross ones between them): fed one after
    another, the lights after the last. Order inside a set — traveller_order."""
    sets: list[list[ElectricalPoint]] = []
    for s in (s for s in switches if s.type in TRAVELLER_TYPES):
        mine = set(on[s.id])
        joined = [g for g in sets if mine & {t for x in g for t in on[x.id]}]
        merged = [x for g in joined for x in g] + [s]
        sets = [g for g in sets if g not in joined] + [merged]
    return sets


def traveller_order(
    g: Sequence[ElectricalPoint], key: Callable[[ElectricalPoint], Any]
) -> list[ElectricalPoint]:
    """A set of pass_sets in wiring order: the first pass switch by key (A), the cross switches
    by key, then the other pass switches (B). Only pass switches — by key, as before."""
    passes = sorted((s for s in g if s.type is PointType.PASS_SWITCH), key=key)
    crosses = sorted((s for s in g if s.type is PointType.CROSS_SWITCH), key=key)
    return passes[:1] + crosses + passes[1:]


def chain_ok(g: Sequence[ElectricalPoint]) -> bool:
    """A set of switches wires as a light from several places: exactly two pass switches, any
    number of cross ones."""
    return len(g) > 1 and sum(s.type is PointType.PASS_SWITCH for s in g) == 2


def cross_needed(g: Sequence[ElectricalPoint]) -> bool:
    """Three pass switches or more on one light and no cross one: the middle ones must be cross
    switches."""
    return sum(s.type is PointType.PASS_SWITCH for s in g) > 2 and not any(
        s.type is PointType.CROSS_SWITCH for s in g
    )
