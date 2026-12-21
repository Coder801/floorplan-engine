"""Which switch turns on what (decision 2026-10-28): the "switch → light" link for the lighting
sheet and for lights wired in a chain without boxes (wiring.py).

The link comes from the switch's `controls` (only from the source). Without it, the link is
guessed by group and room: a switch belongs to the group of the lights it controls (CLAUDE.md
rule) and turns on the lights of its group in its room. Such a link is an assumption marked
"*": for a two-key switch the code does not know which key does what.

A light named in the `controls` of a plain switch is not guessed onto another switch (decision
2026-12-09): the source said which switch turns it on, so a switch without `controls` takes the
rest ("кухня / зал" in the hall no longer takes the hall lights of the hall switch). In an
open-plan room with zones (decision 2026-12-21) a plain switch without controls guesses only
the lights of its share of the room: its zone, and the zones with no plain switch of the group,
each light to the zone of the nearest such switch. Before, every switch of the kitchen-living
room took all its lights, the box rule "a switch and its lights in one box" made one unit of
the whole group, and it was cut into boxes by geometry, a light set into pieces. A pass
or a cross switch's `controls` claim their lights only from plain switches (decision
2026-12-18: a plain switch is not guessed into a light from several places): the other pass
and cross switches of its set turn on the same lights.
"""

from __future__ import annotations

from collections.abc import Callable, Sequence
from dataclasses import dataclass
from typing import Any

from floorplan_engine.electrical.master import is_master, master_on
from floorplan_engine.model.geometry import trace_contour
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
    """Plain switch and light ids → their share of an open-plan room (decision 2026-12-21): the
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


def switch_links(elec: Electrical, plan: Plan | None) -> list[SwitchLink]:
    """What each switch turns on. From controls, as is. Otherwise an assumption: the lights of its
    group in its room; if the switch label hints at a kind or a shared word ("бра", "стеля",
    "підсвітка кухні"), only those lights; switches without a hint take whatever the hinted ones
    did not take (and if everything is taken, all lights of the group). Lights named in the
    controls of a plain switch are left out, unless nothing else is left (decision 2026-12-09).
    A switch whose group has no light in its room (by the door outside, decision 2026-11-28)
    takes, by the same rules, the lights of its group in the rooms with no switch of that group:
    the wiring taps it into the box of those lights (wiring_links.group_links). In a room with
    zones a plain switch takes only its share of the room (_zone_shares, decision 2026-12-21);
    plan None (a wiring built by hand in a test) — rooms without zones.
    No controls and no group: nothing; the master switch (master.py) drives the panel, not a light.
    A link is never invented."""
    out: list[SwitchLink] = []
    pending: list[tuple[ElectricalPoint, str, list[ElectricalPoint]]] = []
    claimed: dict[tuple[str, str], set[str]] = {}
    switched_rooms = {(p.group, p.room) for p in elec.points if p.type in SWITCH_TYPES}
    # Lights a plain switch turns on by the source (decision 2026-12-09): not guessed onto another
    named = {c for s in elec.points if s.type is PointType.SWITCH for c in s.controls}
    # A plain switch neither takes the lights a pass or a cross switch names (decision
    # 2026-12-18): they belong to that set; a pass switch without controls still may
    in_sets = {c for s in elec.points if s.type in TRAVELLER_TYPES for c in s.controls}
    shares = _zone_shares(elec, plan) if plan is not None else {}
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
        if share is not None:  # its share of an open-plan room (decision 2026-12-21)
            mine = [c for c in candidates if shares.get(c.id) == share]
            if mine:
                candidates, scope = mine, share
        hinted = _by_note(s, candidates)
        if hinted:
            out.append(SwitchLink(s.id, tuple(hinted), True))
            claimed.setdefault((s.group, scope), set()).update(hinted)
        elif candidates:
            pending.append((s, scope, candidates))
    for s, scope, candidates in pending:
        taken = claimed.get((s.group or "", scope), set())
        rest = [c.id for c in candidates if c.id not in taken] or [c.id for c in candidates]
        out.append(SwitchLink(s.id, tuple(rest), True))
    order = {p.id: k for k, p in enumerate(elec.points)}
    return sorted(out, key=lambda lk: order[lk.switch])


def pass_sets(
    switches: Sequence[ElectricalPoint], on: dict[str, list[str]]
) -> list[list[ElectricalPoint]]:
    """Pass and cross switches that share a light are one set (decision 2026-12-18: light from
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
