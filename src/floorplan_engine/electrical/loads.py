"""Panel groups: group load and current from the point power (point_loads.py), group breaker
(from the model or by kind: lighting 10 A, sockets 16 A, heavy loads by current, no more than
the cable can carry, ratings.py), an overloaded group is split into lines on the panel (QF8 →
QF8, QF8.2). Supply 230 V, single or
three phases (`panel.phases`); on three phases one appliance from THREE_PHASE_W (a cooktop, an
electric boiler) goes on all three, its current is per phase, its cable five cores; which phase
the other groups take is electrical/phases.py.

What the backup bus carries by default: lighting, kitchen sockets and the loads RESERVE_NOTE
names; its design peak is point_loads.backup_peak.

Leakage protection 30 mA by scheme (decisions 2026-10-27, 2026-11-16): which group is protected
is `rcd_of`, which of them sit under a shared RCD of their bus, and under which, is
`shared_rcd_key`. rcd from the model (`groups.<QF>.rcd`) always wins. Otherwise:
- premium: every group on its own RCBO;
- standard: lighting (a wet room's too, a bathroom fan on the line too) on plain breakers; a wet
  group (sockets or outputs in a wet room), a group with a water appliance wherever it stands
  (washer, dryer, dishwasher, boiler: WATER) and a three-phase group on their own RCBOs; the
  other power groups on breakers under shared RCDs of the bus, up to three: floor heating
  ("floor"), the sockets of the private zone ("private": bedrooms, a nursery, a study, a
  walk-in closet, PRIVATE_NAME) and of the public zone ("public": kitchen, living room, hall,
  loggia — everything else); the zone of a group is by the first room of its points in model
  order (`group_zone`); lighting with an rcd in the model keeps its own RCBO;
- economy: wet groups and floor heating under one shared RCD ("wet"), the rest without one.
Floor heating (a controller or a "тёплый пол" note) is protected in every scheme and room
(IEC 60364-7-753). A three-phase group never goes under a single-phase shared RCD: its RCBO is
3P+N."""

from __future__ import annotations

import re
from collections.abc import Sequence
from dataclasses import dataclass, replace
from enum import StrEnum
from re import Pattern
from typing import Literal

from floorplan_engine.electrical.groups import (
    LIGHT,
    LOW,
    composed_purpose,
    group_key,
    tell_apart,
)
from floorplan_engine.electrical.master import master_on
from floorplan_engine.electrical.point_loads import (
    FLOOR_HEATING,
    KEEP_ON,
    WATER,
    Load,
    point_load,
    point_loads,
)
from floorplan_engine.electrical.ratings import (
    CABLE_LIMITS,
    COS_PHI,
    LIGHT_A,
    SOCKETS_A,
    VOLTAGE,
    cable_for,
    cable_section,
    current,
    parse_breaker,
    rating_for,
)
from floorplan_engine.model.schema import (
    SWITCH_TYPES,
    Electrical,
    ElectricalPoint,
    PanelScheme,
    Plan,
    PointType,
)
from floorplan_engine.model.texts import Language
from floorplan_engine.model.zones import point_places

THREE_PHASE_W = 5000.0  # from this power one appliance goes on three phases, if the flat has them
RCD_30 = "30 мА"  # leakage protection the code sets by scheme
# What the backup bus carries by default: lighting, kitchen sockets and these loads (by note)
RESERVE_NOTE = re.compile(r"холодил|котел|котёл|котл|роутер|насос|ворот|домофон", re.IGNORECASE)
KITCHEN = re.compile(r"кух", re.IGNORECASE)
# Wet zone by name when room.yaml has no wet: true (assumption)
WET_NAME = re.compile(r"санв|сануз|ванн|душ|пральн|прачеч|постироч", re.IGNORECASE)
# Private zone by room name (standard, decision 2026-11-16): bedrooms, a nursery, a study, a
# walk-in closet; everything else (kitchen, living room, hall, loggia) is the public zone
PRIVATE_NAME = re.compile(r"спальн|дитяч|детск|кабінет|кабинет|гардероб", re.IGNORECASE)
Zone = Literal["private", "public"]
# Shared RCDs of a bus in the order they stand on the panel (shared_rcd_key)
SHARED_RCD_KEYS = ("wet", "floor", "private", "public")
# Inrush current: such a group gets curve C even in premium
MOTOR = re.compile(r"кондиц|кондиціон|насос|ворот|компрес", re.IGNORECASE)


