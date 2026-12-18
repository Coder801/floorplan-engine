"""The estimate parts of the estimate report (report.py, parts `material_rough`, `material_finish`,
`work_rough`, `work_finish`): the estimate sections of the wiring page (key `estimate`) as tables,
the closing block and the appendix with the work scope.

An estimate that is not split into rough and finish materials (section `material`) is shown
with either materials part. Every priced estimate ends with a closing block: section totals and
their sum; finish materials are a bill of quantities without prices
(estimate/items.LISTED_SECTIONS): no total, a line saying prices come after the series is chosen,
outside the closing block. What each work item includes and its result (work scope) go to an
appendix after the closing block, the work table says so under its heading.
"""

from __future__ import annotations

import re
from collections.abc import Sequence
from dataclasses import dataclass
from typing import Any

from floorplan_engine.electrical.estimate.items import LISTED_SECTIONS, SECTIONS, Section
from floorplan_engine.electrical.estimate.texts import parse_number, section_title
from floorplan_engine.electrical.estimate.texts import text as estimate_text
from floorplan_engine.epd.report_common import (
    ESTIMATE_PARTS,
    FONT,
    WORK_SECTIONS,
    Part,
    escape,
    text,
)
from floorplan_engine.model.money import format_money, money_sum
from floorplan_engine.model.texts import Language


@dataclass(frozen=True)
class EstimateBlock:
    """One estimate section of the page table: its heading, rows and total row."""

    section: Section
    title: str
    rows: tuple[dict[str, Any], ...]
    subtotal: dict[str, Any] | None

    @property
    def listed(self) -> bool:
        """Finish materials: a bill of quantities without prices and without a total."""
        return self.section in LISTED_SECTIONS


def estimate_section(
    estimate: dict[str, Any] | None, parts: Sequence[Part], language: Language
) -> str:
    """Each estimate section its own `r-lines` section, then the closing block."""
    if not estimate:
        return _missing(text("estimate", language), text("no_estimate", language))
    blocks = {b.section: b for b in estimate_blocks(estimate, language)}
    columns = [str(c) for c in estimate["columns"]]
    align = [str(a) for a in estimate["align"]]
    out: list[str] = []
    shown: list[EstimateBlock] = []
    for part in parts:
        found = [blocks[s] for s in ESTIMATE_PARTS[part] if s in blocks]
        if not found:
            title = section_title(ESTIMATE_PARTS[part][0], language)
            out.append(_missing(title, text("no_section", language)))
        for block in found:
            if block not in shown:  # an estimate not split: one materials section for both
                out.append(_block(block, columns, align, language))
                shown.append(block)
    out.append(_summary(shown, columns, language))
    out.append(_appendix(shown, language))
    return "".join(out)


def priced_columns(columns: Sequence[object]) -> bool:
    """The table has price and sum columns; without them it is a bill of quantities
    (drawing.schedules.estimate_table)."""
    return len(columns) >= 6


def is_volumes(page: dict[str, Any] | None) -> bool:
    """The page has an estimate and it is a bill of quantities."""
    estimate = (page or {}).get("estimate")
    return estimate is not None and not priced_columns(estimate["columns"])


def without_prices(estimate: dict[str, Any]) -> dict[str, Any]:
    """The estimate table of a page as a bill of quantities: no price and sum columns, totals or
    price notes. For a build made while prices were shown (pipeline.prices.PRICES_SHOWN)."""
    if not priced_columns(estimate["columns"]):
        return estimate
    out = {k: v for k, v in estimate.items() if k != "total"}
    out["columns"] = list(estimate["columns"])[:4]
    out["align"] = list(estimate["align"])[:4]
    out["rows"] = [
        {
            **{k: v for k, v in row.items() if k != "hint" or not _PRICE_NOTE.search(str(v))},
            "cells": list(row["cells"])[:4],
        }
        for row in estimate["rows"]
        if row.get("section") or not _is_subtotal([str(c) for c in row["cells"]])
    ]
    out["notes"] = [n for n in estimate.get("notes") or [] if not _PRICE_NOTE.search(str(n))]
    return out


# "Цены: прайс студии", "Без цены: 3 поз.", "ведомость без цен" and the same in Ukrainian
_PRICE_NOTE = re.compile(r"\b(цен|цін)", re.IGNORECASE)


def _missing(title: str, message: str) -> str:
    return "".join(
        [
            f'<section class="r-lines"><h2 class="r-lines__title">{escape(title)}</h2>',
            f'<p class="r-lines__empty">{escape(message)}</p></section>',
        ]
    )


