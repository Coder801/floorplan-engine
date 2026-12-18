"""Estimate files of the electrical and plumbing stages."""

from __future__ import annotations

from dataclasses import dataclass, field
from pathlib import Path

from floorplan_engine.electrical.chases import CHASE_CABLES, CHASE_SHARE
from floorplan_engine.electrical.estimate import Estimate, build_estimate
from floorplan_engine.electrical.estimate.files import (
    ESTIMATE_CSV,
    ESTIMATE_MD,
    ESTIMATE_XLSX,
    write_csv,
    write_markdown,
    write_xlsx,
)
from floorplan_engine.electrical.estimate.quantities import CONDUIT_JOINT_EVERY
from floorplan_engine.electrical.estimate.texts import text as estimate_text
from floorplan_engine.electrical.groups import group_key
from floorplan_engine.electrical.mounting_conduits import (
    CONDUIT_CABLES,
    CONDUIT_FILL,
    CONDUIT_INNER,
    plan_conduits,
    source_conduits,
)
from floorplan_engine.electrical.mounting_norms import PRACTICE
from floorplan_engine.electrical.panel import build_panel
from floorplan_engine.electrical.panel_parts import BoardPanel
from floorplan_engine.electrical.price_list import PriceList, PriceSource
from floorplan_engine.electrical.pricing import Prices, price_notes
from floorplan_engine.electrical.sleeves import (
    FOAM_YIELD_L,
    LOW_CABLE_OD,
    SLEEVE_FILL,
    SLEEVE_INNER,
    SLEEVE_OUT_MM,
)
from floorplan_engine.electrical.terms import (
    open_note,
    term_rows,
    terms_markdown,
    terms_scope_markdown,
    terms_scope_sheet,
    terms_sheet_tail,
)
from floorplan_engine.electrical.wiring import RESERVE, estimate_wiring
from floorplan_engine.electrical.wiring_context import END_ALLOWANCE
from floorplan_engine.electrical.wiring_model import CHASE_NARROW, Wiring
from floorplan_engine.electrical.work_scope import (
    WORK_SCOPE_MD,
    scope_entries,
    scope_sheet,
    write_scope_markdown,
)
from floorplan_engine.electrical.work_scope import text as scope_text
from floorplan_engine.model.intake import (
    Stage,
)
from floorplan_engine.model.plumbing import Plumbing
from floorplan_engine.model.schema import Electrical, PointType
from floorplan_engine.model.texts import Language
from floorplan_engine.pipeline.assessment import Assessment, assess_project, price_service
from floorplan_engine.pipeline.files import OUT_DIR, PLUMBING_ESTIMATE_FILES
from floorplan_engine.pipeline.prices import (
    estimate_prices,
    find_prices,
    load_price_layers,
    load_prices,
)
from floorplan_engine.plumbing.estimate import RESERVE as PLUMBING_RESERVE
from floorplan_engine.plumbing.estimate import build_estimate as build_plumbing_estimate
from floorplan_engine.plumbing.estimate import text as plumbing_estimate_text
from floorplan_engine.plumbing.network import Network
from floorplan_engine.validation.issues import (
    Issue,
)


@dataclass
class EstimateResult:
    assessment: Assessment
    issues: list[Issue] = field(default_factory=list)  # price list errors, reasons for no estimate
    estimate: Estimate | None = None
    prices: Path | None = None  # price list used for the calculation (None means no prices)
    files: list[Path] = field(default_factory=list)


def write_plumbing_estimate(
    project: Path,
    assessment: Assessment,
    net: Network,
    plumbing: Plumbing,
    prices: Prices,
) -> list[Path]:
    """Plumbing estimate in out/: plumbing-estimate.md, .csv and .xlsx, the same as on the
    "Plumbing" sheet. Written by build."""
    plan = assessment.report.plan
    assert plan is not None
    lang = plan.language
    est = build_plumbing_estimate(net, plumbing, prices, lang)
    if prices.priced:
        notes = price_notes(est, prices, lang, note=True)
    else:
        notes = [] if prices.volumes else [estimate_text("note_no_prices", lang)]
    notes += [
        plumbing_estimate_text("note_pipes", lang, pct=round(PLUMBING_RESERVE * 100)),
        plumbing_estimate_text("note_input", lang),
        estimate_text("note_consumables", lang),
    ]
    status = assessment.status(Stage.PLUMBING)
    if status is not None and status.open_questions:
        ids = ", ".join(q.id for q in status.open_questions)
        notes.append(plumbing_estimate_text("note_questions", lang, ids=ids))
    volumes = prices.volumes
    title = plumbing_estimate_text("title_volumes" if volumes else "title", lang, name=plan.name)
    out = project / OUT_DIR
    md, csv_, xlsx = (out / name for name in PLUMBING_ESTIMATE_FILES)
    return [
        write_markdown(est, md, title, notes, lang, volumes=volumes),
        write_csv(est, csv_, volumes=volumes),
        write_xlsx(est, xlsx, title, notes, lang, volumes=volumes),
    ]


