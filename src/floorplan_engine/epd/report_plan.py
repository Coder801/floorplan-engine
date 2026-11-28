"""The plan part of the estimate report (report.py, part `plan`): the wiring sheet cut to its
drawing area, black and white, always lying horizontally, with a short legend in a grid under it.

Light fills stay white, everything else is black; a drawing taller than wide is turned a
quarter; lighting lines are dashed, the rest solid. The legend holds the two kinds of line, the
junction box and the point symbols of the electrical sheet legend.
"""

from __future__ import annotations

import re
from collections.abc import Sequence
from typing import Any

from floorplan_engine.epd.report_common import FONT, Orientation, escape, text
from floorplan_engine.model.texts import Language

# Plan on the page: the box it fits in (A4 minus margins, the report title and the plan heading),
# the thinnest printed line and the lightness above which a colour prints white
PLAN_BOX_MM: dict[Orientation, tuple[float, float]] = {
    "portrait": (186.0, 196.0),
    "landscape": (273.0, 104.0),
}
MIN_STROKE_MM = 0.12
WHITE_ABOVE = 0.85

# Lighting lines on the plan: dash and gap in printed mm (scaled with the drawing on screen)
LIGHT_LAYER = "W-CABLE-LIGHT"
DASH_MM = (1.6, 1.0)
KEY_LINE_MM = (9.0, 0.35)  # legend line: length and width

_NUMBER = re.compile(r"-?\d+(?:\.\d+)?")
_COMMAND = re.compile(r"[MLQCZ]|-?\d+(?:\.\d+)?")


def plan_section(
    page: dict[str, Any] | None,
    language: Language,
    box: tuple[float, float],
    legend: Sequence[dict[str, Any]] = (),
) -> str:
    title = f'<h2 class="r-plan__title">{escape(text("plan", language))}</h2>'
    note = f'<p class="r-plan__note">{escape(text("plan_note", language))}</p>'
    if page is None:
        return (
            f'<section class="r-plan">{title}{note}<p class="r-plan__empty">'
            + escape(text("no_plan", language))
            + "</p></section>"
        )
    drawing = f'<div class="r-plan__drawing">{plan_svg(page, box)}</div>'
    keys = plan_legend(page, legend, language)
    return f'<section class="r-plan">{title}{note}{drawing}{keys}</section>'


def plan_legend(page: dict[str, Any], legend: Sequence[dict[str, Any]], language: Language) -> str:
    """Short legend under the plan, a grid of many rows and columns: solid and dashed lines,
    the junction box (from the plan itself) and the point symbols of the electrical sheet
    legend, all black and white."""
    keys = [
        (_key_line(dashed=False), text("legend_power", language)),
        (_key_line(dashed=True), text("legend_light", language)),
    ]
    box = _first_object(page.get("items", []), "W-BOX", "box:")
    if box:
        keys.append((_key_icon(box), text("legend_box", language)))
    keys += [(_key_icon(e["items"]), str(e["text"])) for e in legend if e.get("items")]
    cells = "".join(
        f'<div class="r-plan__key"><span class="r-plan__icon">{icon}</span>'
        f"<span>{escape(caption)}</span></div>"
        for icon, caption in keys
    )
    return f'<div class="r-plan__legend">{cells}</div>'


def _first_object(items: Sequence[dict[str, Any]], layer: str, kind: str) -> list[dict[str, Any]]:
    """Primitives of the first object of a kind on a layer (one junction box)."""
    first = next(
        (i.get("o") for i in items if i.get("l") == layer and str(i.get("o", "")).startswith(kind)),
        None,
    )
    return [i for i in items if first is not None and i.get("o") == first]


def _key_line(dashed: bool) -> str:
    length, width = KEY_LINE_MM
    dash = f' stroke-dasharray="{_n(DASH_MM[0])} {_n(DASH_MM[1])}"' if dashed else ""
    return (
        f'<svg viewBox="0 0 {_n(length)} 2" width="{_n(length)}mm" height="2mm">'
        f'<path d="M0 1H{_n(length)}" stroke="#000000" stroke-width="{_n(width)}"{dash}/></svg>'
    )


def _key_icon(items: Sequence[dict[str, Any]]) -> str:
    """Symbol primitives (sheet mm) as a small SVG at sheet size, black and white."""
    numbers = [float(n) for i in items for n in _NUMBER.findall(str(i["d"]))]
    xs, ys = numbers[0::2], numbers[1::2]
    pad = 0.4
    x0, y0 = min(xs) - pad, min(ys) - pad
    w, h = max(xs) - min(xs) + 2 * pad, max(ys) - min(ys) + 2 * pad
    paths = "".join(_path(i, 1.0) for i in items)
    return (
        f'<svg viewBox="{_n(x0)} {_n(y0)} {_n(w)} {_n(h)}" width="{_n(w)}mm" height="{_n(h)}mm"'
        f' stroke-linecap="round" stroke-linejoin="round">{paths}</svg>'
    )


