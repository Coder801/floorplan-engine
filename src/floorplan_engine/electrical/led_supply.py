"""LED outputs by calculation (decision 2026-12-21, docs/led.md; before it — supplies in the panel
only, 2026-11-13): for every LED output its strips, their class, the supply and the low-voltage
line from the supply to the strips, in either led_supply mode. Model only, no drawing.

- An LED output feeds the strips of its room (`led_strips`): a strip on the same wall as an
  output goes to the nearest output on that wall, the rest to the first output of the room.
  An output with no strip in the model gets STRIP_DEFAULT_M metres (assumption: the designer
  did not describe the strip).
- Strip class (model/led_catalog.py): `kind`, `voltage`, `w_per_m` of the strip from the source;
  without `kind` — by the rule (an output under the ceiling — the bright COB, otherwise the
  furniture one, 24 V unless the source says 12 V), marked `kind_assumed`. The output `power`
  from the source beats the strips: it is shared between them by length.
- The supply: at every LED output. With led_supply "board" (and a panel and a group) — in the
  LED box under the main panel (panel.LedBox), fed by the breaker of the output's group, with a
  low-voltage line routed from the panel (wiring runs with Run.led); otherwise at the strip, at
  the output point (`room`), fed by 230 V from the output. Rating — the smallest of the series of
  its place (led_catalog.PSU_SERIES) loaded to at most 1 / PSU_MARGIN; a load above the largest
  gets the largest one and a remark. The strips of one output are on one supply, at the voltage
  of its first strip (strips of another voltage — a warning of the electrical check).
- Feed of a strip: up to `feed_m` of its class from the end nearest to the output; up to two such
  lengths from both ends (the second wire runs along the strip in its profile); longer — split
  into pieces of at most two lengths, each fed from both ends (a warning: such a strip is long).
- The low-voltage line: from the supply to the output (routed length in the panel mode, 0 at the
  strip) and on from the output along the walls of the room to the near end of each strip, plus
  along the strip when fed from both ends. Voltage drop over the whole chain — the common part
  at the output current, the branch at the strip current, and the strip itself (STRIP_DROP_AT_FEED
  at its one-end length, by the square of the fed length) — within DROP_MAX. Cross-section — the
  smallest of SECTIONS that keeps every strip of the output within it; if even the largest is not
  enough, the largest and a remark.
- A line from the panel is routed with a heavier metre (length_weight): 1 + LED_LENGTH_PER_A per
  ampere of the strip, at most LED_LENGTH_MAX (assumption), so the router (routing.Router weight)
  takes a shorter path at the cost of a turn or a wall pass rather than a detour that needs a
  thicker cable.
"""

from __future__ import annotations

import math
from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from typing import Literal

from floorplan_engine.electrical.wiring_model import Wiring
from floorplan_engine.model.led_catalog import (
    PSU_SERIES as PSU_BY_PLACE,
)
from floorplan_engine.model.led_catalog import (
    STRIP_CLASSES,
    StripKind,
    SupplyPlace,
    default_kind,
)
from floorplan_engine.model.schema import (
    Electrical,
    ElectricalPoint,
    LedStrip,
    Plan,
    PointType,
    Room,
)

STRIP_DEFAULT_M = 5.0  # strip at an output not described in the model, m (assumption)
LED_V = 24  # default strip and supply output voltage, V (decision 2026-12-21)
PSU_MARGIN = 1.25  # a supply is loaded to at most 80 %
PSU_SERIES = PSU_BY_PLACE["board"]  # DIN-rail supplies in the LED box, W
SECTIONS = (0.75, 1.5, 2.5, 4.0, 6.0)  # copper two-core low-voltage line, mm²
DROP_MAX = 0.05  # voltage drop from the supply to the far end of a strip, share of its voltage
STRIP_DROP_AT_FEED = 0.025  # drop in a strip fed from one end at its feed length (assumption)
RHO = 0.0175  # copper resistivity, Ω·mm²/m
LED_LENGTH_PER_A = 0.1  # routing: a metre of LED line weighs 10 % more per ampere (assumption)
LED_LENGTH_MAX = 2.0  # routing: at most twice a metre of 230 V line (assumption)

Feed = Literal["one", "both", "split"]


