"""The "Panel" sheet: the panel front view with DIN rails, devices, group wires going down to their
breakers, a device table with loads, and weak spots. Drawn directly on the sheet (sheet mm),
with no viewport: the panel is a diagram, not a scaled plan.

A rail row from top to bottom: a strip of designations (QF4) and the busbar, the device, a
strip of wires: each group's wire goes down from its breaker in the colour of its lines, with
vertical labels next to it: purpose, cable and power. All sizes are fractions of a DIN module
(`m`, sheet mm), so the panel fits its space.
"""

from __future__ import annotations

from collections.abc import Sequence
from dataclasses import dataclass
from itertools import groupby

from ezdxf.enums import TextEntityAlignment
from ezdxf.layouts.base import BaseLayout

from floorplan_engine.drawing.ids import tagged
from floorplan_engine.drawing.layers import E_PANEL, E_PANEL_WIRE, MIN_TEXT_MM
from floorplan_engine.drawing.panel_device import (
    ASSUMED,
    BODY,
    DARK,
    GREY,
    LW_DEV,
    LW_WIRE,
    TEXT_MAX,
    clip,
    draw_device,
    fill,
    panel_text_at,
    polyline,
    rect,
)
from floorplan_engine.electrical.loads import PanelGroup
from floorplan_engine.electrical.panel import (
    BoardPanel,
    Device,
    color_of,
    din_rows,
    panel_title,
)
from floorplan_engine.electrical.panel_text import kw
from floorplan_engine.electrical.panel_text import text as panel_text
from floorplan_engine.model.geometry import Vec
from floorplan_engine.model.panel_catalog import DeviceKind
from floorplan_engine.model.texts import Language

# Heights in modules
HEAD = 2.0  # RCD block caption, designation strip and busbar
GUTTER = 6.5  # wires and labels under the rail
PAD = 1.2  # from the enclosure wall to the rail
LEAD = 2.0  # supply above the panel
ROW = HEAD + BODY + GUTTER
SIDE = 7.0  # external device (inverter, plug) right of the panel, with a gap
M_MAX = 9.0  # module on the sheet, mm: larger makes the panel too big
GUTTER_TEXT = 0.28  # labels under the rail, fraction of a module; the smallest on the sheet
M_MIN = MIN_TEXT_MM / GUTTER_TEXT  # smaller makes labels smaller than MIN_TEXT_MM
BUS = 0x5A5A5A
INPUT_WIRE = 0x8B4513  # brown: supply phase
RESERVE = 0x2E8B57
MASTER = 0xC77700  # busbar behind the master switch contactor
LW_BOX = 50
LW_THIN = 13
LEFT = TextEntityAlignment.MIDDLE_LEFT

TEXT: dict[str, dict[str, str]] = {
    "grid": {"ru": "Ввод {v} В", "uk": "Введення {v} В"},
    "reserve": {"ru": "резервная шина", "uk": "резервна шина"},
    "master": {"ru": "мастер-выключатель", "uk": "майстер-вимикач"},
    "pe": {"ru": "PE", "uk": "PE"},
    "table": {"ru": "Аппараты щита", "uk": "Апарати щита"},
    "id": {"ru": "Поз.", "uk": "Поз."},
    "purpose": {"ru": "Назначение", "uk": "Призначення"},
    "device": {"ru": "Аппарат", "uk": "Апарат"},
    "cable": {"ru": "Кабель", "uk": "Кабель"},
    "p": {"ru": "P, кВт", "uk": "P, кВт"},
    "i": {"ru": "I, А", "uk": "I, А"},
    "installed": {"ru": "Установленная", "uk": "Встановлена"},
    "calc": {
        "ru": "Расчётная: Кс {k} → {p} кВт, {i} А; ввод {inp}",
        "uk": "Розрахункова: Кп {k} → {p} кВт, {i} А; введення {inp}",
    },
    "assumed": {
        "ru": "* — допущение: мощность типовая по виду точки, автомат подобран по группе, "
        "кабель — по виду точек; уточните (power у точки, groups и cables в electrical.yaml)",
        "uk": "* — припущення: потужність типова за видом точки, автомат підібрано за групою, "
        "кабель — за видом точок; уточніть (power у точки, groups і cables в electrical.yaml)",
    },
    "weak": {"ru": "Слабые места:", "uk": "Слабкі місця:"},
    "none": {"ru": "Слабых мест не найдено", "uk": "Слабких місць не знайдено"},
}


def text(key: str, language: Language, **kw_: object) -> str:
    return TEXT[key][language].format(**kw_)


