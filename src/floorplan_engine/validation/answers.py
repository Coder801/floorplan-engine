"""Applied on top of the model: the studio profile (projects/studio.yaml), answers from
answers.yaml into fields by `target`, auto answers to code-built questions (panel questions and
the floor heating controllers without a zone, electrical/heating_auto.py)."""

from __future__ import annotations

from pathlib import Path
from typing import Any

from pydantic import ValidationError

from floorplan_engine.electrical.heating_auto import HEATING_PREFIX, HEATING_ROOMS, auto_heating
from floorplan_engine.electrical.lines import split_by_lines
from floorplan_engine.electrical.panel import build_panel
from floorplan_engine.electrical.panel_questions import (
    AUTO_PREFIX,
    FLOAT_FIELDS,
    GROUPS_FIELD,
    panel_questions,
)
from floorplan_engine.electrical.switch_questions import SWITCH_PREFIX, switch_questions
from floorplan_engine.model.furniture import FURNITURE_FILE
from floorplan_engine.model.intake import (
    ADDRESSEE,
    ANSWERS_FILE,
    INTAKE_FILE,
    Accept,
    Answers,
    Intake,
    Question,
    Stage,
    TargetError,
    TextAnswer,
    get_target,
    set_target,
)
from floorplan_engine.model.plumbing import PLUMBING_FILE
from floorplan_engine.model.schema import (
    Electrical,
    Plan,
    Studio,
)
from floorplan_engine.validation.issues import (
    ELECTRICAL_FILE,
    ROOM_FILE,
    Issue,
    M,
    QuestionState,
    Severity,
    format_value,
    load_yaml,
    parse_model,
)
from floorplan_engine.validation.plan import (
    validate_plan,
)

STAGE_FILE = {
    Stage.PLAN: ROOM_FILE,
    Stage.ELECTRICAL: ELECTRICAL_FILE,
    Stage.PLUMBING: PLUMBING_FILE,
    Stage.FURNITURE: FURNITURE_FILE,
}
# Ids of code-built questions: never written in intake.yaml
AUTO_PREFIXES = (AUTO_PREFIX, HEATING_PREFIX, SWITCH_PREFIX)


def load_optional(path: Path, model: type[M]) -> tuple[M | None, list[Issue]]:
    if not path.exists():
        return None, []
    data, issues = load_yaml(path)
    if data is None:
        return None, issues
    return parse_model(model, data, path.name)


def apply_studio(path: Path, raw: dict[Stage, Any]) -> list[Issue]:
    """Title block boxes from the studio profile go into the plan `sheet` where they are empty (raw
    is changed in place). What room.yaml fills in beats the profile."""
    plan = raw.get(Stage.PLAN)
    studio, issues = load_optional(path, Studio)
    if studio is None or not isinstance(plan, dict):
        return issues
    sheet = plan.setdefault("sheet", {})
    if not isinstance(sheet, dict):
        return issues  # the room.yaml check will report a type error
    for key, value in studio.model_dump(exclude_defaults=True).items():
        if not sheet.get(key):
            sheet[key] = value
    return issues


def text_state(answer: TextAnswer) -> QuestionState:
    """A text answer: taken into account, sent back, or waiting for the developer."""
    if answer.resolved:
        return "answered"
    return "returned" if answer.returned is not None else "text"


def _client_answer(question: Question, answer: object, path: str) -> Issue | None:
    """A client or installer question only clarifies: the answer is { text } of any kind and is
    never put into the model; a choice is one of the options, a value is a number."""
    if not isinstance(answer, TextAnswer):
        message = (
            f"вопрос {ADDRESSEE[question.audience]} только уточняет: ответ — {{ text: ... }}, "
            "в модель он не идёт"
        )
        return Issue(ANSWERS_FILE, path, message)
    if question.answer == "choice" and answer.text not in question.options:
        return Issue(ANSWERS_FILE, path, f"допустимые ответы: {', '.join(question.options)}")
    if question.answer == "value":
        try:
            float(answer.text.replace(",", "."))
        except ValueError:
            return Issue(ANSWERS_FILE, path, f"ожидается число{format_value(answer.text)}")
    return None


