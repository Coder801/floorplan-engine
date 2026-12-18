"""The device table and the notes of the "Panel" sheet: a row per device with purpose, device,
cable, power and current, the installed total, the design load and the weak spots."""

from __future__ import annotations

from collections.abc import Mapping

from floorplan_engine.drawing.panel import text
from floorplan_engine.drawing.panel_device import ASSUMED, clip
from floorplan_engine.drawing.tables import Column, Mark, Table, name_width
from floorplan_engine.electrical.led_supply import LedLine
from floorplan_engine.electrical.panel import BoardPanel, Device, color_of, device_name, rcd_purpose
from floorplan_engine.electrical.panel_text import DEVICE_LEGEND, amps, kw
from floorplan_engine.electrical.panel_text import text as panel_text
from floorplan_engine.electrical.ratings import current
from floorplan_engine.model.panel_catalog import DeviceKind
from floorplan_engine.model.texts import Language


def device_rows(
    panel: BoardPanel, language: Language, led_lines: Mapping[str, LedLine] | None = None
) -> list[tuple[Device, tuple[str, ...]]]:
    """Table rows: device → (pos., purpose, device, cable, P, I). An LED supply: its output and
    strip, the 12 V line (led_lines, from the wiring; without it no cable), the strip current."""
    groups = {g.group: g for g in panel.groups}
    out: list[tuple[Device, tuple[str, ...]]] = []
    dc = panel.dc
    leds = {ld.point: ld for ld in panel.led.loads} if panel.led is not None else {}
    for d in panel.all_devices:
        g = groups.get(d.group or "")
        star = ASSUMED if d.assumed else ""
        if g is not None:
            purpose = g.purpose + (ASSUMED if g.purpose_assumed else "")
            p = kw(g.power) + (ASSUMED if g.assumed else "")
            name = device_name(d, language, short=True) + star  # "АВ 3P C16", legend under it
            cable = g.cable + (ASSUMED if g.cable_assumed else "")
            out.append((d, (d.id, purpose, name, cable, p, amps(g.current))))
        elif dc is not None and d.kind is DeviceKind.DC_BATTERY:  # battery cable and current
            v = f"{dc.voltage} В" + (ASSUMED if dc.voltage_assumed else "")
            cable = f"2×{dc.cable:g} мм²"
            out.append((d, (d.id, f"{d.title}, {v}", d.label + star, cable, "", amps(dc.current))))
        elif d.point is not None and d.point in leds:
            ld = leds[d.point]
            m = f"{ld.metres:g}".replace(".", ",") + (ASSUMED if ld.metres_assumed else "")
            purpose = f"{d.title}, {panel_text('led_strip_m', language, m=m)}"
            line = (led_lines or {}).get(d.point)
            cable = line.mark.replace("x", "×") if line is not None else ""
            name = device_name(d, language, short=True) + star
            p = kw(ld.power) + (ASSUMED if ld.power_assumed else "")
            out.append((d, (d.id, purpose, name, cable, p, amps(ld.current))))
        else:
            purpose = rcd_purpose(d, language)  # a shared RCD: the groups it protects
            out.append((d, (d.id, purpose, d.label + star, "", "", "")))
    return out


PURPOSE_MAX = 80.0  # sheet mm: a long purpose is cut


def devices_table(
    panel: BoardPanel,
    language: Language,
    colors: dict[str, int],
    led_lines: Mapping[str, LedLine] | None = None,
) -> Table:
    rows = device_rows(panel, language, led_lines)
    purposes = [clip(r[1], PURPOSE_MAX, 2.5) for _, r in rows]
    devices = [r[2] for _, r in rows]
    columns = (
        Column(text("id", language), 16.0),
        Column(text("purpose", language), min(name_width(purposes), PURPOSE_MAX + 6), "left"),
        Column(text("device", language), name_width(devices), "left"),
        Column(text("cable", language), 16.0),
        Column(text("p", language), 15.0),
        Column(text("i", language), 12.0),
    )
    cells = []
    for (d, r), purpose in zip(rows, purposes, strict=True):
        color = color_of(d.group, colors)
        first: str | Mark = Mark(r[0], color) if color is not None else r[0]
        cells.append((first, purpose, *r[2:]))
    total = (
        "",
        text("installed", language),
        "",
        "",
        kw(panel.installed),
        amps(current(panel.installed)),
    )
    return Table(text("table", language), columns, tuple(cells), total, row_h=6.0, header_h=8.0)


def panel_notes(panel: BoardPanel, language: Language) -> list[str]:
    """Design load, assumptions and weak spots: rows under the table."""
    inp = panel.input.label + (ASSUMED if panel.input.assumed else "")
    calc = panel.calculated
    lines = [
        text(
            "calc",
            language,
            k=f"{panel.demand:g}".replace(".", ","),
            p=kw(calc),
            i=amps(current(calc)),
            inp=inp,
        ),
        DEVICE_LEGEND[language],
        text("assumed", language),
    ]
    if panel.warnings:
        lines.append(text("weak", language))
        lines += [f"! {w.text[language]}" for w in panel.warnings]
    else:
        lines.append(text("none", language))
    return lines
