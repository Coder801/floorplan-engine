"""Sheet layout of built projects, checked by code without images: paper size, scale, overflow
and tables placed over the plan.

    uv run python scripts/check_layout.py nahirna-16 vavilovykh-11

Exit code 1 means an overflowing sheet or a table on top of the plan.
"""

from __future__ import annotations

import sys
from pathlib import Path

from floorplan_engine.model.scale import drawing_scale
from floorplan_engine.pipeline import (
    assess_project,
    estimate_prices,
    find_prices,
    furniture_of,
    load_prices,
    plumbing_of,
    price_service,
)
from floorplan_engine.plumbing.network import build_network
from floorplan_engine.sheets.document import choose_paper_and_scale
from floorplan_engine.sheets.layout import body_space, place, view_size
from floorplan_engine.sheets.stages import draw_stages


def check(project: Path) -> bool:
    assessment = assess_project(project)
    report = assessment.report
    assert report.plan is not None, f"{project}: план не строится"
    plumbing = plumbing_of(assessment)
    water = (
        (plumbing, build_network(report.plan, report.contours, plumbing))
        if plumbing is not None
        else None
    )
    prices_path = find_prices(project)
    own = load_prices(prices_path)[0] if prices_path is not None else None
    prices = estimate_prices(own, price_service(None))  # as in build: the studio price list only
    furniture = furniture_of(assessment)
    paper, scale = choose_paper_and_scale(
        report.plan, report.contours, report.electrical, prices, plumbing=water, furniture=furniture
    )
    ok = True
    with drawing_scale(scale):
        doc, specs = draw_stages(
            report.plan,
            report.contours,
            report.electrical,
            prices,
            plumbing=water,
            furniture=furniture,
        )
        # A room in fragments: each part is its own sheet (fixing_parts, SheetSpec.split)
        sheets = [p for s in specs for p in (s.split(*body_space(s, paper)) if s.split else [s])]
        for spec in sheets:
            view = view_size(doc, spec)
            p = place(view, spec, paper)
            vx0, vy1 = p.view_at.x, p.view_at.y
            vx1, vy0 = vx0 + view[0], vy1 - view[1]
            on_plan = [
                panel
                for panel, at in p.panels
                if not (
                    at.x >= vx1
                    or at.x + panel.width <= vx0
                    or at.y <= vy0
                    or at.y - panel.height >= vy1
                )
            ]
            fine = p.layout.fits and not on_plan
            ok = ok and fine
            state = "ok" if fine else ("переполнен" if not p.layout.fits else "таблица на плане")
            print(f"{project.name}: {spec.tab_key} — {paper[0]} 1:{scale:g} — {state}")
    return ok


if __name__ == "__main__":
    results = [check(Path("projects") / name) for name in sys.argv[1:]]
    sys.exit(0 if all(results) else 1)