def phases_of(elec: Electrical) -> int:
    """Phases of the supply: unset is one (an assumption, panel_questions asks)."""
    return elec.panel.phases or 1


class Kind(StrEnum):
    LIGHT = "light"
    SOCKETS = "sockets"
    HEAVY = "heavy"


@dataclass(frozen=True)
class Breaker:
    curve: str
    rating: int
    assumed: bool  # chosen by code, not from the model

    @property
    def label(self) -> str:
        return f"{self.curve}{self.rating}"


@dataclass(frozen=True)
class PanelGroup:
    group: str
    kind: Kind
    purpose: str
    purpose_assumed: bool
    loads: tuple[Load, ...]
    cable: str  # group cable types, comma-separated; without one in the model the assumed type
    section: float | None  # smallest cross-section, model or assumed cable; None: unreadable
    breaker: Breaker
    rcd: str | None  # "30 мА": RCBO or behind an RCD
    wet: bool
    reserved: bool
    split_of: str | None = None  # line of an overloaded group split on the panel
    phase: str | None = None  # L1, L2, L3 or 3P on a three-phase panel (phases.py); None on one
    master: bool = False  # cut by the master switch (behind its contactor)
    cable_assumed: bool = False  # cable type not in the model: assumed_mark, as the wiring lays it
    rcd_from_model: bool = False  # rcd is `groups.<QF>.rcd`, not set by the scheme
    heating: bool = False  # floor heating: a controller or a "тёплый пол" note
    water: bool = False  # an appliance with water on the group (WATER), wherever it stands
    zone: Zone | None = None  # private or public zone, by the first room (group_zone)

    @property
    def three_phase(self) -> bool:
        return self.phase == "3P"

    @property
    def power(self) -> float:
        return sum(ld.power for ld in self.loads)

    @property
    def current(self) -> float:
        """Design current; on three phases per phase."""
        return current(self.power) / (3 if self.three_phase else 1)

    @property
    def assumed(self) -> bool:
        return any(ld.assumed for ld in self.loads)


def is_three_phase(elec: Electrical, group: str, loads: Sequence[Load]) -> bool:
    """A group on all three phases: only with a three-phase supply; the phase of the group in the
    model (3P), or one appliance of THREE_PHASE_W and more."""
    if phases_of(elec) != 3:
        return False
    info = elec.groups.get(group.split(".")[0])
    if info is not None and info.phase is not None:
        return info.phase == "3P"
    return len(loads) == 1 and loads[0].power >= THREE_PHASE_W


def heavy_cable(elec: Electrical, group: str, points: Sequence[ElectricalPoint]) -> str | None:
    """Cable for a group with a heavy load and no type in the model, to match the breaker the
    code picks for it (assumption): on three phases five cores and the current per phase; None
    without a heavy load."""
    loads = point_loads(points)
    if not any(ld.heavy for ld in loads):
        return None
    amps_ = current(sum(ld.power for ld in loads))
    if is_three_phase(elec, group, loads):
        return cable_for(rating_for(amps_ / 3), cores=5)
    return cable_for(rating_for(amps_))


# Cable type for a group without one in the model (assumption): the wiring lays it and the panel
# table shows it with "*"
POWER_TYPES = frozenset({PointType.SOCKET, PointType.OUTLET})
# A power cable by default: sockets, outputs and floor heating (its controller is no socket: it
# never goes in a daisy chain, so it is not in POWER_TYPES)
_POWER_MARK_TYPES = POWER_TYPES | {PointType.THERMOSTAT}
LOW_TYPES = frozenset({PointType.DATA, PointType.TV})  # low-voltage
DEFAULT_MARK = {"power": "3x2.5", "light": "3x1.5", "data": "UTP cat.6", "tv": "RG-6"}


