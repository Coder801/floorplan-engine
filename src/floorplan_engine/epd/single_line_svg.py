"""Drawing pieces of the single-line diagram (single_line.py): what the drawing reads of the panel
page (PanelInfo), the SVG writer in mm (Svg), the device symbols after IEC 60617 and the device
captions in the project language.

Symbols: breaker — contact with a cross, RCD — contact with a sensing box, RCBO — both,
contactor — contact with a half-circle, voltage relay — box "U", other devices — a box with
their id. Values the calculation assumed carry "*" (ASSUMED), as in the viewer.
"""

from __future__ import annotations

import html
from dataclasses import dataclass
from typing import Any

from floorplan_engine.model.texts import Language

ASSUMED = "*"  # after a value the calculation assumed, as in the viewer tables

# What a device is, under its id: the abbreviations of the panel device table of the viewer
# (electrical/panel_text.SHORT_NAME, explained by DEVICE_LEGEND under the diagram); poles of
# breakers, RCBOs and RCDs are added by kind_name
KIND: dict[str, dict[Language, str]] = {
    "input": {"ru": "АВ", "uk": "АВ"},
    "breaker": {"ru": "АВ", "uk": "АВ"},
    "feed": {"ru": "АВ", "uk": "АВ"},
    "output": {"ru": "АВ", "uk": "АВ"},
    "diff": {"ru": "АВДТ", "uk": "АВДТ"},
    "rcd": {"ru": "УЗО", "uk": "ПЗВ"},
    "contactor": {"ru": "Контактор", "uk": "Контактор"},
    "relay": {"ru": "Реле напряжения", "uk": "Реле напруги"},
    "spd": {"ru": "УЗИП", "uk": "ПЗІП"},
    "changeover": {"ru": "Переключатель", "uk": "Перемикач"},
    "ats": {"ru": "АВР", "uk": "АВР"},
    "inverter": {"ru": "Инвертор", "uk": "Інвертор"},
    "generator": {"ru": "Генератор", "uk": "Генератор"},
}
TEXT: dict[str, dict[Language, str]] = {
    "installed": {"ru": "Pу", "uk": "Pв"},
    "demand": {"ru": "Kс", "uk": "Kп"},
    "calculated": {"ru": "Pр", "uk": "Pр"},
    "current": {"ru": "Iр", "uk": "Iр"},
    "kw": {"ru": "кВт", "uk": "кВт"},
    "a": {"ru": "А", "uk": "А"},
    "m": {"ru": "м", "uk": "м"},
    "one_phase": {"ru": "230 В, 1 фаза", "uk": "230 В, 1 фаза"},
    "three_phase": {"ru": "400 В, 3 фазы", "uk": "400 В, 3 фази"},
    "input": {"ru": "ввод", "uk": "ввід"},
    "coil": {"ru": "катушка", "uk": "котушка"},
    "npe_yes": {"ru": "связь N–PE в резерве", "uk": "зв'язок N–PE в резерві"},
    "npe_unknown": {"ru": "связь N–PE в резерве?", "uk": "зв'язок N–PE в резерві?"},
    "npe_no": {"ru": "связи N–PE в резерве нет", "uk": "зв'язку N–PE в резерві немає"},
}

# Sizes, mm
PAD = 5.0  # inside the frame
DEVICE_H = 9.0  # a device symbol, top to bottom
FONT = 3.0  # text: about 8.5 pt
SMALL = 2.5  # table headings, second lines
LINE = 0.35  # wires
INK = "#1d2330"
MUTED = "#6b7280"
RULE = "#d9dce1"
ALERT = "#c62828"
CROSS_KINDS = ("breaker", "diff", "input", "feed", "output")


@dataclass(frozen=True)
class PanelInfo:
    """What the drawing reads of the panel page, once."""

    groups: dict[str, dict[str, Any]]
    lengths: dict[str, str]  # group → cable length, m, from the wiring (formatted)
    flagged: frozenset[str]  # groups with a major warning
    input_assumed: bool
    contactors: tuple[str, ...]  # ids, for the control circuit caption
    npe: bool | None
    language: Language


