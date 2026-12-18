"""Estimate report as one HTML page, from a built .epd: the source of the estimate PDF.

The PDF service (pdf-generator-service, Playwright) opens this page and prints it to A4
(`format: "a4"`, `orientation` as here; viewport as wide as the sheet at 96 dpi — 794 px
portrait, 1123 px landscape — so the scale is 1). The page is laid out for A4 in mm: page size
and margins come from `@page`, table headers repeat on every page, a row does not break across
pages, the page number and the brand are in the bottom page margin (`@page` margin boxes,
Chromium 131+). No scripts and no external files: the font is IBM Plex Sans, as in the viewer,
cut down and embedded (epd/fonts, scripts/report_fonts.py), so the PDF does not depend on the
fonts of the PDF service; the page is ready as soon as it loads, and the same .epd and parts
always give the same HTML.

The look follows anvilco/html-pdf-invoice-template (MIT, Anvil Foundry Inc.): a header with the
project large on the left and the document on the right, quiet grey upper-case column headings,
rows without heavy rules, and a closing block with the grand total large and in colour.

Parts (`PARTS`), chosen in the download dialog:
  plan             electrical plan: the wiring sheet (`stage` wiring) cut to its drawing area
                   (`view`), black and white: light fills stay white, everything else is black;
                   always lying horizontally: a drawing taller than wide is turned a quarter;
                   lighting lines dashed, the rest solid; under it a short legend in a grid: the
                   two kinds of line, the junction box and the point symbols of the electrical
                   sheet legend (key `legend` of the electrical page)
  material_rough   rough materials: the estimate section of the wiring page (key `estimate`)
  material_finish  finish materials
  work_rough       rough work; what each item includes and its result (work scope) go to an
                   appendix after the closing block, the work table says so under its heading
  work_finish      finishing work
  panel            single-line diagram of the panel (epd/single_line.py), top down, in tiers
                   as wide as the page, from the panel page (`stage` panel, key `panel`);
                   always last, on a new page (on screen set off by a rule)
The plan part is drawn by report_plan.py, the estimate parts by report_estimate.py; the texts,
the font and the parts they share are in report_common.py.
An estimate that is not split into rough and finish materials (section `material`) is shown
with either materials part. Every priced estimate ends with a closing block: section
totals and their sum; finish materials are a bill of quantities without prices
(estimate/items.LISTED_SECTIONS): no total, a line saying prices come after the series is chosen,
outside the closing block. The estimate notes (where the prices come from, items without a
price, how the panel is counted) are for the studio and stay out of the report.
"""

from __future__ import annotations

import base64
from collections.abc import Sequence
from functools import cache
from pathlib import Path
from typing import Any

from floorplan_engine import BRAND
from floorplan_engine.electrical.panel_text import DEVICE_LEGEND
from floorplan_engine.epd.report_common import (
    ESTIMATE_PARTS,
    FONT,
    ORIENTATIONS,
    PARTS,
    Orientation,
    Part,
    escape,
    report_language,
    text,
)
from floorplan_engine.epd.report_estimate import (
    APPENDIX_CSS,
    CLOSING_CSS,
    LINES_CSS,
    estimate_section,
    is_volumes,
)
from floorplan_engine.epd.report_plan import PLAN_BOX_MM, PLAN_CSS, plan_section
from floorplan_engine.epd.single_line import assumed_any, single_line_svgs
from floorplan_engine.model.texts import Language

__all__ = [
    "ORIENTATIONS",
    "PARTS",
    "Orientation",
    "Part",
    "group_lengths",
    "parts_of",
    "report_filename",
    "report_html",
    "report_title",
]