def estimate_project(
    project: Path, prices_path: Path | None = None, prices_from: PriceSource | None = None
) -> EstimateResult:
    """Electrical estimate: quantities from the model, prices from the studio list with the
    project's prices.yaml on top (load_price_layers) or from prices_path alone, on top of the
    price service (prices_from; None — the studio list alone). Writes out/estimate.md,
    estimate.csv and estimate.xlsx."""
    assessment = assess_project(project)
    result = EstimateResult(assessment)
    report = assessment.report
    elec_status = assessment.status(Stage.ELECTRICAL)
    if not assessment.plan_builds or elec_status is None or not elec_status.status.builds:
        result.issues.append(Issue("electrical.yaml", "", "этап электрики не строится — см. check"))
        return result
    assert report.plan is not None and report.electrical is not None
    wiring = estimate_wiring(report.plan, report.contours, report.electrical, report.wiring_edits)
    if wiring is None:
        result.issues.append(Issue("electrical.yaml", "board", "нет щита или точек с группами"))
        return result
    own: PriceList | None = None
    if prices_path is not None:
        path: Path | None = prices_path if prices_path.exists() else None
        own, issues = load_prices(prices_path) if path is not None else (None, [])
    else:
        path = find_prices(project)
        own, issues = load_price_layers(project)
    if issues:
        result.issues += issues
        return result
    prices = estimate_prices(own, price_service(prices_from))
    if own is not None and prices.priced:
        result.prices = path
    panel = build_panel(report.plan, report.electrical)
    result.estimate, result.files = write_estimate(
        project, assessment, wiring, report.electrical, prices, panel
    )
    return result


def write_estimate(
    project: Path,
    assessment: Assessment,
    wiring: Wiring,
    elec: Electrical,
    prices: Prices,
    panel: BoardPanel | None,
) -> tuple[Estimate, list[Path]]:
    """Estimate in out/: estimate.md, .csv and .xlsx (formulas), from the same quantities as the
    wiring sheet; the panel follows the "Panel" sheet set (panel). Next to it the work scope of
    the estimate's work items (electrical/work_scope.py): work-scope.md and a sheet in the
    workbook; after the total, the items agreed with the client apart from the work
    (electrical/terms.py, decisions in the price list's terms). Without prices (Prices.volumes)
    the agreed items are left out: they are about who pays and how much. Written by both estimate
    and build."""
    assert assessment.report.plan is not None
    plan = assessment.report.plan
    lang = plan.language
    est = build_estimate(wiring, elec, prices, lang, panel)
    notes = _estimate_notes(assessment, est, wiring, elec, prices)
    decisions = prices.own.terms if prices.own is not None else {}
    terms = term_rows(decisions, est.materials, est.currency, lang)
    volumes = prices.volumes
    note = open_note(terms, lang)
    if note is not None and not volumes:
        notes.append(note)
    title = estimate_text("title_volumes" if volumes else "title", lang, name=plan.name)
    scope = scope_entries(est, lang)
    agreed_rows = [] if volumes else terms_scope_sheet(terms, est.currency, lang)
    out = project / OUT_DIR
    files = [
        write_markdown(
            est,
            out / ESTIMATE_MD,
            title,
            notes,
            lang,
            [] if volumes else terms_markdown(terms, est.total, est.currency, lang),
            volumes=volumes,
        ),
        write_csv(est, out / ESTIMATE_CSV, volumes=volumes),
        write_xlsx(
            est,
            out / ESTIMATE_XLSX,
            title,
            notes,
            lang,
            scope_sheet(scope, lang, agreed_rows),
            None if volumes else terms_sheet_tail(terms, lang),
            volumes=volumes,
        ),
        write_scope_markdown(
            scope,
            out / WORK_SCOPE_MD,
            scope_text("title", lang, name=plan.name),
            lang,
            [] if volumes else terms_scope_markdown(terms, est.currency, lang),
        ),
    ]
    return est, files


def _low_sizes() -> str:
    """The typical outer Ø of the low-voltage cables for the passes note: "UTP ≈ 6 мм, RG-6 ≈ 7
    мм" (sleeves.LOW_CABLE_OD: the internet one, then the coax)."""
    names = ("UTP", "RG-6")
    return ", ".join(f"{n} ≈ {d:g} мм" for n, (_, d) in zip(names, LOW_CABLE_OD, strict=True))


