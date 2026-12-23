"""Project assessment: question weights and the status of each stage: build, build with
questions, or not.

The code weighs a question by the field it points to, not the analyzer: the same project
always gets the same status.

    geometry (length, turn, origin, start_angle)    critical if there is no value, else major
    anchoring (offset, width, wall, ceiling, …)     major
    the rest (height, thickness, sill, group, …)    minor
    question without target                         weight set by the analyzer

A stage is not built if there is an open critical question or the weight sum (major 3,
minor 1) exceeds WEIGHT_LIMIT: "not enough data". Electrical without a finished plan is blocked.
"""

from __future__ import annotations

from collections.abc import Mapping, Sequence
from dataclasses import dataclass, field
from enum import StrEnum
from typing import TYPE_CHECKING

from floorplan_engine.model.furniture import FURNITURE_FILE
from floorplan_engine.model.intake import QSeverity, Question, Stage
from floorplan_engine.model.plumbing import PLUMBING_FILE, plumbing_enabled
from floorplan_engine.validation.issues import ELECTRICAL_FILE, ROOM_FILE, QuestionState

if TYPE_CHECKING:  # validate.py uses stage_questions_block before the report is assessed
    from floorplan_engine.validation.validate import Report

GEOMETRY_FIELDS = frozenset({"length", "turn", "origin", "start_angle"})
PLACEMENT_FIELDS = frozenset({"offset", "width", "wall", "ceiling", "start", "end", "room"})
SAFETY_FIELDS = frozenset({"npe_relay"})  # protecting people: an important question
WEIGHTS = {QSeverity.CRITICAL: 0, QSeverity.MAJOR: 3, QSeverity.MINOR: 1}
WEIGHT_LIMIT = 12

# Stages we can already build, and their files
STAGE_FILES = {
    Stage.PLAN: ROOM_FILE,
    Stage.ELECTRICAL: ELECTRICAL_FILE,
    Stage.PLUMBING: PLUMBING_FILE,
    Stage.FURNITURE: FURNITURE_FILE,
}
DEPENDS_ON = {
    Stage.ELECTRICAL: Stage.PLAN,
    Stage.FURNITURE: Stage.PLAN,
    Stage.LIGHTING: Stage.PLAN,
    Stage.POWER: Stage.PLAN,
    Stage.WIRING: Stage.PLAN,
    Stage.PLUMBING: Stage.PLAN,
    Stage.PANEL: Stage.ELECTRICAL,
}


class Status(StrEnum):
    READY = "ready"  # builds, no questions
    QUESTIONS = "questions"  # builds on assumptions, questions in the report
    INSUFFICIENT = "insufficient"  # not enough data, not built
    INVALID = "invalid"  # YAML errors, not built
    BLOCKED = "blocked"  # a stage it depends on is not ready
    ABSENT = "absent"  # no data, will not be done
    UNSUPPORTED = "unsupported"  # there is data, but the stage cannot be built yet

    @property
    def builds(self) -> bool:
        return self in (Status.READY, Status.QUESTIONS)


STATUS_TEXT = {
    Status.READY: "готово",
    Status.QUESTIONS: "строится, есть вопросы",
    Status.INSUFFICIENT: "мало данных — не строится",
    Status.INVALID: "ошибки в данных — не строится",
    Status.BLOCKED: "заблокирован",
    Status.ABSENT: "данных нет, делать не буду",
    Status.UNSUPPORTED: "данные есть, этап пока не поддерживается",
}


def severity(q: Question) -> QSeverity:
    if q.target is None:
        assert q.severity is not None  # guaranteed by the schema
        return q.severity
    name = q.target.rsplit(".", 1)[-1]
    if name in GEOMETRY_FIELDS:
        return QSeverity.CRITICAL if q.assumption is None else QSeverity.MAJOR
    if name in PLACEMENT_FIELDS or name in SAFETY_FIELDS:
        return QSeverity.MAJOR
    return QSeverity.MINOR