def estimate_blocks(estimate: dict[str, Any], language: Language) -> list[EstimateBlock]:
    """Sections of the estimate table (side.estimate_side_table) by their heading; builds before
    2026-11-23 wrote a note after a dash into the heading ("… — цены пока имитация"), it is
    dropped. A heading that is not a known section is skipped."""
    titles = {section_title(s, language): s for s in SECTIONS}
    blocks: list[EstimateBlock] = []
    section: Section | None = None
    title = ""
    rows: list[dict[str, Any]] = []

    def close(subtotal: dict[str, Any] | None) -> None:
        if section is not None:
            blocks.append(EstimateBlock(section, title, tuple(rows), subtotal))

    for row in estimate["rows"]:
        cells = [str(c) for c in row["cells"]]
        if row.get("section"):
            close(None)
            title = cells[1].partition(" — ")[0]
            section, rows = titles.get(title), []
        elif _is_subtotal(cells):
            close(row)
            section, rows = None, []
        else:
            rows.append(row)
    close(None)
    return blocks


def _is_subtotal(cells: Sequence[str]) -> bool:
    """A section total, as the viewer reads it (web/src/shared/estimate.ts, rowKind): no number,
    a caption and the sum in the last cell."""
    return not cells[0] and sum(1 for c in cells if c) == 2 and bool(cells[-1])


def _block(block: EstimateBlock, columns: list[str], align: list[str], language: Language) -> str:
    cls = ["r-lines__num" if a != "left" else "" for a in align]
    head = "".join(f'<th class="{c}">{escape(t)}</th>' for c, t in zip(cls, columns, strict=True))
    # One row group per item (a row does not break across pages); the work scope is in the
    # appendix, the work table points to it under its heading
    body = [
        f'<tbody class="r-lines__item">{_tr([str(c) for c in row["cells"]], cls)}</tbody>'
        for row in block.rows
    ]
    ref = ""
    if _scoped(block):
        ref = f'<p class="r-lines__ref">{escape(text("appendix_ref", language))}</p>'  # fmt: skip
    if block.listed and priced_columns(columns):  # no total, prices come with the chosen series
        listed = f'<p class="r-lines__ref">{escape(estimate_text("listed", language))}</p>'
        ref = f"{ref}{listed}"
    elif block.subtotal is not None:
        cells = [str(c) for c in block.subtotal["cells"]]
        body.append(f'<tbody class="r-lines__subtotal">{_tr(cells, cls)}</tbody>')
    return "".join(
        [
            f'<section class="r-lines"><h2 class="r-lines__title">{escape(block.title)}</h2>',
            ref,
            f'<table class="r-lines__table"><thead><tr>{head}</tr></thead>',
            f"{''.join(body)}</table></section>",
        ]
    )


def _tr(cells: Sequence[str], cls: Sequence[str]) -> str:
    tds = "".join(f'<td class="{c}">{escape(t)}</td>' for c, t in zip(cls, cells, strict=True))
    return f"<tr>{tds}</tr>"


def _scoped(block: EstimateBlock) -> bool:
    """A work section with a scope on any of its items."""
    return block.section in WORK_SECTIONS and any(r.get("scope") for r in block.rows)


def _appendix(blocks: Sequence[EstimateBlock], language: Language) -> str:
    """What each work includes and its result, by work section, numbers as in the tables; on a
    page of its own after the closing block. None of the shown sections has a scope: nothing."""
    groups = [b for b in blocks if _scoped(b)]
    if not groups:
        return ""
    out = [
        '<section class="r-appendix">',
        f'<h2 class="r-appendix__title">{escape(text("appendix", language))}</h2>',
        f'<p class="r-appendix__lead">{escape(text("appendix_lead", language))}</p>',
    ]
    for block in groups:
        out.append(f'<h3 class="r-appendix__group">{escape(block.title)}</h3>')
        for row in block.rows:
            scope = row.get("scope")
            if not scope:
                continue
            no, name = str(row["cells"][0]), str(row["cells"][1])
            includes = "; ".join(str(i) for i in scope.get("includes") or [])
            result = str(scope.get("result") or "")
            out.append('<div class="r-appendix__item">')
            number = f'<span class="r-appendix__no">{escape(no)}</span>'
            out.append(f'<div class="r-appendix__name">{number}{escape(name)}</div>')
            if includes:
                label = escape(text("includes", language))
                out.append(f"<p><b>{label}:</b> {escape(includes)}.</p>")
            if result:
                out.append(f"<p><b>{escape(text('result', language))}:</b> {escape(result)}</p>")
            out.append("</div>")
    out.append("</section>")
    return "".join(out)


APPENDIX_CSS = f"""
.r-appendix {{ font: 9.5pt/1.45 {FONT}; color: #1d2330; break-before: page; }}
.r-appendix__title {{ font-size: 12pt; font-weight: 600; margin: 5mm 0 1mm; }}
.r-appendix__lead {{ color: #555; font-size: 8.5pt; margin: 0 0 4mm; }}
.r-appendix__group {{ font-size: 10.5pt; font-weight: 600; margin: 6mm 0 1mm;
  padding-bottom: 1.5mm; border-bottom: 0.5mm solid #ddd; break-after: avoid; }}
.r-appendix__item {{ padding: 2.5mm 0; border-bottom: 0.2mm solid #eee; break-inside: avoid; }}
.r-appendix__name {{ font-weight: 600; }}
.r-appendix__no {{ display: inline-block; min-width: 7mm; color: #777; font-weight: 400; }}
.r-appendix__item p {{ margin: 0.8mm 0 0 7mm; color: #444; font-size: 8.5pt; }}
.r-appendix__item b {{ font-weight: 600; color: #1d2330; }}
"""


