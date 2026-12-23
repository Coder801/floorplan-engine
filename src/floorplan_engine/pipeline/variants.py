"""Wiring variants: the block for the .epd manifest, the full comparison by request and the choice
saved in variant.yaml."""

from __future__ import annotations

import hashlib
import json
from pathlib import Path
from typing import Any

import yaml

from floorplan_engine.electrical.price_list import PriceSource
from floorplan_engine.electrical.pricing import Prices
from floorplan_engine.electrical.route_search import search_memo
from floorplan_engine.electrical.variants import (
    chosen_job,
    has_led,
    neighbour_variants,
    project_routes,
    variant_summary,
)
from floorplan_engine.model.schema import Variant, WiringFile
from floorplan_engine.pipeline.assessment import assess_project, price_service
from floorplan_engine.pipeline.files import ARTIFACT_FILE, OUT_DIR, VARIANTS_FILE
from floorplan_engine.pipeline.prices import sheet_inputs
from floorplan_engine.validation.answers import load_optional
from floorplan_engine.validation.issues import (
    VARIANT_FILE,
    Issue,
    parse_model,
)
from floorplan_engine.validation.validate import Report

# Not part of the wiring variant: changing the variant keeps them
KEPT = {
    "ceiling_height",
    "plaster",
    "rough_light",
    "panel_labels",
    "insulation_test",
    "protection_test",
    "loop_conduit",
}


def variant_block(
    report: Report, prices: Prices, neighbours: bool = False
) -> dict[str, Any] | None:
    """Wiring variants for the viewer: the chosen one, "as in project" and a summary (estimate,
    cable, devices, chases), without drawings, of the chosen set first. conduit is the choice
    itself: null — "don't know", as the mode gives. led: the project has LED outputs, so the LED
    supply is asked. routes: the routes allowed in the project (electrical.yaml, all if unset),
    so the wizard knows the route step before the comparison comes. The build puts it into the
    .epd manifest (key variants) with the chosen set only (complete: false): its routes are
    already searched, the neighbours are not. neighbours=True adds the sets with one option
    changed (variants.neighbour_variants), for the comparison and the prices on the wizard cards
    (complete: true) — variant_comparison, by request."""
    source, chosen, default = report.source_electrical, report.variant, report.default_variant
    if report.plan is None or source is None or chosen is None or default is None:
        return None
    wiring_file = report.wiring_file or WiringFile()
    sets = [chosen_job(source, chosen)]
    if neighbours:
        sets += neighbour_variants(source, chosen)
    items = []
    for variant in sets:
        edits = wiring_file.edits_for(variant.key, default.key)
        summary = variant_summary(report.plan, report.contours, source, variant, edits, prices)
        if summary is not None:
            items.append(summary.as_dict())
    return {
        "active": chosen.key,
        "default": default.key,
        "conduit": chosen.conduit,
        "led": has_led(source),
        "routes": list(project_routes(source)),
        "items": items,
        "complete": neighbours,
    }


def variant_comparison(
    project: Path, prices_from: PriceSource | None = None
) -> dict[str, Any] | None:
    """The full variants block of a project folder for the comparison in the viewer (GET
    …/variants): the chosen set first, then its neighbours, complete: true. Assessed and priced as
    the build does it (assess_project, sheet_inputs), so the chosen set is the one of the
    manifest; router searches are shared inside the call (search_memo). None — the project has
    no variants: the plan or electrical does not build, or no prices (as in the build)."""
    with search_memo():
        assessment = assess_project(project)
        if not assessment.plan_builds:
            return None
        elec, prices, _ = sheet_inputs(project, assessment, price_service(prices_from))
        if elec is None or prices is None:
            return None
        return variant_block(assessment.report, prices, neighbours=True)


def cached_comparison(
    project: Path, prices_from: PriceSource | None = None
) -> dict[str, Any] | None:
    """variant_comparison remembered in out/variants.json next to the build it was counted for:
    {"epd": sha256 of out/project.epd, "variants": the block}. The same .epd — the saved block
    without counting; another one (a new build) — counted again and saved. None — no
    out/project.epd (not built) or no variants (variant_comparison)."""
    out = project / OUT_DIR
    epd = out / ARTIFACT_FILE
    if not epd.is_file():
        return None
    digest = hashlib.sha256(epd.read_bytes()).hexdigest()
    cache = out / VARIANTS_FILE
    try:
        saved = json.loads(cache.read_text("utf-8"))
    except (OSError, ValueError):
        saved = None
    if isinstance(saved, dict) and saved.get("epd") == digest:
        block = saved.get("variants")
        if isinstance(block, dict):
            return block
    block = variant_comparison(project, prices_from)
    if block is not None:
        tmp = cache.with_suffix(".tmp")
        tmp.write_text(json.dumps({"epd": digest, "variants": block}, ensure_ascii=False), "utf-8")
        tmp.replace(cache)  # atomic: a reader never sees half a file
    return block


def save_variant(project: Path, data: dict[str, Any]) -> list[Issue]:
    """Save the wiring variant from the viewer to variant.yaml: {mode, route, distribution, path?,
    conduit?, led_supply?, plaster?, rough_light?, panel_labels?, insulation_test?,
    protection_test?, loop_conduit?, ceiling_height?}. What is not in
    data of KEPT stays as it was. Errors come with a field path, and the file is left unchanged."""
    path = project / VARIANT_FILE
    old, _ = load_optional(path, Variant)
    if old is not None:  # changing the variant does not reset these
        data = {**old.model_dump(include=KEPT, exclude_none=True), **data}
    variant, issues = parse_model(Variant, data, VARIANT_FILE)
    if variant is None:
        return issues
    path.write_text(
        "# Вариант проводки и настройки монтажа из просмотра (docs/wiring-variants.md).\n"
        + yaml.safe_dump(
            variant.model_dump(exclude_none=True), allow_unicode=True, sort_keys=False
        ),
        encoding="utf-8",
    )
    return []