class Svg:
    """Collects the drawing; coordinates in mm inside the frame."""

    def __init__(self, info: PanelInfo) -> None:
        self.parts: list[str] = []
        self.info = info
        self.language = info.language

    def line(
        self,
        x1: float,
        y1: float,
        x2: float,
        y2: float,
        stroke: str = INK,
        width: float = LINE,
        dash: bool = False,
    ) -> None:
        dashes = ' stroke-dasharray="1 0.8"' if dash else ""
        self.parts.append(
            f'<path d="M{n(x1)} {n(y1)}L{n(x2)} {n(y2)}" stroke="{stroke}"'
            f' stroke-width="{n(width)}"{dashes}/>'
        )

    def path(self, d: str, stroke: str = INK, width: float = LINE) -> None:
        self.parts.append(f'<path d="{d}" stroke="{stroke}" stroke-width="{n(width)}"/>')

    def rect(
        self,
        x: float,
        y: float,
        w: float,
        h: float,
        fill: str = "#ffffff",
        line: bool = True,
        dash: bool = False,
    ) -> None:
        stroke = f' stroke="{INK}" stroke-width="{n(LINE)}"' if line else ""
        dashes = ' stroke-dasharray="1 0.8"' if dash else ""
        self.parts.append(
            f'<rect x="{n(x)}" y="{n(y)}" width="{n(w)}" height="{n(h)}"'
            f' fill="{fill}"{stroke}{dashes}/>'
        )

    def circle(self, x: float, y: float, r: float, fill: str = INK) -> None:
        stroke = f' stroke="{INK}" stroke-width="{n(LINE)}"' if fill != INK else ""
        self.parts.append(f'<circle cx="{n(x)}" cy="{n(y)}" r="{n(r)}" fill="{fill}"{stroke}/>')

    def dot(self, x: float, y: float) -> None:
        self.circle(x, y, 0.8)

    def text(
        self,
        x: float,
        y: float,
        value: str,
        size: float = FONT,
        anchor: str = "start",
        colour: str = INK,
        bold: bool = False,
        down: bool = False,
    ) -> None:
        if not value:
            return
        turn = f' transform="rotate(90 {n(x)} {n(y)})"' if down else ""
        weight = ' font-weight="600"' if bold else ""
        self.parts.append(
            f'<text x="{n(x)}" y="{n(y)}" font-size="{n(size)}" text-anchor="{anchor}"'
            f' dominant-baseline="central" fill="{colour}"{weight}{turn}>'
            f"{html.escape(value)}</text>"
        )

    def caption(self, x: float, y: float, device: dict[str, Any], anchor: str = "start") -> None:
        """Id in bold, then what the device is and its label, beside a symbol starting at y."""
        self.text(x, y + 2.2, str(device["id"]), anchor=anchor, bold=True)
        self.text(x, y + 5.6, kind_name(device, self.language), SMALL, anchor=anchor)
        self.text(x, y + 8.8, self.label(device), SMALL, anchor=anchor, colour=MUTED)

    def label(self, device: dict[str, Any]) -> str:
        """The rating, starred when the calculation assumed it (the input: panel.input)."""
        assumed = device.get("assumed") or (device["kind"] == "input" and self.info.input_assumed)
        return str(device.get("label") or "") + (ASSUMED if assumed else "")

    def svg(self, w: float, h: float) -> str:
        """The drawing in its frame: PAD all round, the frame on the edge."""
        fw, fh = w + 2 * PAD, h + 2 * PAD
        frame = (
            f'<rect x="0.25" y="0.25" width="{n(fw - 0.5)}" height="{n(fh - 0.5)}"'
            f' stroke="{INK}" stroke-width="0.5"/>'
        )
        return (
            f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 {n(fw)} {n(fh)}"'
            f' width="{n(fw)}mm" height="{n(fh)}mm" fill="none" stroke-linecap="round"'
            f' stroke-linejoin="round">{frame}<g transform="translate({n(PAD)} {n(PAD)})">'
            f"{''.join(self.parts)}</g></svg>"
        )


def symbol(out: Svg, device: dict[str, Any], x: float, y: float) -> None:
    """The device symbol between y and y + DEVICE_H, leads included, on the vertical at x."""
    kind = device["kind"]
    h = DEVICE_H
    if kind not in (*CROSS_KINDS, "rcd", "contactor"):
        mark = "U" if kind == "relay" else str(device["id"])
        out.line(x, y, x, y + 1.5)
        out.rect(x - 3.0, y + 1.5, 6.0, h - 3.0)
        out.text(x, y + h / 2, mark, FONT if len(mark) == 1 else SMALL - 0.4, anchor="middle")
        out.line(x, y + h - 1.5, x, y + h)
        return
    fixed, hinge = y + 2.0, y + h - 2.0
    out.line(x, y, x, fixed)
    out.line(x, hinge, x, y + h)
    out.line(x, hinge, x - 2.7, fixed + 0.5)
    if kind in CROSS_KINDS:
        d = 0.9
        out.line(x - d, fixed - d, x + d, fixed + d)
        out.line(x - d, fixed + d, x + d, fixed - d)
    if kind == "contactor":
        out.path(f"M{n(x - 1.1)} {n(fixed)}A1.1 1.1 0 0 0 {n(x + 1.1)} {n(fixed)}")
    if kind in ("rcd", "diff"):
        mid = (fixed + hinge) / 2 + 0.3
        out.line(x - 1.3, mid, x + 2.0, mid, dash=True)
        out.rect(x + 2.0, mid - 1.3, 2.6, 2.6)


def kind_name(device: dict[str, Any], language: Language) -> str:
    """What the device is, for the caption: АВ 1P, АВДТ 1P+N, УЗО 2P… (3P, 3P+N, 4P for a
    three-phase group, `phase` 3P); other kinds carry their poles in the label; unknown —
    nothing."""
    kind = str(device.get("kind") or "")
    name = KIND.get(kind, {}).get(language, "")
    three = device.get("phase") == "3P"
    poles = {"breaker": ("1P", "3P"), "diff": ("1P+N", "3P+N"), "rcd": ("2P", "4P")}.get(kind)
    return f"{name} {poles[three]}" if poles else name


def n(value: float) -> str:
    """A number in the SVG: at most two decimals, no trailing zeros."""
    return f"{value:.2f}".rstrip("0").rstrip(".")