# Single-line diagram on its page: the box it fits in (A4 minus margins and its heading)
PANEL_BOX_MM: dict[Orientation, tuple[float, float]] = {
    "portrait": (186.0, 245.0),
    "landscape": (273.0, 158.0),
}
# Brand as in the viewer (web/src/ui/Logo, pages/Gate): the "St" mark in a frame with two corners
# and the "Shtroba" wordmark, letters in Chakra Petch 600 turned into paths by
# scripts/brand_paths.py (the report loads no fonts)
LOGO_MARK = (
    "M0.82 -1.54V-2.86H2.53V-2.07L3.1 -1.5H6.38L6.97 -2.1V-4.04L6.39 -4.62H2.4L0.85 "
    "-6.15V-8.96L2.4 -10.5H7.02L8.56 -8.96V-7.62H6.85V-8.43L6.27 -9H3.15L2.56 -8.43V-6.69L3.15 "
    "-6.12H7.14L8.69 -4.58V-1.57L7.11 0H2.37ZM10.79 "
    "-1.48V-6.03H9.44V-7.47H10.81V-9.9H12.48V-7.47H14.77V-6.03H12.48V-2.02L13.06 "
    "-1.44H14.77V0H12.27Z"
)
LOGO_MARK_X = 8.39  # the letters centred in the -2 0 36 32 box, baseline 21.5
LOGO_WORD = (
    "M0.99 -1.85V-3.44H3.04V-2.48L3.73 -1.8H7.65L8.37 -2.52V-4.84L7.67 -5.54H2.88L1.03 "
    "-7.38V-10.75L2.88 -12.6H8.42L10.28 -10.75V-9.14H8.23V-10.12L7.52 -10.8H3.78L3.08 "
    "-10.12V-8.03L3.78 -7.34H8.57L10.42 -5.49V-1.89L8.53 0H2.84ZM12.85 -12.85H14.89V-7.42L16.43 "
    "-8.96H19.26L21.15 -7.07V0H19.12V-6.52L18.41 -7.22H16.76L14.89 -5.33V0H12.85ZM24.57 "
    "-1.78V-7.24H22.95V-8.96H24.61V-11.88H26.6V-8.96H29.36V-7.24H26.6V-2.43L27.31 "
    "-1.73H29.36V0H26.35ZM31.43 -8.96H33.32V-7.43L34.81 -8.96H37.3V-7.22H35.26L33.46 "
    "-5.38V0H31.43ZM38.83 -1.8V-7.16L40.61 -8.96H45.58L47.38 -7.16V-1.8L45.58 0H40.61ZM44.62 "
    "-1.71 45.34 -2.43V-6.53L44.62 -7.25H41.58L40.86 -6.53V-2.43L41.58 -1.71ZM49.9 "
    "-1.85V-12.85H51.93V-7.56L53.39 -8.96H56.61L58.41 -7.16V-1.8L56.61 0H51.73ZM55.62 -1.75 "
    "56.38 -2.5V-6.46L55.62 -7.22H53.71L51.93 -5.44V-2.5L52.69 -1.75ZM60.66 -1.6V-3.73L62.26 "
    "-5.31H66.89V-6.64L66.22 -7.31H63.4L62.73 -6.64V-6.07H60.73V-7.11L62.57 -8.96H67.05L68.89 "
    "-7.11V0H67.03V-1.39L65.59 0H62.26ZM65.39 -1.6 66.89 -3.04V-3.8H63.23L62.66 "
    "-3.24V-2.14L63.2 -1.6Z"
)
LOGO_WORD_WIDTH = 69.97


def parts_of(values: Sequence[str]) -> tuple[Part, ...]:
    """Parts by name in report order, without repeats; an unknown name is a ValueError."""
    unknown = [v for v in values if v not in PARTS]
    if unknown:
        raise ValueError(f"неизвестные части: {', '.join(unknown)}; есть: {', '.join(PARTS)}")
    return tuple(p for p in PARTS if p in values)


def report_title(parts: Sequence[Part], language: Language, volumes: bool = False) -> str:
    """The document the report is: the estimate when it holds an estimate part (or nothing),
    otherwise the plan or the single-line diagram; the PDF file is named after it too. volumes:
    the estimate has no prices, a bill of quantities."""
    if any(p in ESTIMATE_PARTS for p in parts) or not parts:
        return text("volumes" if volumes else "estimate", language)
    return text("plan" if "plan" in parts else "panel", language)


def report_filename(manifest: dict[str, Any], parts: Sequence[Part], volumes: bool = False) -> str:
    """The PDF file name: "<project> — <document>.pdf"; characters a file system refuses
    (/ \\ : * ? " < > |) become spaces."""
    project = str((manifest.get("project") or {}).get("name") or "").strip()
    title = report_title(parts, report_language(manifest), volumes)
    name = f"{project} — {title}" if project else title
    safe = "".join(" " if c in '/\\:*?"<>|' or ord(c) < 32 else c for c in name)
    return " ".join(safe.split()) + ".pdf"


