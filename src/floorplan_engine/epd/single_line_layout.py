"""Layout of the single-line diagram (single_line.py): the slots of the bus row in bus order, the
tiers they are split into when the panel is wider than the page, and the heights of a tier.

A slot is one part of the bus row: a group, an RCD with the breakers it feeds, a master-switch
contactor, its control circuit, the surge protector or the backup block. Buses: the main one
and the one behind its contactor, the backup one and the one behind its contactor. A tier never
splits a slot, so an RCD and the backup block stay whole.
"""

from __future__ import annotations

from collections.abc import Sequence
from dataclasses import dataclass, field
from typing import Any

from floorplan_engine.electrical.master import CONTROL_ID
from floorplan_engine.epd.single_line_svg import DEVICE_H

# Sizes, mm
LABELS_W = 28.0  # the left column: the chain above, the table headings below
COL = 14.0  # one table column
CONTACTOR_W = 24.0  # the contactor column: the symbol and its caption
CONTROL_W = 18.0  # the control circuit: the breaker, its caption and the coil
RCD_MIN = 26.0  # an RCD over one breaker still needs room for its caption
BLOCK_W = 38.0  # the backup block: feed and inverter, then the switch
CONTACTOR_DROP = DEVICE_H + 8.0  # from a bus to the bus behind its contactor
BLOCK_DROP = 60.0  # from the main bus to the backup bus
TABLE = (  # row key, height
    ("group", 7.0),
    ("device", 11.5),
    ("cable", 11.0),
    ("power", 6.0),
    ("current", 6.0),
    ("purpose", 62.0),
)
CHAIN_KINDS = ("input", "relay")
BLOCK_KINDS = ("feed", "output", "changeover", "ats")
# Buses: the main one and the one behind its contactor, the backup one and behind its contactor
MAIN, MAIN_CUT, BACKUP, BACKUP_CUT = "main", "main_cut", "backup", "backup_cut"


@dataclass
class Slot:
    """One part of the bus row: a group, an RCD with its groups, a contactor, the control
    circuit, the surge protector or the backup block; `bus` — the bus it hangs off."""

    kind: str  # "group" | "rcd" | "contactor" | "control" | "spd" | "block"
    device: dict[str, Any]
    bus: str
    feeds: list[dict[str, Any]] = field(default_factory=list)
    block: dict[str, Any] = field(default_factory=dict)  # feed, source, output, switch

    @property
    def width(self) -> float:
        if self.kind == "contactor":
            return CONTACTOR_W
        if self.kind == "control":
            return CONTROL_W
        if self.kind == "rcd":
            return max(len(self.feeds) * COL, RCD_MIN)
        if self.kind == "block":
            return BLOCK_W
        return COL

    def columns(self, x: float) -> list[tuple[float, dict[str, Any]]]:
        """Table columns of the slot at x: centre and the device shown."""
        if self.kind == "rcd":
            step = self.width / max(len(self.feeds), 1)
            return [(x + (i + 0.5) * step, d) for i, d in enumerate(self.feeds)]
        if self.kind == "block":
            return [(x + 10.0, self.block["source"]), (x + 27.0, self.block["switch"])]
        if self.kind in ("contactor", "control"):
            return []
        return [(x + self.width / 2, self.device)]


@dataclass(frozen=True)
class Levels:
    """Heights of a tier, mm from the top of the drawing (inside the frame)."""

    buses: dict[str, float]
    rcd: float  # RCD symbols
    sub: float  # the RCD buses
    breaker: float  # group breakers
    end: float  # cable ends
    table: float  # the table top

    @property
    def height(self) -> float:
        return self.table + sum(h for _, h in TABLE)