def assumed_mark(elec: Electrical, group: str, points: Sequence[ElectricalPoint]) -> str:
    """Cable type of a group by its points: low-voltage, light, sockets, or a heavy load."""
    if all(p.type in LOW_TYPES for p in points):
        return DEFAULT_MARK["tv" if all(p.type is PointType.TV for p in points) else "data"]
    if not any(p.type in _POWER_MARK_TYPES for p in points) or lighting_line(points):
        return DEFAULT_MARK["light"]
    return heavy_cable(elec, group, points) or DEFAULT_MARK["power"]


MINOR_W = 200.0  # W: a fan or a hood on a lighting line does not make it a socket line
_MINOR_TYPES = frozenset({PointType.OUTLET, PointType.FAN}) | SWITCH_TYPES


def lighting_line(points: Sequence[ElectricalPoint]) -> bool:
    """A lighting group with small appliance outputs on it (decision 2026-11-13): it has lights,
    and everything else that draws power is an output or a switch of at most MINOR_W (a bathroom
    fan, a hood). It stays lighting: light cable, light breaker, light colour. A socket never
    counts: what gets plugged into it is unknown."""
    loads = {p.id: ld for p in points if (ld := point_load(p, p.room, "ru")) is not None}
    lit = [p for p in points if p.id in loads and p.type in LIGHT]
    rest = [p for p in points if p.id in loads and p.type not in LIGHT]
    return bool(lit) and all(
        p.type in _MINOR_TYPES and loads[p.id].power <= MINOR_W and not loads[p.id].heavy
        for p in rest
    )


def _kind(points: Sequence[ElectricalPoint], loads: Sequence[Load], section: float | None) -> Kind:
    if any(ld.heavy for ld in loads) or (section is not None and section >= 4):
        return Kind.HEAVY
    powered = {p.id for p in points} & {ld.point for ld in loads}
    if powered and all(p.type in LIGHT for p in points if p.id in powered):
        return Kind.LIGHT
    if lighting_line(points):  # lights with a fan or a hood on the line
        return Kind.LIGHT
    return Kind.SOCKETS


def heavy_groups(elec: Electrical) -> frozenset[str]:
    """Groups with a heavy load (from HEAVY_W: a hob, an oven, a boiler…): their lines go on
    their own, not in a stack with other cables (decision 2026-12-14, docs/mounting.md)."""
    return frozenset(
        p.group
        for p in elec.points
        if p.group and (ld := point_load(p, p.room, "ru")) is not None and ld.heavy
    )


def group_kind(elec: Electrical, group: str) -> Kind | None:
    """Kind of a model group, as the panel sees the whole group (before splitting into lines);
    None for a low-voltage group, which is not in the panel."""
    points = [p for p in elec.points if p.group == group]
    if points and all(p.type in LOW for p in points):
        return None
    loads = point_loads(points)
    sections = [
        s for c in elec.cables if c.group == group and (s := cable_section(c.cable)) is not None
    ]
    return _kind(points, loads, min(sections) if sections else None)


def socket_groups(elec: Electrical) -> frozenset[str]:
    """Groups of the sockets kind (group_kind): at most bundles.SOCKET_STACK_MAX of their lines
    lie in one stack on a pad (decision 2026-12-21, docs/mounting.md)."""
    groups = {p.group for p in elec.points if p.group}
    return frozenset(g for g in groups if group_kind(elec, g) is Kind.SOCKETS)


def _breaker(kind: Kind, amps_: float, section: float | None, curve: str) -> Breaker:
    """Breaker by group kind, but no larger than recommended for the cable."""
    rating = {Kind.LIGHT: LIGHT_A, Kind.SOCKETS: SOCKETS_A}.get(kind) or rating_for(amps_)
    if section is not None and section in CABLE_LIMITS:
        rating = min(rating, CABLE_LIMITS[section][0])
    return Breaker(curve, rating, True)


def split_loads(loads: Sequence[Load], capacity: float) -> list[list[Load]]:
    """Loads split into lines of at most capacity W: largest first, each into the first line with
    room left (order inside a line follows the model)."""
    lines: list[list[Load]] = []
    for ld in sorted(loads, key=lambda x: -x.power):
        line = next((ln for ln in lines if sum(x.power for x in ln) + ld.power <= capacity), None)
        if line is None:
            lines.append([ld])
        else:
            line.append(ld)
    order = {ld.point: k for k, ld in enumerate(loads)}
    return [sorted(ln, key=lambda x: order[x.point]) for ln in lines]