def apply_answers(
    intake: Intake, answers: Answers, raw: dict[Stage, Any]
) -> tuple[dict[str, QuestionState], list[Issue]]:
    """Apply answers to the raw stage data (raw is changed in place).

    A value or a choice is put into the question target; text waits for the developer;
    accept keeps the assumption; a client question is never put into the model. The source
    YAML files are not rewritten.
    """
    issues: list[Issue] = [
        Issue(
            INTAKE_FILE,
            f"questions[{k}].id",
            f"id «{q.id}»: префиксы {', '.join(AUTO_PREFIXES)} — у вопросов, которые строит код "
            "(щит, тёплый пол, клавиши выключателей); дайте вопросу другой id",
        )
        for k, q in enumerate(intake.questions)
        if q.id.startswith(AUTO_PREFIXES)
    ]
    states: dict[str, QuestionState] = {q.id: "open" for q in intake.questions}
    by_id = {q.id: q for q in intake.questions}
    for k, q in enumerate(intake.questions):
        data = raw.get(q.stage)
        if q.target is None or data is None:
            continue
        paths = [("target", q.target), *((f"also[{n}]", t) for n, t in enumerate(q.also))]
        for key, target in paths:
            try:
                get_target(data, target)
            except TargetError as exc:
                issues.append(Issue(INTAKE_FILE, f"questions[{k}].{key}", str(exc)))
    for qid, answer in answers.answers.items():
        if qid.startswith(AUTO_PREFIXES):
            continue  # a panel or heating question: the code builds it (apply_auto_answers)
        path = f"answers.{qid}"
        question = by_id.get(qid)
        if question is None:
            issues.append(Issue(ANSWERS_FILE, path, f"вопроса «{qid}» нет в {INTAKE_FILE}"))
            continue
        if question.clarifying:
            issue = _client_answer(question, answer, path)
            if issue is not None:
                issues.append(issue)
            elif isinstance(answer, TextAnswer):
                states[qid] = text_state(answer)
            continue
        if isinstance(answer, Accept):
            states[qid] = "accepted"
            continue
        if isinstance(answer, TextAnswer):
            states[qid] = text_state(answer)
            continue
        if question.answer == "text":
            issues.append(Issue(ANSWERS_FILE, path, "на этот вопрос нужен ответ { text: ... }"))
            continue
        if question.answer == "groups":
            issues.append(Issue(ANSWERS_FILE, path, "ответ списком групп — только у вопросов щита"))
            continue
        if question.answer == "value" and not isinstance(answer, float):
            issues.append(Issue(ANSWERS_FILE, path, f"ожидается число{format_value(answer)}"))
            continue
        if question.answer == "choice" and answer not in question.options:
            issues.append(
                Issue(ANSWERS_FILE, path, f"допустимые ответы: {', '.join(question.options)}")
            )
            continue
        data = raw.get(question.stage)
        assert question.target is not None  # the schema forbids value and choice without target
        if data is None:
            issues.append(
                Issue(ANSWERS_FILE, path, f"нет {STAGE_FILE.get(question.stage, question.stage)}")
            )
            continue
        try:
            for target in (question.target, *question.also):
                set_target(data, target, answer)
        except TargetError as exc:
            issues.append(Issue(ANSWERS_FILE, path, str(exc)))
            continue
        states[qid] = "answered"
    return states, issues


def object_issues(
    questions: list[Question], walls: set[str] | None, points: set[str] | None
) -> list[Issue]:
    """A question's `object` names an element the model has: a wall «<room>.<wall>» of room.yaml,
    a point id of electrical.yaml. A missing one is a warning, not an error: the question stands,
    only the viewer has nothing to show. None — that part of the model is not loaded (no file or
    it did not parse): not checked."""
    issues: list[Issue] = []
    for k, q in enumerate(questions):
        if q.object is None:
            continue
        kind, _, rest = q.object.partition(":")
        known, file = (walls, ROOM_FILE) if kind == "wall" else (points, ELECTRICAL_FILE)
        if known is None or rest in known:
            continue
        issues.append(
            Issue(
                INTAKE_FILE,
                f"questions[{k}].object",
                f"элемента «{q.object}» нет в {file}: вопрос не к чему привязать на чертеже",
                Severity.WARNING,
            )
        )
    return issues


def auto_questions(raw: dict[Stage, Any]) -> list[Question]:
    """Panel questions, floor heating controller questions and "which key turns on what"
    (switch_questions) from the raw stage data: plan and
    electrical are parsed silently, their errors are reported by the check."""
    plan_data, elec_data = raw.get(Stage.PLAN), raw.get(Stage.ELECTRICAL)
    if plan_data is None or elec_data is None:
        return []
    try:
        plan = Plan.model_validate(plan_data)
        model = Electrical.model_validate(elec_data)
    except ValidationError:
        return []
    elec = model
    issues, contours = validate_plan(plan)
    if not any(i.severity is Severity.ERROR for i in issues):
        elec = split_by_lines(plan, contours, model)
    panel = build_panel(plan, elec)
    heating = list(auto_heating(plan, model).questions)
    own = panel_questions(elec, panel, plan.language, model) if panel is not None else []
    return [*own, *heating, *switch_questions(plan, model)]