@dataclass(frozen=True)
class StripFeed:
    """One strip of an output (or the assumed strip of an output with none): its class, power and
    how it is fed. strip is None for the assumed strip."""

    strip: str | None
    kind: StripKind
    kind_assumed: bool
    voltage: int
    w_per_m: float  # W/m: from the source or the class
    w_assumed: bool  # from the class, not the source
    metres: float
    power: float  # W: metres × w_per_m, or a share of the output power from the source
    feed_m: float  # longest piece from one end for this class, m
    near: Literal["start", "end"]  # strip end nearest to the output (wall direction)
    gap_mm: float  # from the output along the walls to the near end

    @property
    def current(self) -> float:
        return self.power / self.voltage

    @property
    def feed(self) -> Feed:
        if self.metres <= self.feed_m + 1e-9:
            return "one"
        if self.metres <= 2 * self.feed_m + 1e-9:
            return "both"
        return "split"

    @property
    def pieces(self) -> int:
        """Pieces with a feed of their own: 1 unless split, then each of two feed lengths."""
        if self.feed != "split":
            return 1
        return math.ceil(self.metres / (2 * self.feed_m) - 1e-9)

    @property
    def along_mm(self) -> float:
        """Second wire along the strip to its far end (both ends and pieces)."""
        return 0.0 if self.feed == "one" else self.metres * 1000

    @property
    def tail_mm(self) -> float:
        """Line from the output to the strip and along it."""
        return self.gap_mm + self.along_mm

    @property
    def strip_drop(self) -> float:
        """Drop in the strip itself, share of its voltage: STRIP_DROP_AT_FEED at feed_m from one
        end at the class power, by the square of the length fed from one point and by power."""
        fed = self.metres / (1 if self.feed == "one" else 2 * self.pieces)
        cls = STRIP_CLASSES[self.kind]
        w = self.power / self.metres if self.metres > 0 else self.w_per_m
        return STRIP_DROP_AT_FEED * (w / cls.w_per_m) * (fed / self.feed_m) ** 2


@dataclass(frozen=True)
class LedLoad:
    """An LED output: its strips and the supply it needs, in the panel or at the strip."""

    point: str
    room: str
    group: str | None
    place: SupplyPlace
    strips: tuple[str, ...]  # strip ids from the model; empty — STRIP_DEFAULT_M assumed
    feeds: tuple[StripFeed, ...]  # one per strip; the assumed strip when none
    metres: float
    metres_assumed: bool
    voltage: int
    power: float  # W
    power_assumed: bool  # by metres, not from the source
    supply: int  # supply rating, W
    oversize: bool  # the strip needs more than the largest supply

    @property
    def current(self) -> float:
        """Strip current at the supply voltage, A."""
        return self.power / self.voltage

    @property
    def usage(self) -> float:
        """Supply load, share of its rating."""
        return self.power / self.supply

    @property
    def mixed(self) -> bool:
        """Strips of another voltage than the supply on this output."""
        return any(f.voltage != self.voltage for f in self.feeds)


@dataclass(frozen=True)
class StripLine:
    """The line to one strip of an output: its length from the supply and the drops."""

    strip: str | None
    length_mm: float  # from the supply: routed part + to the strip + along it
    cable_drop: float  # share of the voltage
    strip_drop: float

    @property
    def drop(self) -> float:
        return self.cable_drop + self.strip_drop


@dataclass(frozen=True)
class LedLine:
    """Low-voltage line of an output: from the supply (in the panel or at the output) to its
    strips. length_mm is the routed part from the panel (0 for a supply at the strip); drop is
    the largest cable drop of its strips (the chain with the strip itself — StripLine)."""

    point: str
    length_mm: float
    section: float  # mm²
    drop: float  # share of the voltage
    mark: str
    strips: tuple[StripLine, ...] = ()

    @property
    def total(self) -> float:
        """The largest drop over the chain with the strip, share of the voltage."""
        return max((s.drop for s in self.strips), default=self.drop)

    @property
    def ok(self) -> bool:
        return self.total <= DROP_MAX + 1e-9


def led_outputs(elec: Electrical) -> list[ElectricalPoint]:
    """LED outputs fed from supplies in the panel: only with led_supply "board", a panel and a
    group (a point without a group gets no line)."""
    if elec.led_supply != "board" or elec.board is None:
        return []
    return [p for p in elec.points if p.type is PointType.LED_OUTPUT and p.group]


def all_led_outputs(elec: Electrical) -> list[ElectricalPoint]:
    """Every LED output of the model, in model order."""
    return [p for p in elec.points if p.type is PointType.LED_OUTPUT]


def strip_metres(strip: LedStrip) -> float:
    """Strip length, m."""
    return (strip.end - strip.start) / 1000