OPEN_STATES = ("open", "text", "returned")  # a question in these states still counts


def open_questions(
    questions: Sequence[Question], states: Mapping[str, QuestionState], stage: Stage
) -> list[Question]:
    """The stage's questions that are not answered yet."""
    return [q for q in questions if q.stage is stage and states.get(q.id, "open") in OPEN_STATES]


def questions_block(questions: Sequence[Question]) -> str | None:
    """Why open questions stop their stage (a critical one, or too much weight); None — they
    do not."""
    critical = sum(1 for q in questions if severity(q) is QSeverity.CRITICAL)
    if critical:
        return f"критичных вопросов: {critical}"
    weight = sum(WEIGHTS[severity(q)] for q in questions)
    if weight > WEIGHT_LIMIT:
        return f"вес вопросов {weight} больше {WEIGHT_LIMIT}"
    return None


@dataclass
class StageResult:
    stage: Stage
    status: Status
    reason: str = ""
    open_questions: list[Question] = field(default_factory=list)

    @property
    def weight(self) -> int:
        return sum(WEIGHTS[severity(q)] for q in self.open_questions)

    def count(self, level: QSeverity) -> int:
        return sum(1 for q in self.open_questions if severity(q) is level)


# Stages always in the report (missing ones show "no file"); the rest only if something is known
ALWAYS = frozenset({Stage.PLAN, Stage.ELECTRICAL})


def _stages_in_play(report: Report) -> list[Stage]:
    present = set(ALWAYS)
    for stage, model in ((Stage.PLUMBING, report.plumbing), (Stage.FURNITURE, report.furniture)):
        if model is not None or any(i.file == STAGE_FILES[stage] for i in report.issues):
            present.add(stage)
    if report.intake is not None:
        present |= set(report.intake.stages)
    present |= {q.stage for q in report.questions}
    if not plumbing_enabled():  # switched off (model/plumbing.py): not even "no data"
        present.discard(Stage.PLUMBING)
    return [s for s in Stage if s in present]


def assess(report: Report) -> list[StageResult]:
    """Status of each stage something is known about, in Stage order."""
    intake = report.intake
    results: dict[Stage, StageResult] = {}
    for stage in _stages_in_play(report):
        open_q = open_questions(report.questions, report.question_states, stage)
        result = StageResult(stage, Status.READY, open_questions=open_q)
        results[stage] = result
        note = intake.stages.get(stage) if intake else None
        file = STAGE_FILES.get(stage)
        has_model = (
            (stage is Stage.PLAN and report.plan is not None)
            or (stage is Stage.ELECTRICAL and report.electrical is not None)
            or (stage is Stage.PLUMBING and report.plumbing is not None)
            or (stage is Stage.FURNITURE and report.furniture is not None)
        )
        errors = [i for i in report.errors if file is not None and i.file in (file,)]
        parent = DEPENDS_ON.get(stage)
        if stage is Stage.PANEL:
            # The panel builds together with electrical; its questions do not stop it
            built = parent in results and results[parent].status.builds
            result.status = (
                Status.BLOCKED if not built else Status.QUESTIONS if open_q else Status.READY
            )
            result.reason = "" if built else f"не готов этап {parent}"
        elif file is None:
            result.status = (
                Status.ABSENT
                if note is not None and note.status == "absent"
                else Status.UNSUPPORTED
            )
            result.reason = note.note if note else ""
        elif errors:
            result.status = Status.INVALID
            result.reason = f"ошибок: {len(errors)}"
        elif (blocked := questions_block(open_q)) is not None:
            result.status = Status.INSUFFICIENT
            result.reason = blocked
        elif not has_model:
            result.status = Status.ABSENT
            result.reason = note.note if note else f"нет {file}"
        elif parent is not None and parent in results and not results[parent].status.builds:
            result.status = Status.BLOCKED
            result.reason = f"не готов этап {parent.value}"
        elif open_q:
            result.status = Status.QUESTIONS
    return list(results.values())