def _section_of(raw: dict[Stage, Any], name: str = "panel") -> dict[str, Any] | None:
    """A mapping section of the raw electrical stage (`panel`, `heating_rooms`); None if it is
    not a mapping."""
    elec = raw.get(Stage.ELECTRICAL)
    assert isinstance(elec, dict)
    section = elec.setdefault(name, {})
    return section if isinstance(section, dict) else None


def apply_auto_answers(
    answers: Answers, raw: dict[Stage, Any]
) -> tuple[list[Question], dict[str, QuestionState], list[Issue]]:
    """Panel questions and their answers. A value or choice is put into the electrical `panel`
    (raw is changed in place), then the questions are built again: answered fields no longer
    produce questions, and the panel section may change (backup, lines)."""
    states: dict[str, QuestionState] = {}
    issues: list[Issue] = []

    def apply(questions: list[Question]) -> None:
        for q in questions:
            answer = answers.answers.get(q.id)
            path = f"answers.{q.id}"
            if answer is None:
                states.setdefault(q.id, "open")
            elif isinstance(answer, Accept):
                states[q.id] = "accepted"
            elif isinstance(answer, TextAnswer):
                states[q.id] = text_state(answer)
            elif q.answer == "text":
                issues.append(Issue(ANSWERS_FILE, path, "на этот вопрос нужен ответ { text: ... }"))
            elif q.answer == "groups":
                if isinstance(answer, list):
                    # A group removed from the model after the answer is dropped with a
                    # warning; the stored answer stays, a group that comes back counts again
                    kept = [g for g in answer if g in q.options]
                    gone = [g for g in answer if g not in q.options]
                    if gone:
                        message = f"групп {', '.join(gone)} больше нет в модели — пропущены"
                        issues.append(Issue(ANSWERS_FILE, path, message, Severity.WARNING))
                    panel = _section_of(raw)
                    if gone and not kept:
                        states.setdefault(q.id, "open")  # nothing left: asked again
                    elif panel is not None:
                        panel[GROUPS_FIELD[q.id]] = kept
                        states[q.id] = "answered"
                else:
                    message = f"ожидается список групп из: {', '.join(q.options)}"
                    issues.append(Issue(ANSWERS_FILE, path, message))
            elif q.answer == "choice" and answer not in q.options:
                issues.append(
                    Issue(ANSWERS_FILE, path, f"допустимые ответы: {', '.join(q.options)}")
                )
            elif q.answer == "value" and not isinstance(answer, float):
                issues.append(Issue(ANSWERS_FILE, path, f"ожидается число{format_value(answer)}"))
            elif q.id.startswith(HEATING_PREFIX):
                assert q.target is not None
                rooms = _section_of(raw, HEATING_ROOMS)
                if rooms is not None:
                    rooms[q.target.removeprefix(f"{HEATING_ROOMS}.")] = answer
                    states[q.id] = "answered"
            else:
                assert q.target is not None
                panel = _section_of(raw)
                if panel is not None:
                    field = q.target.removeprefix("panel.")
                    # Whole fields get an int; the backup power stays as given (3.6 kW)
                    value = (
                        int(answer)
                        if isinstance(answer, float) and field not in FLOAT_FIELDS
                        else answer
                    )
                    panel[field] = value
                    states[q.id] = "answered"

    first = auto_questions(raw)
    apply(first)
    final = auto_questions(raw)
    apply(final)
    ids = {q.id for q in final}
    # An answered field question is no longer built: show it as answered
    final += [q for q in first if q.id not in ids and states.get(q.id) == "answered"]
    known = {q.id for q in final}
    for qid in answers.answers:
        if qid.startswith(AUTO_PREFIXES) and qid not in known:
            what = (
                "щита"
                if qid.startswith(AUTO_PREFIX)
                else "о зоне тёплого пола"
                if qid.startswith(HEATING_PREFIX)
                else "о клавишах выключателей"
            )
            issues.append(
                Issue(
                    ANSWERS_FILE,
                    f"answers.{qid}",
                    f"вопроса {what} больше нет — ответ не нужен",
                    Severity.WARNING,
                )
            )
    # Both passes check the same answers: one message each
    unique = list({(i.file, i.path, i.message): i for i in issues}.values())
    return final, {k: v for k, v in states.items() if k in known}, unique