def strip_owners(elec: Electrical, outputs: Sequence[ElectricalPoint]) -> dict[str, list[LedStrip]]:
    """Strips by output: on the output's wall, to the nearest output there; the rest of the room,
    to its first output. A room without an output keeps its strips to itself."""
    out: dict[str, list[LedStrip]] = {p.id: [] for p in outputs}
    for s in elec.led_strips:
        room = [p for p in outputs if p.room == s.room]
        if not room:
            continue
        same = [p for p in room if p.wall == s.wall and p.offset is not None]
        near = min(same, key=lambda p: _gap(p.offset or 0.0, s.start, s.end)) if same else None
        owner = near or room[0]
        out[owner.id].append(s)
    return out


def strip_owner(elec: Electrical) -> dict[str, ElectricalPoint]:
    """Strip id → the LED output it is fed from (strip_owners over every LED output)."""
    outputs = all_led_outputs(elec)
    by_id = {p.id: p for p in outputs}
    return {s.id: by_id[o] for o, strips in strip_owners(elec, outputs).items() for s in strips}


def _gap(at: float, start: float, end: float) -> float:
    """From a point on the wall to a strip part, mm: 0 inside it."""
    return max(start - at, at - end, 0.0)


def strip_kind(strip: LedStrip, owner: ElectricalPoint | None) -> tuple[StripKind, bool]:
    """Class of a strip and whether it is assumed (not named by the source)."""
    if strip.kind is not None:
        return strip.kind, False
    height = owner.height if owner is not None else None
    return default_kind(height, strip.voltage), True


def long_strips(elec: Electrical) -> list[tuple[int, LedStrip]]:
    """Strips longer than two feed lengths of their class (fed in pieces) with their index in
    led_strips, in either led_supply mode and with or without a panel."""
    owners = strip_owner(elec)
    out = []
    for k, s in enumerate(elec.led_strips):
        kind, _ = strip_kind(s, owners.get(s.id))
        if strip_metres(s) > 2 * STRIP_CLASSES[kind].feed_m + 1e-9:
            out.append((k, s))
    return out


def _wall_starts(room: Room) -> tuple[dict[str, float], float]:
    """Perimeter position of each wall start along the contour, mm, and the perimeter."""
    starts: dict[str, float] = {}
    at = 0.0
    for w in room.walls:
        starts[w.id] = at
        at += w.length
    return starts, at


def _along(room: Room | None, wall_a: str | None, at_a: float, wall_b: str, at_b: float) -> float:
    """From a point on one wall to a point on another along the walls of the room, mm (the
    shorter way round); straight along the wall when both are on it; 0 when unknown."""
    if wall_a == wall_b:
        return abs(at_a - at_b)
    if room is None or wall_a is None:
        return 0.0
    starts, perimeter = _wall_starts(room)
    if wall_a not in starts or wall_b not in starts:
        return 0.0
    d = abs(starts[wall_a] + at_a - starts[wall_b] - at_b)
    return min(d, perimeter - d)


def strip_feed(
    strip: LedStrip, owner: ElectricalPoint | None, room: Room | None, power: float | None = None
) -> StripFeed:
    """How a strip is fed from its output: class, power (power — its share of the output power
    from the source), the near end and the way along the walls to it."""
    kind, assumed = strip_kind(strip, owner)
    cls = STRIP_CLASSES[kind]
    voltage = strip.voltage or cls.voltage
    w = strip.w_per_m if strip.w_per_m is not None else cls.w_per_m
    metres = strip_metres(strip)
    near: Literal["start", "end"] = "start"
    gap = 0.0
    if owner is not None and owner.offset is not None:
        to_start = _along(room, owner.wall, owner.offset, strip.wall, strip.start)
        to_end = _along(room, owner.wall, owner.offset, strip.wall, strip.end)
        near, gap = ("start", to_start) if to_start <= to_end else ("end", to_end)
    return StripFeed(
        strip.id,
        kind,
        assumed,
        voltage,
        w,
        strip.w_per_m is None,
        round(metres, 2),
        round(power if power is not None else metres * w, 1),
        cls.feed_m,
        near,
        round(gap),
    )


def supply_for(power: float, place: SupplyPlace = "board") -> tuple[int, bool]:
    """Supply rating for a strip of this power at this place and whether it is above the
    largest one."""
    need = power * PSU_MARGIN
    series = PSU_BY_PLACE[place]
    for w in series:
        if w >= need - 1e-9:
            return w, False
    return series[-1], True


