"""Whole-project check before drawing: model loading, studio profile and answers, plan and
electrical checks by stage, the report (Report). Messages are in Russian, with a path to the
YAML field; the checks themselves are in validation/plan.py and validation/electrical.py,
remarks and loading in validation/issues.py, answers in validation/answers.py.

Nothing is silently adjusted: an outline closure error reports its size and the list of walls
that are probably wrong.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

from floorplan_engine.electrical.floor_heating import with_heating
from floorplan_engine.electrical.lines import split_by_lines
from floorplan_engine.electrical.master import with_master_switch
from floorplan_engine.electrical.variants import (
    apply_variant,
    default_variant,
    project_routes,
)
from floorplan_engine.model.furniture import FURNITURE_FILE, Furniture, solid_spots
from floorplan_engine.model.geometry import (
    Contour,
)
from floorplan_engine.model.intake import (
    ANSWERS_FILE,
    INTAKE_FILE,
    Answers,
    Intake,
    Question,
    Stage,
    index_path,
)
from floorplan_engine.model.plumbing import (
    PLUMBING_FILE,
    PLUMBING_OFF,
    Plumbing,
    plumbing_enabled,
)
from floorplan_engine.model.schema import (
    Electrical,
    HeatingExclude,
    Plan,
    Variant,
    WiringEdits,
    WiringFile,
)
from floorplan_engine.plumbing.floor_spots import heating_spots
from floorplan_engine.validation.answers import (
    AUTO_PREFIXES,
    STAGE_FILE,
    apply_answers,
    apply_auto_answers,
    apply_studio,
    load_optional,
    object_issues,
)
from floorplan_engine.validation.answers_file import build_digest
from floorplan_engine.validation.assess import open_questions, questions_block
from floorplan_engine.validation.electrical import validate_electrical
from floorplan_engine.validation.floor_heating import floor_heating_source, heating_power_issues
from floorplan_engine.validation.furniture import validate_furniture
from floorplan_engine.validation.issues import (
    ELECTRICAL_FILE,
    ROOM_FILE,
    STUDIO_FILE,
    VARIANT_FILE,
    WIRING_FILE,
    Issue,
    QuestionState,
    Severity,
    load_yaml,
    parse_model,
)
from floorplan_engine.validation.plan import validate_plan
from floorplan_engine.validation.plumbing import validate_plumbing


@dataclass
class Report:
    issues: list[Issue] = field(default_factory=list)
    plan: Plan | None = None
    electrical: Electrical | None = None
    plumbing: Plumbing | None = None  # plumbing.yaml: water and sewer
    furniture: Furniture | None = None  # furniture.yaml: rectangles from the furniture plan
    contours: dict[str, Contour] = field(default_factory=dict)
    intake: Intake | None = None
    # open: no answer; answered: value applied; accepted: assumption kept;
    # text: a text answer waits for the analyzer
    question_states: dict[str, QuestionState] = field(default_factory=dict)
    wiring_edits: WiringEdits | None = None  # edits of the chosen variant; checked at build time
    wiring_file: WiringFile | None = None  # the whole wiring.yaml: edits of all variants
    # Wiring variant (docs/wiring-variants.md): the one chosen in the viewer (variant.yaml) or
    # "as in project"; source_electrical is the electrical.yaml model before the variant
    variant: Variant | None = None
    default_variant: Variant | None = None
    source_electrical: Electrical | None = None
    # Panel questions built by code from the calculation (panel_questions.panel_questions), id
    # "panel_…"
    auto_questions: list[Question] = field(default_factory=list)
    # Digest of the answers this report is built on (answers_file.build_digest): is a build stale
    answers_digest: str = ""

    @property
    def questions(self) -> list[Question]:
        """All project questions: from intake.yaml and built by code. Plumbing switched off
        (model/plumbing.PLUMBING_ENABLED): its questions are not in the report; intake.yaml keeps
        them, so the paths questions[k] of the remarks stay true."""
        own = self.intake.questions if self.intake else []
        if not plumbing_enabled():
            own = [q for q in own if q.stage is not Stage.PLUMBING]
        return [*own, *self.auto_questions]

    @property
    def errors(self) -> list[Issue]:
        return [i for i in self.issues if i.severity is Severity.ERROR]

    @property
    def warnings(self) -> list[Issue]:
        return [i for i in self.issues if i.severity is Severity.WARNING]

    @property
    def ok(self) -> bool:
        return not self.errors


# --- YAML loading and pydantic error translation -----------------------------


# --- Plan rules --------------------------------------------------------------


# --- Electrical rules --------------------------------------------------------


# --- Whole project -----------------------------------------------------------


# --- Questions and answers ----------------------------------------------------


def validate_project(project_dir: Path) -> Report:
    """Load and check the project: intake, answers, plan, electrical."""
    report = Report()
    intake, issues = load_optional(project_dir / INTAKE_FILE, Intake)
    report.issues += issues
    report.intake = intake
    answers, issues = load_optional(project_dir / ANSWERS_FILE, Answers)
    report.issues += issues
    answers_path = project_dir / ANSWERS_FILE
    report.answers_digest = build_digest(
        answers_path.read_text("utf-8") if answers_path.exists() else None
    )
    own = [k for k in (answers.answers if answers else {}) if not k.startswith(AUTO_PREFIXES)]
    if own and intake is None:
        report.issues.append(Issue(ANSWERS_FILE, "", f"есть ответы, но нет {INTAKE_FILE}"))

    raw: dict[Stage, Any] = {}
    room_path = project_dir / ROOM_FILE
    if room_path.exists() or intake is None:
        data, issues = load_yaml(room_path)
        report.issues += issues
        if data is not None:
            raw[Stage.PLAN] = data
    files = (
        (Stage.ELECTRICAL, ELECTRICAL_FILE),
        (Stage.PLUMBING, PLUMBING_FILE),
        (Stage.FURNITURE, FURNITURE_FILE),
    )
    for stage, name in files:
        path = project_dir / name
        if path.exists():
            data, issues = load_yaml(path)
            report.issues += issues
            if data is not None:
                raw[stage] = data
    report.issues += apply_studio(project_dir.parent / STUDIO_FILE, raw)
    if intake is not None:
        report.question_states, issues = apply_answers(intake, answers or Answers(), raw)
        report.issues += issues
        covered = _question_paths(intake, raw)
    else:
        covered = set()
    report.auto_questions, states, issues = apply_auto_answers(answers or Answers(), raw)
    report.question_states.update(states)
    report.issues += issues
    _validate_stages(report, raw, project_dir)
    if intake is not None:
        report.issues += object_issues(intake.questions, *_elements(report))
    # A warning about a field that already has a question duplicates the question
    report.issues = [
        i for i in report.issues if i.severity is Severity.ERROR or (i.file, i.path) not in covered
    ]
    return report


def _elements(report: Report) -> tuple[set[str] | None, set[str] | None]:
    """What a question's `object` may name: the walls «<room>.<wall>» of the plan and the point
    ids of the electrical model (with the master switch code adds); None — not loaded."""
    walls = (
        {f"{r.id}.{w.id}" for r in report.plan.rooms for w in r.walls}
        if report.plan is not None
        else None
    )
    models = [m for m in (report.source_electrical, report.electrical) if m is not None]
    points = {p.id for m in models for p in m.points} if models else None
    return walls, points


def _question_paths(intake: Intake, raw: dict[Stage, Any]) -> set[tuple[str, str]]:
    """(file, index path) of every field that has a question."""
    out: set[tuple[str, str]] = set()
    for q in intake.questions:
        data, file = raw.get(q.stage), STAGE_FILE.get(q.stage)
        if q.target is None or data is None or file is None:
            continue
        for target in (q.target, *q.also):
            try:
                out.add((file, index_path(data, target)))
            except StopIteration:
                continue  # a missing target is already reported as an error
    return out


def _validate_stages(report: Report, raw: dict[Stage, Any], project_dir: Path) -> None:

    if Stage.PLAN not in raw:
        return
    plan, issues = parse_model(Plan, raw[Stage.PLAN], ROOM_FILE)
    report.issues += issues
    if plan is None:
        return
    chosen, issues = load_optional(project_dir / VARIANT_FILE, Variant)
    report.issues += [
        Issue(i.file, i.path, f"{i.message} — вариант «как в проекте»", Severity.WARNING)
        for i in issues
    ]
    if chosen is not None and chosen.ceiling_height is not None:
        # An edit from the viewer: the field counts as set (not the 2700 assumption)
        plan = plan.model_copy(update={"ceiling_height": chosen.ceiling_height})
    report.plan = plan
    issues, report.contours = validate_plan(plan)
    report.issues += issues
    plumbing: Plumbing | None = None
    plumbing_issues: list[Issue] = []
    if Stage.PLUMBING in raw:
        plumbing, plumbing_issues = parse_model(Plumbing, raw[Stage.PLUMBING], PLUMBING_FILE)
    elec = None
    if Stage.ELECTRICAL in raw:
        elec, issues = parse_model(Electrical, raw[Stage.ELECTRICAL], ELECTRICAL_FILE)
        report.issues += issues
    if plumbing is not None:
        plumbing_issues += validate_plumbing(plumbing, plan, report.contours, elec)
    # Floor heating takes the fixture spots from plumbing and the solid furniture — only from a
    # stage that is drawn (pipeline/assessment.plumbing_of, furniture_of): they are read first.
    # Plumbing switched off: its spots still cut floor heating if the file is valid (its hidden
    # questions no longer block them), so heating stays off the fixtures; the file's remarks
    # and the stage are not reported.
    spots = (
        heating_spots(plan, report.contours, plumbing)
        if plumbing is not None and _stage_draws(report, Stage.PLUMBING, plumbing_issues)
        else None
    )
    furniture = _validate_furniture(report, raw, plan)
    if elec is not None:
        _validate_electrical(report, elec, project_dir, plan, chosen, spots, furniture)
    if not plumbing_enabled():
        if Stage.PLUMBING in raw:
            report.issues.append(Issue(PLUMBING_FILE, "", PLUMBING_OFF, Severity.WARNING))
        return
    report.issues += plumbing_issues
    report.plumbing = plumbing


def _stage_draws(report: Report, stage: Stage, issues: list[Issue]) -> bool:
    """The stage is drawn: its file has no errors and its open questions do not stop it (the
    same rule as validation/assess.assess; the plan building is checked by its stages)."""
    if any(i.severity is Severity.ERROR for i in issues):
        return False
    return questions_block(open_questions(report.questions, report.question_states, stage)) is None


def _validate_furniture(
    report: Report, raw: dict[Stage, Any], plan: Plan
) -> dict[str, list[HeatingExclude]] | None:
    """furniture.yaml: parsed and checked; its solid pieces by room for floor heating, None when
    there is no file or the stage is not drawn (errors, blocking questions): floor heating then
    ignores the furniture, as the sheets do."""
    if Stage.FURNITURE not in raw:
        return None
    furniture, issues = parse_model(Furniture, raw[Stage.FURNITURE], FURNITURE_FILE)
    report.issues += issues
    if furniture is None:
        return None
    issues = validate_furniture(furniture, plan, report.contours)
    report.issues += issues
    report.furniture = furniture
    if not _stage_draws(report, Stage.FURNITURE, issues):
        return None
    return solid_spots(furniture)


def _validate_electrical(
    report: Report,
    elec: Electrical,
    project_dir: Path,
    plan: Plan,
    chosen: Variant | None,
    spots: dict[str, list[HeatingExclude]] | None = None,
    furniture: dict[str, list[HeatingExclude]] | None = None,
) -> None:
    source_issues = floor_heating_source(elec, plan, report.contours)
    report.issues += source_issues
    if all(i.severity is Severity.WARNING for i in source_issues):
        # Floor heating: auto zones, plumbing spots and furniture in the zones, the zones' power
        # on the controllers; a controller's own power is compared with the zones as drawn
        elec = with_heating(plan, report.contours, elec, spots, furniture)
        report.issues += heating_power_issues(elec, plan, report.contours)
    report.source_electrical = elec
    report.default_variant = default_variant(elec)
    if chosen is not None and chosen.route not in project_routes(elec):
        report.issues.append(
            Issue(
                VARIANT_FILE,
                "route",
                f"трассы «{chosen.route}» в проекте нет (electrical.yaml routes) — "
                "вариант «как в проекте»",
                Severity.WARNING,
            )
        )
        chosen = None
    report.variant = chosen or report.default_variant
    # The master switch point: from the model, or next to the panel (an assumption, master.py)
    elec = with_master_switch(plan, apply_variant(elec, report.variant))
    report.electrical = elec
    elec_issues = validate_electrical(elec, plan, report.contours)
    report.issues += elec_issues
    if not any(i.severity is Severity.ERROR for i in [*report.issues, *elec_issues]):
        # premium and proper: each line from the panel has its own group (lines.py)
        report.electrical = split_by_lines(plan, report.contours, elec)
    # An error in wiring edits does not stop the build: wiring is built automatically
    wiring_file, issues = load_optional(project_dir / WIRING_FILE, WiringFile)
    report.issues += [
        Issue(i.file, i.path, f"{i.message} — правки проводки не применены", Severity.WARNING)
        for i in issues
    ]
    report.wiring_file = wiring_file
    if wiring_file is not None:
        report.wiring_edits = wiring_file.edits_for(report.variant.key, report.default_variant.key)
