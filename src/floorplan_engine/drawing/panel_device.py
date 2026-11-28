"""One device of the panel front view ("Panel" sheet, panel.py) and the drawing primitives of the
sheet in sheet mm: outlines, fills, polylines and labels on the panel layer.

A device is drawn from the top-left corner of its body: the body, the group colour stripe, the
levers (or what stands in for them on a relay, a surge protector, a changeover switch, a
contactor or an ATS) and the rating; a value the calculation assumed carries "*".
"""

from __future__ import annotations

from collections.abc import Sequence

from ezdxf.colors import RGB
from ezdxf.enums import TextEntityAlignment
from ezdxf.layouts.base import BaseLayout

from floorplan_engine.drawing.layers import E_PANEL, add_text, text_width
from floorplan_engine.electrical.panel import Device
from floorplan_engine.model.geometry import Vec
from floorplan_engine.model.panel_catalog import DeviceKind

BODY = 5.0  # device height in modules
TEXT_MAX = 2.0
DARK = 0x3A3A3A
GREY = 0x8C8C8C
LW_DEV = 25
LW_WIRE = 35
CENTER = TextEntityAlignment.MIDDLE_CENTER
ASSUMED = "*"


def rect(layout: BaseLayout, x0: float, y0: float, x1: float, y1: float, **attribs: object) -> None:
    points = [(x0, y0), (x1, y0), (x1, y1), (x0, y1)]
    layout.add_lwpolyline(points, close=True, dxfattribs={"layer": E_PANEL.name, **attribs})


def fill(layout: BaseLayout, x0: float, y0: float, x1: float, y1: float, color: int) -> None:
    hatch = layout.add_hatch(dxfattribs={"layer": E_PANEL.name})
    hatch.set_solid_fill(rgb=RGB.from_hex(f"#{color:06x}"))
    hatch.paths.add_polyline_path([(x0, y0), (x1, y0), (x1, y1), (x0, y1)], is_closed=True)


def polyline(
    layout: BaseLayout, pts: Sequence[Vec], color: int, lw: int, layer: str = E_PANEL.name
) -> None:
    layout.add_lwpolyline(
        [(p.x, p.y) for p in pts],
        dxfattribs={"layer": layer, "true_color": color, "lineweight": lw},
    )


def panel_text_at(
    layout: BaseLayout,
    s: str,
    at: Vec,
    h: float,
    color: int = DARK,
    angle: float = 0.0,
    align: TextEntityAlignment = CENTER,
) -> None:
    add_text(layout, s, at, h, E_PANEL.name, angle, align, color=color, scale=1.0)


def clip(s: str, width: float, h: float) -> str:
    """String cut with "…" to fit width, sheet mm."""
    if text_width(s, h) <= width:
        return s
    while s and text_width(s + "…", h) > width:
        s = s[:-1]
    return s.rstrip() + "…"


def draw_device(layout: BaseLayout, d: Device, x: float, top: float, m: float, color: int) -> None:
    """Device from the top-left corner of its body: body, levers, rating text."""
    w, h = d.modules * m, BODY * m
    x1, bottom = x + w, top - h
    fill(layout, x, bottom, x1, top, 0xFFFFFF)
    rect(layout, x, bottom, x1, top, lineweight=LW_DEV, true_color=DARK)
    # Group colour stripe, same as its lines on the electrical and wiring sheets
    if d.group is not None:
        fill(layout, x + 0.1 * m, top - 0.45 * m, x1 - 0.1 * m, top - 0.15 * m, color)
    th = min(TEXT_MAX, 0.32 * m)
    mid = top - h * 0.45
    if d.kind in (
        DeviceKind.BREAKER,
        DeviceKind.DIFF,
        DeviceKind.INPUT,
        DeviceKind.RCD,
        DeviceKind.FEED,
        DeviceKind.OUTPUT,
    ):
        poles = 1 if d.kind is DeviceKind.DIFF else d.modules
        for k in range(poles):
            cx = x + (k + 0.5) * m
            fill(layout, cx - 0.22 * m, mid - 0.6 * m, cx + 0.22 * m, mid + 0.6 * m, DARK)
        if d.kind in (DeviceKind.DIFF, DeviceKind.RCD):  # "Test" button
            cx = x1 - 0.5 * m
            layout.add_circle((cx, mid), 0.22 * m, dxfattribs={"layer": E_PANEL.name})
            panel_text_at(layout, "T", Vec(cx, mid - 0.55 * m), th)
    elif d.kind is DeviceKind.RELAY:
        fill(layout, x + 0.3 * m, mid - 0.4 * m, x1 - 0.3 * m, mid + 0.6 * m, 0x1F3D2B)
        panel_text_at(layout, "230V", Vec((x + x1) / 2, mid + 0.1 * m), th, color=0x7CFC9A)
    elif d.kind is DeviceKind.SPD:
        rect(layout, x + 0.25 * m, mid - 0.7 * m, x1 - 0.25 * m, mid + 0.7 * m, true_color=GREY)
        panel_text_at(layout, "SPD", Vec((x + x1) / 2, mid), th)
    elif d.kind is DeviceKind.CHANGEOVER:
        cx = (x + x1) / 2
        layout.add_circle(
            (cx, mid), 0.9 * m, dxfattribs={"layer": E_PANEL.name, "lineweight": LW_DEV}
        )
        polyline(layout, [Vec(cx, mid), Vec(cx, mid + 0.8 * m)], DARK, LW_WIRE)
        panel_text_at(layout, "I    0    II", Vec(cx, mid + 1.35 * m), th)
    elif d.kind is DeviceKind.CONTACTOR:  # coil A1–A2 and the contacts
        rect(layout, x + 0.3 * m, mid - 0.6 * m, x1 - 0.3 * m, mid + 0.6 * m, true_color=GREY)
        panel_text_at(layout, "KM", Vec((x + x1) / 2, mid), th)
    else:  # ATS
        rect(layout, x + 0.3 * m, mid - 0.6 * m, x1 - 0.3 * m, mid + 0.6 * m, true_color=GREY)
        panel_text_at(layout, "ATS", Vec((x + x1) / 2, mid), th)
    lines = d.label.split(" ", 1) if d.modules > 1 or len(d.label) > 4 else [d.label]
    for k, line in enumerate(lines):
        at = Vec((x + x1) / 2, bottom + (len(lines) - k) * th * 1.3)
        panel_text_at(layout, clip(line, w - 0.2 * m, th), at, th)
    if d.assumed:
        panel_text_at(layout, ASSUMED, Vec(x1 - 0.2 * m, top - 0.75 * m), th)
