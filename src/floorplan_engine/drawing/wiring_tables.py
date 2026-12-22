"""What the wiring sheet says besides the drawing: the notes under its cable table
(wiring_notes) and the CSV schedules of the build, chases and the cable log (write_chases,
write_journal)."""

from __future__ import annotations

import csv
from pathlib import Path

from floorplan_engine.drawing.wiring_labels import metres
from floorplan_engine.electrical.bundles import STACK_MAX
from floorplan_engine.electrical.chases import CHASE_CABLES, CHASE_SHARE
from floorplan_engine.electrical.fixing_layout import CSV_HEADER, RoughIn, csv_rows
from floorplan_engine.electrical.mounting_conduits import CONDUIT_CABLES, plane_fits, wiring_lanes
from floorplan_engine.electrical.sleeves import sleeve_counts
from floorplan_engine.electrical.wiring_model import CHASE_NARROW, Wiring
from floorplan_engine.model.texts import CABLE_PASS_WORDS, Language, plural, tr


def _shares_conduit(wiring: Wiring) -> bool:
    """Whether any conduit on the sheet holds two cables or more."""
    return any(
        len(lane) > 1
        for route in plane_fits(wiring.conduit)
        for b in wiring_lanes(wiring, route, wiring.conduit).bundles({})
        for lane in b.stacks
    )


def wiring_notes(wiring: Wiring, language: Language) -> list[str]:
    """Calculation assumptions as rows under the table."""
    default = tr("wiring_default", language) if wiring.height_assumed else ""
    notes = [
        tr("wiring_note", language, h=f"{wiring.ceiling_height:g}", default=default),
        tr("wiring_lengths_note", language),
        tr("wiring_drops_note", language),
    ]
    if any(r.stack for r in wiring.runs):
        notes.append(tr("wiring_stacks_note", language, n=STACK_MAX))
    if _shares_conduit(wiring):
        notes.append(tr("wiring_conduits_note", language, n=CONDUIT_CABLES))
    if any(r.route == "floor" for r in wiring.runs):
        notes += [tr("wiring_floor_note", language), tr("wiring_floor_arrows", language)]
    if wiring.before_plaster:
        notes.append(tr("wiring_before_plaster", language))
    if wiring.chases:
        notes.append(
            tr(
                "wiring_chases",
                language,
                n=len(wiring.chases),
                m=metres(wiring.chase_mm),
                k=CHASE_CABLES,
                d=f"{CHASE_SHARE:g}",
            )
        )
        notes.append(
            tr(
                "wiring_chase_kinds",
                language,
                narrow=metres(wiring.chase_length(wide=False)),
                wide=metres(wiring.chase_length(wide=True)),
                k=CHASE_NARROW,
            )
        )
    sleeves = sleeve_counts(wiring.holes)
    if sleeves:  # cable passes, one sleeve each (decision 2026-11-28)
        n = sum(sleeves.values())
        listed = ", ".join(f"Ø{d} ×{k}" for d, k in sleeves.items())
        word = plural(n, CABLE_PASS_WORDS[language])
        notes.append(tr("wiring_holes", language, n=n, word=word, sleeves=listed))
    if any(r.mark_assumed for r in wiring.runs):
        notes.append(tr("wiring_mark_note", language))
    if wiring.skipped:
        notes.append(tr("wiring_skipped", language, n=len(wiring.skipped)))
    return notes


def write_fixings(rough: RoughIn, path: Path) -> Path:
    """Every fixing, as on the ceiling views (decision 2026-12-20, fixing_layout.csv_rows): one line
    per spot and item, plan spots by room and row, then the wall drops by height."""
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("w", encoding="utf-8", newline="") as fh:
        w = csv.writer(fh)
        w.writerow(CSV_HEADER)
        w.writerows(csv_rows(rough.rows, rough.drops))
    return path


def write_chases(wiring: Wiring, path: Path) -> Path:
    """Chase schedule: each chase with wall, place, length, cables and points, m."""
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("w", encoding="utf-8", newline="") as fh:
        w = csv.writer(fh)
        w.writerow(
            [
                "kind",
                "room",
                "wall",
                "offset_mm",
                "length_m",
                "cables",
                "width",
                "route",
                "circuit",
                "points",
            ]
        )
        for c in wiring.chases:
            w.writerow(
                [
                    c.kind,
                    c.room,
                    c.wall,
                    f"{c.offset:.0f}",
                    f"{c.length_mm / 1000:.2f}",
                    c.cables,
                    "wide" if c.wide else "narrow",
                    c.route,
                    c.circuit,
                    " ".join(c.targets),
                ]
            )
    return path


def write_journal(wiring: Wiring, path: Path, titles: dict[str, str] | None = None) -> Path:
    """Cable log: each line with lengths by part, m; titles are meaningful line names
    (objects.wire_titles), otherwise the label column is empty."""
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("w", encoding="utf-8", newline="") as fh:
        w = csv.writer(fh)
        w.writerow(
            [
                "id",
                "label",
                "group",
                "mark",
                "from",
                "to",
                "route",
                "plan_m",
                "vertical_m",
                "ends_m",
                "length_m",
            ]
        )
        for r in wiring.runs:
            w.writerow(
                [
                    r.id,
                    (titles or {}).get(r.id, ""),
                    r.group,
                    r.mark,
                    r.source,
                    r.target,
                    r.route,
                    f"{r.plan_mm / 1000:.2f}",
                    f"{r.vertical_mm / 1000:.2f}",
                    f"{r.ends_mm / 1000:.2f}",
                    f"{r.length_mm / 1000:.2f}",
                ]
            )
    return path