def _pass_notes(wiring: Wiring, default_wall: float, lang: Language) -> list[str]:
    """Notes on the cable passes the estimate counts with less certainty: power cables without a
    known size, in a sleeve by the conduit of their section (Sleeve.by_section), and passes
    through walls without a written thickness (Hole.wall_assumed)."""
    marks = {r.id: r.mark for r in wiring.runs}
    guessed = sorted(
        {
            (marks.get(i, ""), s.diameter)
            for h in wiring.holes
            for s in h.sleeves
            if s.by_section
            for i in s.runs
        }
    )
    notes = []
    if guessed:
        cables = ", ".join(f"{m.replace('x', '×')} — Ø{d}" for m, d in guessed)
        notes.append(estimate_text("note_holes_section", lang, cables=cables))
    assumed = sum(len(h.sleeves) for h in wiring.holes if h.wall_assumed)
    if assumed:
        notes.append(estimate_text("note_holes_wall", lang, n=assumed, t=f"{default_wall:g}"))
    return notes


def _estimate_notes(
    assessment: Assessment,
    est: Estimate,
    wiring: Wiring,
    elec: Electrical,
    prices: Prices,
) -> list[str]:
    """Where prices come from, what assumptions the quantities include and what the estimate
    leaves out.
    """
    assert assessment.report.plan is not None
    lang = assessment.report.plan.language
    if prices.priced:
        notes = price_notes(est, prices, lang, note=True)
    else:
        notes = [] if prices.volumes else [estimate_text("note_no_prices", lang)]
    notes += [
        estimate_text("note_cable", lang, pct=round(RESERVE * 100)),
        estimate_text(
            "note_holes",
            lang,
            pct=f"{SLEEVE_FILL * 100:g}",
            d=max(SLEEVE_INNER),
            out=f"{SLEEVE_OUT_MM:g}",
            foam=f"{FOAM_YIELD_L:g}".replace(".", ","),
            low=_low_sizes(),
        ),
        *_pass_notes(wiring, assessment.report.plan.default_wall_thickness, lang),
        estimate_text(
            "note_fixing",
            lang,
            c=f"{PRACTICE.steps['ceiling']:g}",
            w=f"{PRACTICE.steps['wall']:g}",
            f=f"{PRACTICE.steps['floor']:g}",
            pct=round(PRACTICE.reserve * 100),
        ),
        estimate_text("note_crimp", lang),
    ]
    # Flush boxes (decision 2026-11-25): a socket loop has no joints, switches of a light chain
    # do — one note on both, by the studio's way of joining
    sockets = {p.id for p in elec.points if p.type is PointType.SOCKET}
    looped = any(r.source in sockets and r.target in sockets for r in wiring.runs)
    if any(ln.key == "work.splice_crimp" for ln in est.lines) or (
        looped and prices.splice == "crimp"
    ):
        notes.append(estimate_text("note_splice_crimp", lang))
    elif looped or any(ln.key == "work.splice" for ln in est.lines):
        notes.append(estimate_text("note_splice", lang))
    if any(ln.key.startswith("work.chase") for ln in est.lines):
        notes.append(
            estimate_text("note_chases", lang, d=f"{CHASE_SHARE:g}", k=CHASE_CABLES, n=CHASE_NARROW)
        )
    if any(ln.key.startswith("conduit.") for ln in est.lines):
        notes.append(estimate_text("note_conduit", lang))
        notes.append(
            estimate_text("note_conduit_fittings", lang, m=f"{CONDUIT_JOINT_EVERY / 1000:g}")
        )
        shared = [
            *plan_conduits(wiring, elec.conduit_level),
            *source_conduits(wiring, elec.conduit_level),
        ]
        if any(len(piece.runs) > 1 for piece in shared):
            notes.append(
                estimate_text(
                    "note_shared_conduit",
                    lang,
                    n=CONDUIT_CABLES,
                    pct=f"{CONDUIT_FILL * 100:g}",
                    d=max(CONDUIT_INNER),
                )
            )
    if wiring.shared_rises:
        notes.append(estimate_text("note_loop_conduit", lang, n=len(wiring.shared_rises)))
    if elec.board is not None:
        notes.append(estimate_text("note_panel", lang))
        notes.append(
            estimate_text(
                "note_board_tail", lang, h=f"{elec.board.height:g}", e=f"{END_ALLOWANCE:g}"
            )
        )
    if prices.own is not None and prices.own.board_kit and not prices.volumes:
        notes.append(estimate_text("note_board_kit", lang))
    with_boxes = {b.group for b in wiring.boxes}
    direct = sorted({r.group for r in wiring.runs} - with_boxes, key=group_key)
    if direct:
        notes.append(estimate_text("note_direct", lang, groups=", ".join(direct)))
    wet = sum(1 for b in wiring.boxes if b.wet)
    if wet:
        notes.append(estimate_text("note_wet", lang, n=wet))
    notes.append(estimate_text("note_consumables", lang))
    notes.append(scope_text("note_scope", lang, f=WORK_SCOPE_MD, s=scope_text("sheet", lang)))
    if wiring.height_assumed:
        notes.append(estimate_text("note_height", lang))
    status = assessment.status(Stage.ELECTRICAL)
    if status is not None and status.open_questions:
        ids = ", ".join(q.id for q in status.open_questions)
        notes.append(estimate_text("note_questions", lang, ids=ids))
    return notes