@dataclass(frozen=True)
class PanelDrawing:
    """Panel fitted to its space: module m and rails."""

    m: float
    rows: tuple[tuple[Device, ...], ...]
    per_row: int
    external: bool  # inverter or plug right of the panel

    @property
    def box_w(self) -> float:
        return (self.per_row + 2 * PAD) * self.m

    @property
    def width(self) -> float:
        return self.box_w + (SIDE * self.m if self.external else 0.0)

    @property
    def height(self) -> float:
        return (LEAD + 2 * PAD + len(self.rows) * ROW) * self.m


def fit_panel(panel: BoardPanel, width: float, height: float) -> PanelDrawing | None:
    """Panel at the largest module that fits; None if it does not fit even with M_MIN. With an
    enclosure chosen (choose_enclosure) the sheet shows its rails as they are: its rail width and
    the devices by its rails (panel.rows), as the viewer and the estimate do. Without one the
    rail width (12, 18 or 24 modules) is the one that gives the largest module."""
    external = panel.backup is not None
    if panel.enclosure is not None and panel.rows:
        options = [(panel.enclosure.per_row, [list(r) for r in panel.rows])]
    else:
        options = [(n, din_rows(panel.devices, n)) for n in (12, 18, 24)]
    best: PanelDrawing | None = None
    for per_row, rows in options:
        a = per_row + 2 * PAD + (SIDE if external else 0.0)
        b = LEAD + 2 * PAD + len(rows) * ROW
        m = min(M_MAX, width / a, height / b)
        if m >= M_MIN and (best is None or m > best.m):
            best = PanelDrawing(m, tuple(tuple(r) for r in rows), per_row, external)
    return best


def _gutter_labels(
    layout: BaseLayout, g: PanelGroup, x: float, top: float, m: float, color: int
) -> None:
    """Group wire down from the breaker with vertical labels on both sides."""
    bottom = top - (GUTTER - 0.4) * m
    polyline(layout, [Vec(x, top), Vec(x, bottom)], color, LW_WIRE, E_PANEL_WIRE.name)
    layout.add_circle(
        (x, bottom), 0.15 * m, dxfattribs={"layer": E_PANEL_WIRE.name, "true_color": color}
    )
    th = min(TEXT_MAX * 0.9, GUTTER_TEXT * m)
    room = (GUTTER - 1.0) * m
    star = ASSUMED if g.assumed else ""
    left = clip(g.purpose, room, th)
    cable = g.cable + (ASSUMED if g.cable_assumed else "")
    right = clip(f"{cable} · {kw(g.power)} кВт{star}", room, th)
    panel_text_at(layout, left, Vec(x - 0.28 * m, bottom + 0.3 * m), th, angle=90, align=LEFT)
    panel_text_at(
        layout, right, Vec(x + 0.28 * m, bottom + 0.3 * m), th, color=color, angle=90, align=LEFT
    )