def report_html(
    manifest: dict[str, Any],
    wiring: dict[str, Any] | None,
    parts: Sequence[Part],
    orientation: Orientation = "portrait",
    panel: dict[str, Any] | None = None,
    legend: Sequence[dict[str, Any]] = (),
) -> str:
    """The report page: manifest of the .epd, its wiring page (None: none in the build), the
    chosen parts, the A4 orientation, the `panel` key of its panel page (None: no panel) and the
    `legend` of the electrical page (point symbols for the plan legend).
    Without parts it is the title only.

    Sections are independent in style: each is a <section> with its own root class (`r-head`,
    `r-plan`, `r-lines`, `r-closing`), its CSS sits next to its function and selects only inside
    that class, and the page takes the CSS of the sections it holds. Nothing is shared but the
    page box (`@page`, the body margin)."""
    language = report_language(manifest)
    project = str((manifest.get("project") or {}).get("name") or "")
    estimate = (wiring or {}).get("estimate")
    chosen = [p for p in parts if p in ESTIMATE_PARTS]
    title = report_title(parts, language, is_volumes(wiring))
    body = [_header(project, title)]
    styles = [_page_css(project, orientation, language), HEAD_CSS]
    if "plan" in parts:
        body.append(plan_section(wiring, language, PLAN_BOX_MM[orientation], legend))
        styles.append(PLAN_CSS)
    if chosen:
        body.append(estimate_section(estimate, chosen, language))
        styles += [LINES_CSS, CLOSING_CSS, APPENDIX_CSS]
    if "panel" in parts:
        body.append(_panel(panel, wiring, language, PANEL_BOX_MM[orientation]))
        styles.append(PANEL_CSS)
    return "".join(
        [
            "<!doctype html>",
            f'<html lang="{language}"><head><meta charset="utf-8">',
            f"<title>{escape(project or title)} · {escape(title)}</title>",
            f"<style>{''.join(styles)}</style>",
            "</head><body>",
            *body,
            "</body></html>",
        ]
    )


FONTS_DIR = Path(__file__).parent / "fonts"


@cache
def _font_faces() -> str:
    """IBM Plex Sans 400 and 600 (cut down and renamed, scripts/report_fonts.py) as data URIs."""
    faces = []
    for style, weight in (("Regular", 400), ("SemiBold", 600)):
        data = (FONTS_DIR / f"ShtrobaReportSans-{style}.woff2").read_bytes()
        faces.append(
            '@font-face { font-family: "Shtroba Report Sans"; font-style: normal;'
            f" font-weight: {weight}; src: url(data:font/woff2;base64,"
            f'{base64.b64encode(data).decode("ascii")}) format("woff2"); }}'
        )
    return "".join(faces)


def _page_css(project: str, orientation: Orientation, language: Language) -> str:
    """The page box: A4, margins, the brand and the page number in the bottom margin."""
    footer = _css_string(f"{BRAND} · {project}" if project else BRAND)
    number = f'"{text("page", language)} " counter(page) " {text("of", language)} " counter(pages)'
    margin = f"font: 7.5pt {FONT}; color: #777;"
    return _font_faces() + (
        f"@page {{ size: A4 {orientation}; margin: 12mm 12mm 16mm;"
        f" @bottom-left {{ content: {footer}; {margin} }}"
        f" @bottom-right {{ content: {number}; {margin} }} }}"
        "html, body { margin: 0; padding: 0; background: #fff; }"
        # On screen (the page opened from the viewer) the report is a column, not the full window
        "@media screen { body { max-width: 1024px; margin: 0 auto; padding: 24px 16px; } }"
    )


def _header(project: str, title: str) -> str:
    """One line: the brand, the project, the document on the right; a rule under it."""
    return "".join(
        [
            f'<section class="r-head">{_brand()}',
            f'<div class="r-head__project">{escape(project)}</div>',
            f'<div class="r-head__title">{escape(title)}</div></section>',
        ]
    )


def _brand() -> str:
    """Mark and wordmark, as on the viewer login page; the name stays readable as text."""
    return "".join(
        [
            f'<div class="r-head__brand" role="img" aria-label="{BRAND}">',
            '<svg class="r-head__mark" viewBox="-2 0 36 32">',
            '<path d="M-.5 11V1.5H9M32.5 21v9.5H23" fill="none" stroke="currentColor"',
            ' stroke-width="3" stroke-linecap="square"/>',
            f'<path d="{LOGO_MARK}" transform="translate({LOGO_MARK_X} 21.5)"',
            ' fill="currentColor"/>',
            "</svg>",
            f'<svg class="r-head__word" viewBox="0 -18.5 {LOGO_WORD_WIDTH} 24">',
            f'<path d="{LOGO_WORD}" fill="currentColor"/></svg>',
            "</div>",
        ]
    )


HEAD_CSS = f"""
.r-head {{ font: 10pt/1.3 {FONT}; color: #1d2330; display: flex; align-items: center;
  gap: 6mm; padding-bottom: 3mm; border-bottom: 0.4mm solid #1d2330; }}
.r-head__brand {{ display: flex; align-items: center; gap: 1.6mm; flex: none; }}
.r-head__mark {{ height: 6.5mm; width: 7.3mm; overflow: visible; }}
.r-head__word {{ height: 4.9mm; width: auto; }}
.r-head__project {{ flex: 1 1 auto; min-width: 0; font-size: 12pt; font-weight: 600;
  padding-left: 6mm; border-left: 0.3mm solid #ccc; }}
.r-head__title {{ flex: none; font-size: 10pt; color: #555; }}
"""


