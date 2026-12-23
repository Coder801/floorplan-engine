"""How cable lines look on the sheets, "Graphite" (decision 2026-12-10): one ink (layers.WIRE_INK)
for every cable, box and cable label of the wiring sheet, the ceilings and the elevations instead
of the group colours; the kind of a line is told by its weight and pattern, the group by its mark
"QF3 3×1,5". Lighting 0,25 mm, sockets 0,30, heavy lines 0,40; low voltage 0,18 with a short
dash; a 12 V LED line from the panel dash-dot-dot; on the ceiling solid, in the screed dash-dot
(as the cable layers, layers.W_CABLES). The group colours stay where a group is told by colour:
the panel, its stickers, the 3D view and the .epd data (colors.FAMILIES); the viewer lights a
selected group in its own highlight colour.

The ceiling views (drawing/ceilings.py, decision 2026-12-23) have looks of their own, spread wider
so a kind reads at a glance on A3 without the mark: lighting fine dots 0,25 (a thin solid line
0,18 next to sockets 0,50 merged on a PNG), sockets a solid 0,50, heavy lines a thick long
dash 0,70, low voltage a thin short dash, 12 V LED dash-dot-dot, in the screed dash-dot at the
kind's weight (ceiling_look); the wiring sheet keeps its quieter looks (run_look): there a mark
sits on every line.
"""

from __future__ import annotations

from collections.abc import Mapping, Sequence
from dataclasses import dataclass

from floorplan_engine.drawing.layers import (
    FLOOR_LINETYPE,
    HEAVY_LINETYPE,
    LED_WIRE_LINETYPE,
    LIGHT_LINETYPE,
    LOW_LINETYPE,
)
from floorplan_engine.electrical.colors import LED_FAMILY, LOW_VOLTAGE
from floorplan_engine.electrical.loads import Kind
from floorplan_engine.electrical.wiring_model import Run

# Line weight of each colour family, 1/100 mm (the DXF lineweight values)
FAMILY_WEIGHTS: dict[str, int] = {
    Kind.LIGHT: 25,
    Kind.SOCKETS: 30,
    Kind.HEAVY: 40,
    LOW_VOLTAGE: 18,
    LED_FAMILY: 25,
}
# The ceiling views (2026-12-23): weights two steps apart, heavy lines a long dash besides
CEILING_WEIGHTS: dict[str, int] = {
    Kind.LIGHT: 25,  # dotted: thinner dots fade out
    Kind.SOCKETS: 50,
    Kind.HEAVY: 70,
    LOW_VOLTAGE: 18,
    LED_FAMILY: 25,
}
LW_BOX = 35  # junction box square outline, on the wiring sheet and the elevations
# Point symbols on the wiring sheet (2026-12-10): grey, the cables are the subject of the sheet;
# a viewport override of their layers (sheets.document), the electrical sheets keep their colours
SYMBOL_GREY = 0x8A9099
SOLID = "Continuous"


@dataclass(frozen=True)
class WireLook:
    """Line type and weight (1/100 mm) of a cable line."""

    linetype: str
    lineweight: int


def family_look(family: str) -> WireLook:
    """The look of a colour family's line on the ceiling (the legend sample)."""
    linetype = {LOW_VOLTAGE: LOW_LINETYPE, LED_FAMILY: LED_WIRE_LINETYPE}.get(family, SOLID)
    return WireLook(linetype, FAMILY_WEIGHTS.get(family, FAMILY_WEIGHTS[Kind.SOCKETS]))


def run_family(run: Run, families: Mapping[str, str]) -> str:
    """Colour family of a line: a 12 V LED line its own, a low-voltage line low voltage, the rest
    by its group (colors.group_families); a line without one, low voltage."""
    if run.led:
        return LED_FAMILY
    if run.circuit == "low":
        return LOW_VOLTAGE
    return families.get(run.group, LOW_VOLTAGE)


def run_look(run: Run, families: Mapping[str, str]) -> WireLook:
    """The look of a line on every sheet (the wiring sheet, the ceilings, the elevations): its
    family's weight and pattern, dash-dot whatever the family in the screed. The same as its
    cable layer gives (layers.W_CABLES), but explicit: the elevations draw it on their own layer."""
    look = family_look(run_family(run, families))
    return WireLook(FLOOR_LINETYPE, look.lineweight) if run.route == "floor" else look


def run_looks(runs: Sequence[Run], families: Mapping[str, str]) -> dict[str, WireLook]:
    """run_look of every line by its id."""
    return {r.id: run_look(r, families) for r in runs}


def ceiling_family_look(family: str) -> WireLook:
    """The look of a colour family's line on a ceiling view (and its legend sample)."""
    linetype = {
        LOW_VOLTAGE: LOW_LINETYPE,
        LED_FAMILY: LED_WIRE_LINETYPE,
        Kind.HEAVY: HEAVY_LINETYPE,
        Kind.LIGHT: LIGHT_LINETYPE,
    }.get(family, SOLID)
    return WireLook(linetype, CEILING_WEIGHTS.get(family, CEILING_WEIGHTS[Kind.SOCKETS]))


def ceiling_look(run: Run, families: Mapping[str, str]) -> WireLook:
    """The look of a line on a ceiling or floor view: its family's (ceiling_family_look); in the
    screed dash-dot at the family's weight."""
    look = ceiling_family_look(run_family(run, families))
    return WireLook(FLOOR_LINETYPE, look.lineweight) if run.route == "floor" else look


def ceiling_looks(runs: Sequence[Run], families: Mapping[str, str]) -> dict[str, WireLook]:
    """ceiling_look of every line by its id."""
    return {r.id: ceiling_look(r, families) for r in runs}