def draw_panel_front(
    layout: BaseLayout,
    panel: BoardPanel,
    fit: PanelDrawing,
    top_left: Vec,
    colors: dict[str, int],
    name: str,
    language: Language,
) -> None:
    """Panel front view from the top-left corner of its space on the sheet."""
    m = fit.m
    groups = {g.group: g for g in panel.groups}
    x0 = top_left.x
    box_top = top_left.y - LEAD * m
    box_bottom = top_left.y - fit.height
    x1 = x0 + fit.box_w
    th = min(TEXT_MAX, 0.35 * m)
    title = panel_title(panel, name, language)
    panel_text_at(layout, title, Vec(x0, top_left.y + 0.9 * m), th * 1.2, align=LEFT)
    with tagged(layout, "board", "board"):
        rect(layout, x0, box_bottom, x1, box_top, lineweight=LW_BOX, true_color=DARK)
        rect(
            layout,
            x0 + 0.4 * m,
            box_bottom + 0.4 * m,
            x1 - 0.4 * m,
            box_top - 0.4 * m,
            lineweight=LW_THIN,
            true_color=GREY,
        )
    places: dict[str, tuple[float, float]] = {}  # device id → (centre x, top)
    rcds = {g: d for d in panel.devices if d.kind is DeviceKind.RCD for g in d.feeds}
    for r, row in enumerate(fit.rows):
        top = box_top - (PAD + r * ROW) * m
        dev_top = top - HEAD * m
        rail_y = dev_top - BODY * m / 2
        # DIN rail behind the devices
        fill(
            layout,
            x0 + PAD * m * 0.6,
            rail_y - 0.35 * m,
            x1 - PAD * m * 0.6,
            rail_y + 0.35 * m,
            0xC8C8C8,
        )
        x = x0 + PAD * m
        segments: list[_Segment] = []
        for d in row:
            w = d.modules * m
            with tagged(layout, "device", d.key.partition(":")[2]):
                color = color_of(d.group, colors) or DARK
                draw_device(layout, d, x, dev_top, m, color)
                panel_text_at(layout, d.id, Vec(x + w / 2, dev_top + 0.8 * m), th)
                g = groups.get(d.group or "")
                if g is not None:
                    _gutter_labels(layout, g, x + w / 2, dev_top - BODY * m, m, color)
                elif d.kind is DeviceKind.SPD:
                    pe = dev_top - BODY * m - 1.2 * m
                    polyline(
                        layout,
                        [Vec(x + w / 2, dev_top - BODY * m), Vec(x + w / 2, pe)],
                        0x2E8B2E,
                        LW_WIRE,
                    )
                    panel_text_at(layout, text("pe", language), Vec(x + w / 2, pe - 0.5 * m), th)
            places[d.id] = (x + w / 2, dev_top)
            under = rcds.get(d.group or "") if d.kind is DeviceKind.BREAKER else None
            segments.append(_Segment(d, x, x + w, under))
            x += w
        _draw_busbars(layout, segments, top, dev_top, m, th, language)
        _draw_rcd_blocks(layout, segments, top, m, th)
    # Supply from above into the main breaker
    if "QS1" in places:
        cx, top = places["QS1"]
        with tagged(layout, "device", "QS1"):
            polyline(
                layout, [Vec(cx, top_left.y), Vec(cx, top)], INPUT_WIRE, LW_WIRE, E_PANEL_WIRE.name
            )
            panel_text_at(
                layout,
                text("grid", language, v=400 if panel.phases == 3 else 230),
                Vec(cx + 0.5 * m, top_left.y - 0.6 * m),
                th,
                align=LEFT,
            )
    if fit.external:
        _draw_external(layout, panel, places, x1, box_top, m, th, language)


@dataclass(frozen=True)
class _Segment:
    """A device on its rail, sheet mm: from a to b; under — the shared RCD that feeds it."""

    device: Device
    a: float
    b: float
    under: Device | None = None

    @property
    def block(self) -> Device | None:
        """The shared RCD of its block: the RCD itself or the RCD of a breaker under it."""
        return self.device if self.device.kind is DeviceKind.RCD else self.under

    @property
    def bus(self) -> tuple[bool, bool, str | None]:
        """Which busbar piece the device hangs on: backup or main, behind the master switch
        contactor or not (a contactor itself hangs on its bus), the output of a shared RCD."""
        d = self.device
        master = d.master and d.kind is not DeviceKind.CONTACTOR
        return d.reserve, master, self.under.id if self.under is not None else None


def _draw_busbars(
    layout: BaseLayout,
    segments: Sequence[_Segment],
    top: float,
    dev_top: float,
    m: float,
    th: float,
    language: Language,
) -> None:
    """Busbar above the devices of a rail: main and backup as separate pieces, each split again
    by the master switch contactor; the breakers under a shared RCD on a short piece of their
    own, fed by a jumper from the RCD output, and the bus of the rail breaks under them."""
    bus_y = dev_top + 0.25 * m
    for (reserve, master, rcd), run in groupby(enumerate(segments), key=lambda s: s[1].bus):
        items = list(run)
        first, last = items[0][1], items[-1][1]
        a, b = first.a + 0.3 * m, last.b - 0.3 * m
        color = MASTER if master else RESERVE if reserve else BUS
        nxt = items[-1][0] + 1
        if rcd is None and nxt < len(segments) and segments[nxt].under is last.device:
            b = last.a + 0.7 * m  # the bus feeds the RCD input and ends there
        if rcd is None:
            polyline(layout, [Vec(a, bus_y), Vec(b, bus_y)], color, LW_DEV)
            continue
        prev = items[0][0] - 1
        with tagged(layout, "device", rcd):
            if prev >= 0 and segments[prev].device is first.under:
                a = segments[prev].b - 0.5 * m  # jumper from the RCD output onto its piece
                polyline(layout, [Vec(a, dev_top), Vec(a, bus_y)], color, LW_DEV)
            polyline(layout, [Vec(a, bus_y), Vec(b, bus_y)], color, LW_DEV)
    # Frames of the backup bus and of the groups behind the master switch
    for reserve, master in ((False, True), (True, False), (True, True)):
        xs = [s for s in segments if s.bus[:2] == (reserve, master)]
        if not xs:
            continue
        a, b = xs[0].a + 0.3 * m, xs[-1].b - 0.3 * m
        color = MASTER if master else RESERVE
        y0 = dev_top - BODY * m - 0.3 * m
        pad = 0.25 * m if master and reserve else 0.5 * m  # inside the backup frame
        layout.add_lwpolyline(
            [
                (a - pad, y0),
                (b + pad, y0),
                (b + pad, top + 0.1 * m),
                (a - pad, top + 0.1 * m),
            ],
            close=True,
            dxfattribs={"layer": E_PANEL.name, "true_color": color},
        )
        label = text("master" if master else "reserve", language)
        align = TextEntityAlignment.MIDDLE_LEFT if master else TextEntityAlignment.MIDDLE_RIGHT
        panel_text_at(
            layout,
            label,
            Vec(a if master else b, y0 - 0.5 * m),
            th * 0.9,
            color=color,
            align=align,
        )