def output_loads(elec: Electrical, plan: Plan | None = None) -> list[LedLoad]:
    """What every LED output needs, in model order: in the panel for led_outputs, at the strip
    for the rest. plan gives the walls of the rooms (the way from an output to a strip on another
    wall); without it such a way is 0."""
    in_panel = {p.id for p in led_outputs(elec)}
    outputs = all_led_outputs(elec)
    owners = strip_owners(elec, outputs)
    rooms = {r.id: r for r in plan.rooms} if plan is not None else {}
    out: list[LedLoad] = []
    for p in outputs:
        strips = owners[p.id]
        metres = sum(strip_metres(s) for s in strips) if strips else STRIP_DEFAULT_M
        room = rooms.get(p.room)
        if strips:
            feeds = [
                strip_feed(
                    s, p, room, p.power * strip_metres(s) / metres if p.power is not None else None
                )
                for s in strips
            ]
        else:
            kind = default_kind(p.height)
            cls = STRIP_CLASSES[kind]
            power = p.power if p.power is not None else STRIP_DEFAULT_M * cls.w_per_m
            feeds = [
                StripFeed(
                    None,
                    kind,
                    True,
                    cls.voltage,
                    cls.w_per_m,
                    True,
                    STRIP_DEFAULT_M,
                    round(power, 1),
                    cls.feed_m,
                    "start",
                    0.0,
                )
            ]
        power = p.power if p.power is not None else sum(f.power for f in feeds)
        place: SupplyPlace = "board" if p.id in in_panel else "room"
        supply, oversize = supply_for(power, place)
        out.append(
            LedLoad(
                p.id,
                p.room,
                p.group,
                place,
                tuple(s.id for s in strips),
                tuple(feeds),
                round(metres, 2),
                not strips,
                feeds[0].voltage,
                round(power, 1),
                p.power is None,
                supply,
                oversize,
            )
        )
    return out


def led_loads(elec: Electrical, plan: Plan | None = None) -> list[LedLoad]:
    """LED outputs fed from supplies in the panel (led_outputs), in model order."""
    return [ld for ld in output_loads(elec, plan) if ld.place == "board"]


def length_weight(current: float) -> float:
    """Routing cost of a millimetre of the LED line against a 230 V one: the more current, the
    more a longer route costs in cross-section and voltage drop."""
    return min(1.0 + LED_LENGTH_PER_A * current, LED_LENGTH_MAX)


def drop(length_mm: float, current: float, section: float, voltage: float = LED_V) -> float:
    """Voltage drop on a two-core line there and back, share of the voltage."""
    return 2 * length_mm / 1000 * current * RHO / section / voltage


def _strip_line(ld: LedLoad, f: StripFeed, routed_mm: float, section: float) -> StripLine:
    cable = drop(routed_mm, ld.current, section, ld.voltage) + drop(
        f.tail_mm, f.current, section, ld.voltage
    )
    return StripLine(f.strip, routed_mm + f.tail_mm, cable, f.strip_drop)


def section_for(ld: LedLoad, routed_mm: float = 0.0) -> float:
    """The smallest cross-section that keeps every strip of the output within DROP_MAX over the
    chain (routed part, way to the strip, the strip); the largest if none does."""
    for s in SECTIONS:
        if all(_strip_line(ld, f, routed_mm, s).drop <= DROP_MAX + 1e-9 for f in ld.feeds):
            return s
    return SECTIONS[-1]


def led_mark(section: float) -> str:
    """Cable type of a low-voltage LED line: "2x2.5"."""
    return f"2x{section:g}"


def led_line(ld: LedLoad, routed_mm: float = 0.0, mark: str | None = None) -> LedLine:
    """The line of an output: routed_mm from the panel (0 for a supply at the strip)."""
    section = section_for(ld, routed_mm)
    strips = tuple(_strip_line(ld, f, routed_mm, section) for f in ld.feeds)
    cable = max(s.cable_drop for s in strips)
    return LedLine(ld.point, routed_mm, section, cable, mark or led_mark(section), strips)


def led_lines(wiring: Wiring | None, loads: Sequence[LedLoad]) -> dict[str, LedLine]:
    """Low-voltage lines by output: a supply at the strip — without wiring; a supply in the panel —
    from its LED run in the wiring (sized by wiring.box_wiring), none without wiring."""
    runs: Mapping[str, float] = {}
    marks: dict[str, str] = {}
    if wiring is not None:
        runs = {r.target: r.length_mm for r in wiring.runs if r.led}
        marks = {r.target: r.mark for r in wiring.runs if r.led}
    out: dict[str, LedLine] = {}
    for ld in loads:
        if ld.place == "room":
            out[ld.point] = led_line(ld)
        elif ld.point in runs:
            out[ld.point] = led_line(ld, runs[ld.point], marks[ld.point])
    return out