def _css_string(value: str) -> str:
    """A CSS string literal for `content`, safe inside <style>: quotes, backslashes and "<" are
    CSS escapes (a project named "</style>" does not end the style sheet)."""
    out = value.replace("\\", "\\5C ").replace('"', "\\22 ").replace("<", "\\3C ")
    return '"' + out.replace("\n", " ") + '"'


# --- Single-line diagram ---------------------------------------------------------


def _panel(
    panel: dict[str, Any] | None,
    wiring: dict[str, Any] | None,
    language: Language,
    box: tuple[float, float],
) -> str:
    """The single-line diagram: tiers as wide as the page column (box[0]), each kept whole;
    cable lengths from the groups table of the wiring page; under it the abbreviations, the
    assumption mark and the warnings of the panel calculation (major ones first)."""
    title = f'<h2 class="r-panel__title">{escape(text("panel", language))}</h2>'
    note = f'<p class="r-panel__note">{escape(text("panel_note", language))}</p>'
    if not panel:
        drawing = f'<p class="r-panel__empty">{escape(text("no_panel", language))}</p>'
    else:
        grid = str((panel.get("texts") or {}).get("grid") or "")
        keys = ("group", "device", "cable", "power", "current", "purpose")
        headings = {k: text(f"col_{k}", language) for k in keys}
        lengths = group_lengths(wiring)
        tiers = single_line_svgs(panel, grid, headings, box[0], language, lengths)
        drawing = "".join(f'<div class="r-panel__tier">{svg}</div>' for svg in tiers)
        notes = [DEVICE_LEGEND[language]]
        if assumed_any(panel):
            notes.append(text("assumed_note", language))
        drawing += "".join(f'<p class="r-panel__legend">{escape(n)}</p>' for n in notes)
        drawing += _panel_warnings(panel, language)
    return f'<section class="r-panel">{title}{note}{drawing}</section>'


def group_lengths(wiring: dict[str, Any] | None) -> dict[str, str]:
    """Cable length per group, m, as the groups table of the wiring page writes it: the row's
    `group` and the cell of the column headed "…, м"; no wiring or no such table — empty."""
    out: dict[str, str] = {}
    for table in (wiring or {}).get("tables") or []:
        columns = [str(c) for c in table.get("columns") or []]
        index = next((i for i, c in enumerate(columns) if c.endswith(", м")), None)
        if index is None:
            continue
        for row in table.get("rows") or []:
            cells = row.get("cells") or []
            if row.get("group") and len(cells) > index and cells[index]:
                out[str(row["group"])] = str(cells[index])
    return out


def _panel_warnings(panel: dict[str, Any], language: Language) -> str:
    """Weak spots of the calculation under the diagram, major ones first, each with its group."""
    warnings = [w for w in panel.get("warnings") or [] if w.get("text")]
    if not warnings:
        return ""
    warnings.sort(key=lambda w: w.get("severity") != "major")
    items = "".join(
        f'<li class="r-panel__warning r-panel__warning--{escape(w.get("severity") or "minor")}">'
        f"{escape(w['text'])}</li>"
        for w in warnings
    )
    return (
        f'<h3 class="r-panel__subtitle">{escape(text("panel_warnings", language))}</h3>'
        f'<ul class="r-panel__warnings">{items}</ul>'
    )


# On screen the diagram is set off from the estimate above by a rule; in print it starts a page
PANEL_CSS = f"""
.r-panel {{ font: 9.5pt/1.45 {FONT}; color: #1d2330; break-before: page; }}
@media screen {{ .r-panel {{ margin-top: 16mm; padding-top: 6mm;
  border-top: 0.5mm solid #1d2330; }} }}
.r-panel__title {{ font-size: 13pt; font-weight: 600; margin: 0 0 1mm; }}
.r-panel__note {{ color: #555; font-size: 8.5pt; margin: 0; }}
.r-panel__empty {{ color: #999; font-style: italic; }}
.r-panel__tier {{ break-inside: avoid; margin-top: 6mm; }}
.r-panel__tier svg {{ display: block; max-width: 100%; height: auto; margin: 0 auto; }}
.r-panel__legend {{ color: #555; font-size: 8pt; margin: 3mm 0 0; }}
.r-panel__subtitle {{ font-size: 9.5pt; font-weight: 600; margin: 6mm 0 1mm; break-after: avoid; }}
.r-panel__warnings {{ margin: 0; padding-left: 5mm; font-size: 8.5pt; line-height: 1.5; }}
.r-panel__warning--major {{ color: #c62828; }}
.r-panel__warning--minor {{ color: #555; }}
"""