def _wet_group(points: Sequence[ElectricalPoint], wet_rooms: set[str]) -> bool:
    """Sockets or outputs in a wet room: the group needs an RCD."""
    return any(
        p.room in wet_rooms and p.type in (PointType.SOCKET, PointType.OUTLET, PointType.FAN)
        for p in points
    )


def _noted(points: Sequence[ElectricalPoint], rx: Pattern[str]) -> bool:
    """Some point's note matches rx."""
    return any(p.note and rx.search(p.note) for p in points)


def _floor_heating_group(points: Sequence[ElectricalPoint]) -> bool:
    """A floor heating controller, or a point named floor heating by its note."""
    return any(
        p.type is PointType.THERMOSTAT or bool(p.note and FLOOR_HEATING.search(p.note))
        for p in points
    )


def group_zone(points: Sequence[ElectricalPoint], places: dict[str, str]) -> Zone | None:
    """Zone of a group by the first room (or zone) of its points in model order: private for a
    bedroom, nursery, study or walk-in closet (PRIVATE_NAME), public for the rest — a hall or a
    corridor is always public, even when it serves the bedrooms. None without points."""
    if not points:
        return None
    return "private" if PRIVATE_NAME.search(places[points[0].id]) else "public"


def rcd_of(
    scheme: PanelScheme,
    kind: Kind,
    points: Sequence[ElectricalPoint],
    wet: bool,
    model: str | None,
) -> str | None:
    """Leakage protection of a group (see the module): from the model as is; premium protects
    every group, standard every group but lighting; economy only a wet group and floor heating
    (which is protected in every scheme)."""
    if model:
        return model
    heating = _floor_heating_group(points)
    if scheme == "standard" and kind is Kind.LIGHT and not heating:
        return None
    if scheme != "economy" or wet or heating:
        return RCD_30
    return None


def shared_rcd_key(scheme: PanelScheme, g: PanelGroup) -> str | None:
    """Which shared RCD of its bus the group sits under (SHARED_RCD_KEYS), None on its own RCBO
    or breaker: in economy every protected group under the one "wet" RCD; in standard a dry
    group without a water appliance — floor heating under "floor", the other power groups under
    the RCD of their zone ("private", "public"); never a group with an rcd from the model, a
    three-phase group (its RCBO is 3P+N), and never in premium."""
    if g.rcd is None or g.three_phase:
        return None
    if scheme == "economy":
        return "wet"
    if scheme != "standard" or g.rcd_from_model or g.wet or g.water:
        return None
    if g.heating:
        return "floor"
    return g.zone or "public"


def panel_groups(
    plan: Plan, elec: Electrical, scheme: PanelScheme, backup: bool
) -> list[PanelGroup]:
    panel = _Panel(
        elec,
        scheme,
        backup,
        plan.language,
        point_places(plan, elec.points),
        {r.id for r in plan.rooms if r.wet or WET_NAME.search(r.name)},
    )
    names = {p.group for p in elec.points if p.group} | {c.group for c in elec.cables if c.group}
    out: list[PanelGroup] = []
    for g in sorted(names, key=group_key):
        points = [p for p in elec.points if p.group == g]
        if points and all(p.type in LOW for p in points):
            continue  # low-voltage: not in the panel
        out += panel.lines(panel.group(g, points), points)
    by_id = {p.id: p for p in elec.points}
    told = tell_apart(
        [(g.purpose, g.purpose_assumed, [by_id[ld.point] for ld in g.loads]) for g in out]
    )
    return [replace(g, purpose=t) for g, t in zip(out, told, strict=True)]


