"""Group colours by group kind (decision 2026-11-11): lighting is warm, sockets are cool, heavy
lines (cooker, boiler, air conditioner) are burgundy, low-voltage lines are green and violet
("Families", 2026-12-21). The colour tells the kind at a glance on the panel, the colour
stickers and in 3D; the line itself is told by its mark (QF4). The sheets draw cable lines in
one ink, the family by the line weight and pattern (decision 2026-12-10, drawing/wire_style.py):
the families are the same. Within a family groups take shades in number order and repeat them in
a circle when there are more groups than shades.

Soft RGB (true color in DXF), readable as a thin line on white (decision 2026-10-25); no greys:
the dark viewer theme recolours grey into ink.
"""

from __future__ import annotations

from floorplan_engine.electrical.groups import group_key
from floorplan_engine.electrical.loads import LOW_TYPES, Kind, group_kind
from floorplan_engine.model.schema import Electrical, PointType

LOW_VOLTAGE = "low"  # family of groups that are not in the panel (data, TV)

FAMILIES: dict[str, tuple[str, ...]] = {
    # "Families" palette (decision 2026-12-21): one tone per kind, shared with the point symbols of
    # the system (drawing/layers.*_INK), shades by lightness, one chroma, at least 3:1 on white;
    # no red-orange: it is the viewer's selection colour
    Kind.LIGHT: (
        "#b07a1e",  # ochre
        "#8f5f10",  # dark ochre
        "#a8802a",  # gold
        "#74501a",  # brown
        "#a8762e",  # amber
    ),
    Kind.SOCKETS: (
        "#2f63ad",  # blue
        "#24508f",  # dark blue
        "#4a7fc4",  # light blue
        "#1f7a72",  # teal
        "#3d6c9e",  # steel blue
        "#2c5b7a",  # slate blue
    ),
    Kind.HEAVY: (
        "#a8344f",  # burgundy
        "#86263f",  # dark burgundy
        "#c0566c",  # rose
        "#922f5e",  # plum red
    ),
    LOW_VOLTAGE: (
        "#3f7f4f",  # green
        "#6a52b0",  # violet
        "#58904a",  # leaf
    ),
}


LED_FAMILY = "led"  # 12 V lines from the LED supplies in the panel: a line kind of their own


def rgb(hex_color: str) -> int:
    """Convert "#4e79a7" → DXF true color number (0xRRGGBB)."""
    return int(hex_color.lstrip("#"), 16)


def group_families(elec: Electrical) -> dict[str, str]:
    """Colour family of each model group (a key of FAMILIES), in group number order."""
    groups = sorted(
        {p.group for p in elec.points if p.group} | {c.group for c in elec.cables if c.group},
        key=group_key,
    )
    out: dict[str, str] = {}
    for g in groups:
        kind = group_kind(elec, g)
        out[g] = str(kind) if kind is not None else LOW_VOLTAGE
    return out


def group_colors(elec: Electrical) -> dict[str, int]:
    """Colour (true color, 0xRRGGBB) of each model group: from the family of its kind, shades in
    number order within the family. A line of a split group (QF8.2) takes the colour of the
    group (`panel.color_of`)."""
    used: dict[str, int] = {}
    out: dict[str, int] = {}
    for g, name in group_families(elec).items():
        k = used.get(name, 0)
        used[name] = k + 1
        out[g] = rgb(FAMILIES[name][k % len(FAMILIES[name])])
    return out


def line_families(elec: Electrical) -> tuple[str, ...]:
    """Line kinds present in the project, in FAMILIES order, and LED_FAMILY if it has 12 V lines
    from the panel (for the wiring legend). A low-voltage point without a group has a line of its
    own too (wiring.box_wiring)."""
    present = set(group_families(elec).values())
    if any(p.type in LOW_TYPES for p in elec.points):
        present.add(LOW_VOLTAGE)
    out = tuple(name for name in FAMILIES if name in present)
    return (*out, LED_FAMILY) if led_lines_drawn(elec) else out


def led_lines_drawn(elec: Electrical) -> bool:
    """The project has 12 V lines from the panel: LED supplies in the panel and a grouped LED
    output (wiring.box_wiring)."""
    return elec.led_supply == "board" and any(
        p.group and p.type is PointType.LED_OUTPUT for p in elec.points
    )