def bus_slots(devices: Sequence[dict[str, Any]], external: dict[str, Any] | None) -> list[Slot]:
    """Slots in bus order: surge protector, main bus (before its contactor, the contactor,
    behind it), the backup block, the backup bus the same way. An RCD takes the breakers it
    feeds, in its own order."""
    by_id = {d["id"]: d for d in devices}
    fed = {g for d in devices if d["kind"] == "rcd" for g in d.get("feeds") or []}
    spd: list[Slot] = []
    parts: dict[str, list[Slot]] = {MAIN: [], MAIN_CUT: [], BACKUP: [], BACKUP_CUT: []}
    contactors: dict[str, Slot] = {}
    for d in devices:
        kind = d["kind"]
        backup = bool(d.get("reserve")) and external is not None
        bus = BACKUP if backup else MAIN
        if kind in CHAIN_KINDS or kind in BLOCK_KINDS:
            continue
        if kind == "spd":
            spd.append(Slot("spd", d, MAIN))
        elif kind == "contactor":
            contactors[bus] = Slot("contactor", d, bus)
        elif d["id"] == CONTROL_ID:
            parts[bus].append(Slot("control", d, bus))
        elif kind == "rcd" or (d.get("group") not in fed and d["id"] not in fed):
            under = [by_id[g] for g in d.get("feeds") or [] if g in by_id]
            behind = bool(d.get("master")) and bus in contactors
            slot = Slot("rcd" if kind == "rcd" else "group", d, bus, under)
            parts[(BACKUP_CUT if backup else MAIN_CUT) if behind else bus].append(slot)
    slots = [*spd]
    for bus, cut in ((MAIN, MAIN_CUT), (BACKUP, BACKUP_CUT)):
        if bus == BACKUP and external is not None:
            slots.append(_backup_block(by_id, external))
        slots += parts[bus]
        if bus in contactors:
            slots.append(contactors[bus])
            for s in parts[cut]:
                s.bus = cut
            slots += parts[cut]
    return slots


def _backup_block(by_id: dict[str, dict[str, Any]], external: dict[str, Any]) -> Slot:
    """The backup block: the inverter (or generator) with its feed and output, the switch."""
    feed = by_id.get(str(external.get("feed") or ""))
    to = by_id.get(str(external.get("to") or ""))
    switch = by_id.get(str(external.get("switch") or "")) or {
        "id": "SA1",
        "kind": "changeover",
        "label": "I-0-II",
        "title": "",
    }
    source = {
        "id": str(external.get("id") or "U1"),
        "kind": str(external.get("kind") or "inverter"),
        "label": "",
        "title": str(external.get("title") or ""),
    }
    output = to if to is not None and to["kind"] == "output" else None
    block = {"feed": feed, "source": source, "output": output, "switch": switch}
    return Slot("block", switch, MAIN, block=block)


def split_tiers(slots: Sequence[Slot], room: float) -> list[list[Slot]]:
    """Slots in tiers no wider than room; an over-wide slot gets a tier of its own."""
    out: list[list[Slot]] = [[]]
    used = 0.0
    for s in slots:
        if out[-1] and used + s.width > room:
            out.append([])
            used = 0.0
        out[-1].append(s)
        used += s.width
    return out


def tier_levels(top: float, tier: Sequence[Slot], first: bool) -> Levels:
    """Heights of the buses this tier uses, from top down, and its rows under the lowest:
    the backup bus is a block drop under the main one when the block is in the tier, else
    just under the buses above it; a bus behind a contactor — a contactor drop under its bus."""
    used = {s.bus for s in tier} | ({MAIN} if first else set())
    for s in tier:
        if s.kind == "contactor":
            used.add(MAIN_CUT if s.bus == MAIN else BACKUP_CUT)
        if s.kind == "block":
            used.add(BACKUP)
    buses: dict[str, float] = {}
    if MAIN in used:
        buses[MAIN] = top
    if MAIN_CUT in used:
        buses[MAIN_CUT] = top + CONTACTOR_DROP if MAIN in used else top
    if BACKUP in used:
        block = any(s.kind == "block" for s in tier)
        above = max(buses.values(), default=None)
        buses[BACKUP] = (
            top + BLOCK_DROP if block else top if above is None else above + CONTACTOR_DROP
        )
    if BACKUP_CUT in used:
        above = max(buses.values(), default=None)
        if BACKUP in buses:
            buses[BACKUP_CUT] = buses[BACKUP] + CONTACTOR_DROP
        else:
            buses[BACKUP_CUT] = top if above is None else above + CONTACTOR_DROP
    lowest = max(buses.values())
    has_rcd = any(s.kind == "rcd" for s in tier)
    rcd_y = lowest + 4.0
    sub = rcd_y + DEVICE_H + 2.0 if has_rcd else lowest
    breaker = sub + 4.0
    end = breaker + DEVICE_H + 7.0
    return Levels(buses, rcd_y, sub, breaker, end, end + 3.0)