PLAN_CSS = f"""
.r-plan {{ font: 9.5pt/1.45 {FONT}; color: #1d2330;
  break-after: page; }}
.r-plan__title {{ font-size: 11pt; font-weight: 600; margin: 5mm 0 0.5mm; }}
.r-plan__note {{ color: #555; font-size: 8.5pt; margin: 0; }}
.r-plan__empty {{ color: #999; font-style: italic; }}
.r-plan__drawing svg {{ display: block; width: 100%; height: auto; margin: 3mm 0 0; }}
.r-plan__legend {{ display: grid; grid-template-columns: repeat(auto-fill, minmax(44mm, 1fr));
  gap: 1.5mm 5mm; margin-top: 4mm; padding-top: 3mm; border-top: 0.2mm solid #ddd;
  font-size: 8pt; line-height: 1.25; color: #333; }}
.r-plan__key {{ display: flex; align-items: center; gap: 2mm; break-inside: avoid; }}
.r-plan__icon {{ flex: 0 0 10mm; display: flex; justify-content: center; align-items: center;
  height: 7mm; }}
.r-plan__icon svg {{ max-width: 10mm; max-height: 7mm; overflow: visible; }}
@media print {{ .r-plan__drawing svg {{ max-height: var(--plan-max-h); }} }}
"""


def plan_svg(page: dict[str, Any], box: tuple[float, float] = PLAN_BOX_MM["portrait"]) -> str:
    """The page drawing area as black-and-white SVG, lying horizontally: a drawing taller than
    wide is turned a quarter counter-clockwise. On the page it is as wide as the text column
    (PLAN_CSS); in print no taller than box[1] mm, so it stays on the first sheet. The mm size in
    the attributes (fit to box) is for the SVG on its own and sets the thinnest printed line."""
    width, height = page["size"]
    x0, y0, x1, y1 = page.get("view") or (0.0, 0.0, width, height)
    w, h = x1 - x0, y1 - y0
    turned = h > w
    vw, vh = (h, w) if turned else (w, h)
    scale = min(box[0] / vw, box[1] / vh)
    move = f"translate(0 {_n(w)}) rotate(-90) " if turned else ""
    paths = [_path(item, scale) for item in page.get("items", [])]
    return "".join(
        [
            f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 {_n(vw)} {_n(vh)}"',
            f' width="{_n(vw * scale)}mm" height="{_n(vh * scale)}mm"',
            f' style="--plan-max-h: {_n(box[1])}mm">',
            # Clipped to the drawing area: a print page narrower than the column (height cap)
            # leaves room at the sides, where the rest of the sheet would show
            f'<defs><clipPath id="r-plan-clip"><rect width="{_n(vw)}" height="{_n(vh)}"/>',
            "</clipPath></defs>",
            f'<g clip-path="url(#r-plan-clip)"><rect width="{_n(vw)}" height="{_n(vh)}"',
            ' fill="#ffffff"/>',
            f'<g transform="{move}translate({_n(-x0)} {_n(-y0)})"',
            ' stroke-linecap="round" stroke-linejoin="round">',
            *paths,
            "</g></g></svg>",
        ]
    )


def _path(item: dict[str, Any], scale: float) -> str:
    """One primitive, black and white; a lighting line is dashed, its pieces joined so the dash
    runs on instead of starting again at every piece of an arc."""
    colour = mono(str(item["c"]))
    if item["k"] == "f":
        return f'<path d="{item["d"]}" fill="{colour}"/>'
    stroke = max(float(item.get("w", 0.0)), MIN_STROKE_MM / scale)
    d, dash = str(item["d"]), ""
    if item.get("l") == LIGHT_LAYER and str(item.get("o", "")).startswith("wire:"):
        d = joined(d)
        dash = f' stroke-dasharray="{_n(DASH_MM[0] / scale)} {_n(DASH_MM[1] / scale)}"'
    return f'<path d="{d}" fill="none" stroke="{colour}" stroke-width="{_n(stroke)}"{dash}/>'


def joined(d: str) -> str:
    """Path without a move to the point where the pen already is: pieces drawn end to end
    (`M a L b M b L c`) become one line (`M a L b L c`)."""
    tokens = _COMMAND.findall(d)
    out: list[str] = []
    at: tuple[str, str] | None = None
    start: tuple[str, str] | None = None
    k = 0
    sizes = {"M": 2, "L": 2, "Q": 4, "C": 6, "Z": 0}
    while k < len(tokens):
        cmd = tokens[k]
        args = tokens[k + 1 : k + 1 + sizes[cmd]]
        k += 1 + sizes[cmd]
        if cmd == "M" and at == (args[0], args[1]):
            continue
        out.append(cmd + " ".join(args))
        if cmd == "M":
            start = (args[0], args[1])
        at = start if cmd == "Z" else (args[-2], args[-1])
    return "".join(out)


def mono(colour: str) -> str:
    """#rrggbb or #rrggbbaa → white for a light colour (label backings, light wall fills),
    black for the rest."""
    r, g, b = (int(colour[i : i + 2], 16) for i in (1, 3, 5))
    light = (0.2126 * r + 0.7152 * g + 0.0722 * b) / 255
    return "#ffffff" if light > WHITE_ABOVE else "#000000"


def _n(value: float) -> str:
    return f"{value:.2f}".rstrip("0").rstrip(".")