@dataclass(frozen=True)
class _Panel:
    """What every group of the panel needs: the model, the scheme, the places of the points."""

    elec: Electrical
    scheme: PanelScheme
    backup: bool
    lang: Language
    places: dict[str, str]  # point id → its zone or room name (point_places)
    wet_rooms: set[str]

    def group(self, g: str, points: Sequence[ElectricalPoint]) -> PanelGroup:
        """A model group as a whole: its loads, cable, breaker, protection and buses."""
        elec, places = self.elec, self.places
        loads = [ld for p in points if (ld := point_load(p, places[p.id], self.lang)) is not None]
        marks = sorted({c.cable for c in elec.cables if c.group == g})
        # No cable in the model: the one the wiring lays (an assumption, "*" in the tables) is
        # the cable of the group all the same — the breaker is checked against it too
        cable = ", ".join(marks) or assumed_mark(elec, g, points)
        sections = [s for m in marks or [cable] if (s := cable_section(m)) is not None]
        section = min(sections) if sections else None
        kind = _kind(points, loads, section)
        three = is_three_phase(elec, g, loads)
        info = elec.groups.get(g)
        parsed = parse_breaker(info.breaker) if info is not None and info.breaker else None
        curve = "B" if self.scheme == "premium" and not _noted(points, MOTOR) else "C"
        breaker = (
            Breaker(parsed[0], parsed[1], False)
            if parsed is not None
            else _breaker(
                kind, current(sum(ld.power for ld in loads)) / (3 if three else 1), section, curve
            )
        )
        wet = _wet_group(points, self.wet_rooms)
        model_rcd = info.rcd if info is not None and info.rcd else None
        purpose = info.name if info is not None and info.name else None
        return PanelGroup(
            g,
            kind,
            purpose or composed_purpose(points, places, self.lang),
            purpose is None,
            tuple(loads),
            cable,
            section,
            breaker,
            rcd_of(self.scheme, kind, points, wet, model_rcd),
            wet,
            self.reserved(g, points, kind, three),
            phase="3P" if three else None,
            cable_assumed=not marks,
            rcd_from_model=model_rcd is not None,
            heating=_floor_heating_group(points),
            water=_noted(points, WATER),
            zone=group_zone(points, places),
            master=self.master(g, points),
        )

    def reserved(self, g: str, points: Sequence[ElectricalPoint], kind: Kind, three: bool) -> bool:
        """On the backup bus: the groups of `panel.reserve`, else lighting, kitchen sockets and
        the loads RESERVE_NOTE names. A three-phase appliance is never on the backup bus: the
        backup source has one phase."""
        if not self.backup or three:
            return False
        reserve = set(self.elec.panel.reserve)
        if reserve:
            return g in reserve
        kitchen = kind is Kind.SOCKETS and any(KITCHEN.search(self.places[p.id]) for p in points)
        return kind is Kind.LIGHT or kitchen or _noted(points, RESERVE_NOTE)

    def master(self, g: str, points: Sequence[ElectricalPoint]) -> bool:
        """Cut by the master switch: the groups of `panel.master_off`, else every group with no
        load KEEP_ON names."""
        if not master_on(self.elec):
            return False
        master_off = set(self.elec.panel.master_off)
        return g in master_off if master_off else not _noted(points, KEEP_ON)

    def lines(self, base: PanelGroup, points: Sequence[ElectricalPoint]) -> list[PanelGroup]:
        """The group, or its lines on the panel when it is overloaded: each with its own breaker
        of the same rating (a question)."""
        breaker = base.breaker
        capacity = breaker.rating * VOLTAGE * COS_PHI * (3 if base.three_phase else 1)
        lines = split_loads(base.loads, capacity)
        if base.current <= breaker.rating or len(lines) < 2:
            return [base]
        by_id = {p.id: p for p in points}
        out: list[PanelGroup] = []
        for k, line in enumerate(lines, 1):
            pts = [by_id[ld.point] for ld in line]
            out.append(
                replace(
                    base,
                    group=base.group if k == 1 else f"{base.group}.{k}",
                    kind=_kind(pts, line, base.section),
                    purpose=composed_purpose(pts, self.places, self.lang)
                    if k > 1 or base.purpose_assumed
                    else base.purpose,
                    purpose_assumed=k > 1 or base.purpose_assumed,
                    loads=tuple(line),
                    split_of=base.group,
                    breaker=replace(breaker, assumed=breaker.assumed or k > 1),
                    water=_noted(pts, WATER),
                    zone=group_zone(pts, self.places),
                )
            )
        return out
