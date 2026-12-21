"""Mounting rules of a project's finished wiring (scripts/check_rules.py, decision 2026-11-27):
the wiring of the estimate (estimate_wiring, scale 1:25 as on the sheets) for the chosen variant
(variant.yaml) with the manual edits of wiring.yaml, checked by electrical/wiring_checks.py,
without building the DXF or needing a price list. With neighbours, also every neighbour of the
chosen variant (variants.neighbour_variants: one option changed, as the viewer summaries route
them), with the edits of that variant. Jogs, hooks and lines over ceiling points the build keeps on
purpose or has not learnt to remove yet (wiring_checks.shape_warnings, decision 2026-12-21) come as
warnings: listed, not violations."""

from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path

from floorplan_engine.electrical.route_search import search_memo
from floorplan_engine.electrical.variants import (
    chosen_job,
    neighbour_variants,
    variant_electrical,
)
from floorplan_engine.electrical.wiring import estimate_wiring
from floorplan_engine.electrical.wiring_checks import Violation, shape_warnings, wiring_violations
from floorplan_engine.model.intake import Stage
from floorplan_engine.model.schema import WiringFile
from floorplan_engine.pipeline.assessment import assess_project


@dataclass(frozen=True)
class RulesResult:
    """One checked wiring: its variant key ("" — as built), the violations, what was checked;
    skipped says why nothing was checked (for the user); warnings are to be looked at and do not
    fail the check."""

    variant: str = ""
    violations: tuple[Violation, ...] = ()
    lines: int = 0
    boxes: int = 0
    skipped: str | None = None
    warnings: tuple[Violation, ...] = ()


def check_rules(project: Path, neighbours: bool = False) -> list[RulesResult]:
    """The rule violations of the project's wiring, the built variant first."""
    assessment = assess_project(project)
    report = assessment.report
    if not assessment.plan_builds or report.plan is None:
        return [RulesResult(skipped="план не строится — см. floorplan-engine check")]
    status = assessment.status(Stage.ELECTRICAL)
    elec = report.electrical if status is not None and status.status.builds else None
    if elec is None:
        return [RulesResult(skipped="электрика не строится — см. floorplan-engine check")]
    plan, contours = report.plan, report.contours
    with search_memo():
        wiring = estimate_wiring(plan, contours, elec, report.wiring_edits)
        if wiring is None:
            return [RulesResult(skipped="проводки через коробки нет: нет щита или точек с группой")]
        found = wiring_violations(plan, contours, elec, wiring)
        notes = tuple(shape_warnings(wiring, elec.points))
        out = [RulesResult("", tuple(found), len(wiring.runs), len(wiring.boxes), None, notes)]
        source, chosen, default = report.source_electrical, report.variant, report.default_variant
        if not neighbours or source is None or chosen is None or default is None:
            return out
        wiring_file = report.wiring_file or WiringFile()
        base = chosen_job(source, chosen)
        for variant in neighbour_variants(source, base):
            velec = variant_electrical(plan, contours, source, variant)
            edits = wiring_file.edits_for(variant.key, default.key)
            vwiring = estimate_wiring(plan, contours, velec, edits)
            if vwiring is None:
                continue
            vfound = wiring_violations(plan, contours, velec, vwiring)
            label = _label(variant.model_dump(), base.model_dump())
            vnotes = tuple(shape_warnings(vwiring, velec.points))
            out.append(
                RulesResult(
                    label, tuple(vfound), len(vwiring.runs), len(vwiring.boxes), None, vnotes
                )
            )
    return out


def _label(variant: dict[str, object], chosen: dict[str, object]) -> str:
    """The option the neighbour changes, "route=floor"."""
    changed = [f"{k}={v}" for k, v in sorted(variant.items()) if chosen.get(k) != v]
    return ", ".join(changed) or "как выбран"