LINES_CSS = f"""
.r-lines {{ font: 9.5pt/1.45 {FONT}; color: #1d2330; }}
.r-lines__title {{ font-size: 11pt; font-weight: 600; margin: 10mm 0 1mm; break-after: avoid; }}
.r-lines__empty {{ color: #999; font-style: italic; }}
.r-lines__table {{ width: 100%; border-collapse: collapse; table-layout: fixed; }}
.r-lines__table thead {{ display: table-header-group; }}
.r-lines__table th {{ text-align: left; color: #666; font-weight: 600; font-size: 7.5pt;
  letter-spacing: 0.04em; text-transform: uppercase; border-bottom: 0.5mm solid #ddd;
  padding: 3mm 1.5mm 2.5mm; }}
.r-lines__table th:nth-child(1) {{ width: 9mm; }}
.r-lines__table th:nth-child(3) {{ width: 14mm; }}
.r-lines__table th:nth-child(4) {{ width: 18mm; }}
.r-lines__table th:nth-child(5) {{ width: 22mm; }}
.r-lines__table th:nth-child(6) {{ width: 26mm; }}
.r-lines__table td {{ text-align: left; vertical-align: top; padding: 2.2mm 1.5mm;
  border-bottom: 0.2mm solid #eee; }}
.r-lines__table th:first-child, .r-lines__table td:first-child {{ padding-left: 0; }}
.r-lines__table th:last-child, .r-lines__table td:last-child {{ padding-right: 0; }}
.r-lines__table .r-lines__num {{ text-align: right; white-space: nowrap; }}
.r-lines__table th:first-child, .r-lines__table td:first-child {{ text-align: left; }}
.r-lines__item {{ break-inside: avoid; }}
.r-lines__item:first-of-type td {{ padding-top: 3.5mm; }}
.r-lines__item td:first-child {{ color: #777; }}
.r-lines__item td:last-child {{ font-weight: 600; }}
.r-lines__ref {{ color: #555; font-size: 8.5pt; margin: 0; }}
.r-lines__subtotal td {{ font-weight: 600; border-top: 0.5mm solid #ddd; border-bottom: none;
  padding-top: 3mm; }}
"""


def _summary(blocks: Sequence[EstimateBlock], columns: list[str], language: Language) -> str:
    """Closing block: section totals on the left, their sum large on the right; only when every
    shown priced section has a total (a bill of quantities has none). Finish materials (listed)
    have no price and stay out of it."""
    priced = [b for b in blocks if not b.listed]
    totals = [b.subtotal for b in priced]
    if not priced or any(t is None for t in totals):
        return ""
    cells = [(b.title, str(t["cells"][-1])) for b, t in zip(priced, totals, strict=True) if t]
    sums = [parse_number(value) for _, value in cells]
    if any(v is None for v in sums):
        return ""
    rows = "".join(
        f'<div class="r-closing__part"><span>{escape(title)}</span>'
        f'<span class="r-closing__sum">{escape(value)}</span></div>'
        for title, value in cells
    )
    total = format_money(money_sum(v for v in sums if v is not None))
    heading = f"{estimate_text('total', language)}, {columns[-1].rpartition(', ')[2]}"
    return "".join(
        [
            '<section class="r-closing"><div class="r-closing__head">',
            f"<span>{escape(text('summary', language))}</span><span>{escape(heading)}</span></div>",
            f'<div class="r-closing__body"><div class="r-closing__parts">{rows}</div>',
            f'<div class="r-closing__grand">{escape(total)}</div></div>',
            "</section>",
        ]
    )


# Closing block colour after the template's total
CLOSING_CSS = f"""
.r-closing {{ font: 9pt/1.7 {FONT}; color: #1d2330;
  margin-top: 14mm; break-inside: avoid; }}
.r-closing__head {{ display: flex; justify-content: space-between; color: #666; font-weight: 600;
  font-size: 7.5pt; letter-spacing: 0.04em; text-transform: uppercase;
  border-bottom: 0.5mm solid #ddd; padding: 3mm 0 2.5mm; }}
.r-closing__body {{ display: flex; align-items: center; justify-content: space-between;
  gap: 10mm; border-bottom: 0.5mm solid #ddd; padding: 4mm 0 5mm; }}
.r-closing__parts {{ flex: 0 0 60%; }}
.r-closing__part {{ display: flex; justify-content: space-between; gap: 6mm; }}
.r-closing__sum {{ white-space: nowrap; }}
.r-closing__grand {{ font-size: 20pt; font-weight: 600; color: #fb7578; white-space: nowrap; }}
"""