def _draw_rcd_blocks(
    layout: BaseLayout, segments: Sequence[_Segment], top: float, m: float, th: float
) -> None:
    """A bracket over each shared RCD block of a rail (the RCD and the breakers it feeds) with
    "QD1 · УЗО розеток: спальная зона" above it: which breakers the RCD protects."""
    for rcd, run in groupby(segments, key=lambda s: s.block):
        if rcd is None:
            continue
        items = list(run)
        a, b = items[0].a + 0.15 * m, items[-1].b - 0.15 * m
        y = top - 0.75 * m
        h = th * 0.85
        with tagged(layout, "device", rcd.id):
            polyline(
                layout,
                [Vec(a, y - 0.2 * m), Vec(a, y), Vec(b, y), Vec(b, y - 0.2 * m)],
                DARK,
                LW_THIN,
            )
            caption = clip(f"{rcd.id} · {rcd.title}", b - a, h)
            panel_text_at(layout, caption, Vec(a, top - 0.35 * m), h, align=LEFT)


def _draw_external(
    layout: BaseLayout,
    panel: BoardPanel,
    places: dict[str, tuple[float, float]],
    box_right: float,
    box_top: float,
    m: float,
    th: float,
    language: Language,
) -> None:
    """Inverter or power plug right of the panel, and the wire to the backup switch."""
    key = panel.backup or "plug"
    ext_id = "U1" if key == "inverter" else "XP1"
    bx0, bx1 = box_right + 1.5 * m, box_right + (SIDE - 0.3) * m
    by1 = box_top - PAD * m
    by0 = by1 - 4.0 * m
    with tagged(layout, "device", ext_id):
        fill(layout, bx0, by0, bx1, by1, 0xF4F4F4)
        rect(layout, bx0, by0, bx1, by1, lineweight=LW_DEV, true_color=DARK)
        panel_text_at(layout, ext_id, Vec((bx0 + bx1) / 2, by1 - 0.8 * m), th)
        name = panel_text(key, language)
        words = name.split(" ")
        half = (len(words) + 1) // 2
        for k, line in enumerate((" ".join(words[:half]), " ".join(words[half:]))):
            at = Vec((bx0 + bx1) / 2, by1 - (2.0 + k * 0.9) * m)
            panel_text_at(layout, clip(line, bx1 - bx0 - 0.3 * m, th * 0.9), at, th * 0.9)
        target = places.get("KM1") or places.get("SA1")
        if target is not None:
            cx, top = target
            y = box_top - 0.2 * m
            polyline(
                layout,
                [
                    Vec(bx0, by1 - 3.2 * m),
                    Vec(bx0 - 0.7 * m, by1 - 3.2 * m),
                    Vec(bx0 - 0.7 * m, y),
                    Vec(cx, y),
                    Vec(cx, top),
                ],
                RESERVE,
                LW_WIRE,
                E_PANEL_WIRE.name,
            )
        feed = places.get("QS2")
        if feed is not None:
            cx, top = feed
            y = box_top - 0.6 * m
            polyline(
                layout,
                [
                    Vec(cx, top),
                    Vec(cx, y),
                    Vec(bx0 - 1.0 * m, y),
                    Vec(bx0 - 1.0 * m, by1 - 1.0 * m),
                    Vec(bx0, by1 - 1.0 * m),
                ],
                INPUT_WIRE,
                LW_WIRE,
                E_PANEL_WIRE.name,
            )
