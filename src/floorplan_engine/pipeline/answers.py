"""Answers from the viewer: a value is checked before it goes into answers.yaml; the developer
takes a client answer into account or sends it back (review_answer)."""

from __future__ import annotations

import re
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Literal

import yaml

from floorplan_engine.electrical.panel_questions import AUTO_PREFIX
from floorplan_engine.model.intake import (
    ANSWERS_FILE,
    Accept,
    Answer,
    AnswerNote,
    Answers,
    Question,
    Stage,
    TextAnswer,
)
from floorplan_engine.pipeline.variants import save_variant
from floorplan_engine.validation.answers_file import build_digest, edit_answers, parse_answers
from floorplan_engine.validation.issues import (
    ELECTRICAL_FILE,
    VARIANT_FILE,
    WIRING_FILE,
    Issue,
)
from floorplan_engine.validation.validate import validate_project

MAX_ANSWER_TEXT = 2000


@dataclass
class AnswerSaved:
    """save_answers: why the answer was refused (nothing changed then) and whether the build
    depends on it; blocked_by are other answered questions in the way of the new errors."""

    issues: list[Issue] = field(default_factory=list)
    rebuild: bool = False
    blocked_by: list[Question] = field(default_factory=list)


def _parse_answer(qid: str, raw: Any) -> Answer | Issue | None:
    """An answer from the viewer: a number, a string, a list of groups, {accept: true}, {text};
    None removes it. The analyzer alone marks an answer resolved."""
    path = f"answers.{qid}"
    if raw is None:
        return None
    if isinstance(raw, float) or type(raw) is int:
        return float(raw)
    if isinstance(raw, str):
        return raw.strip() or Issue(ANSWERS_FILE, path, "пустой ответ")
    if isinstance(raw, list) and raw and all(isinstance(g, str) and g for g in raw):
        return list(raw)
    if raw == {"accept": True}:
        return Accept(accept=True)
    if isinstance(raw, dict) and set(raw) == {"text"} and isinstance(raw["text"], str):
        text = raw["text"].strip()
        if not text:
            return Issue(ANSWERS_FILE, path, "пустой ответ")
        if len(text) > MAX_ANSWER_TEXT:
            return Issue(ANSWERS_FILE, path, f"ответ длиннее {MAX_ANSWER_TEXT} символов")
        return TextAnswer(text=text)
    message = "ожидается число, строка, список групп, { accept: true } или { text: ... }"
    return Issue(ANSWERS_FILE, path, message)


def _unknown_groups(question: Question, answer: Answer | None, old: Answer | None) -> list[str]:
    """Groups of a fresh groups answer that the model does not have. A group kept from the stored
    answer is not new input: it was removed from the model later and the build skips it with a
    warning, so resending it (the wizard sends the whole list) is not refused."""
    if question.answer != "groups" or not isinstance(answer, list):
        return []
    before = set(old) if isinstance(old, list) else set()
    return [g for g in answer if g not in question.options and g not in before]


def for_client(question: Question) -> bool:
    """A question the client sees and answers: asked of them, or a panel setting (the wizard)."""
    return question.audience == "client" or question.stage is Stage.PANEL


def for_installer(question: Question) -> bool:
    """A question the installer sees and answers: asked of them (decision 2026-11-28)."""
    return question.audience == "installer"


def save_answer(
    project: Path,
    qid: str,
    raw: Any,
    note: AnswerNote | None,
    *,
    client: bool = False,
    installer: bool = False,
) -> AnswerSaved:
    """Save one answer from the viewer to answers.yaml (raw None removes it)."""
    return save_answers(project, {qid: raw}, note, client=client, installer=installer)


def save_answers(
    project: Path,
    items: dict[str, Any],
    note: AnswerNote | None,
    *,
    client: bool = False,
    installer: bool = False,
) -> AnswerSaved:
    """Save answers from the viewer to answers.yaml at once, with one check (None removes an
    answer). If any is refused, the file stays as it was: the model is checked with all of them,
    as the build would. A question may appear only with another answer of the same call (the
    inverter ones with panel_backup), so an id is looked up after the edit. A text answer
    waiting for the developer needs no rebuild. client: the caller is the client, who answers
    only their own questions and the panel settings (for_client); installer: the caller is the
    installer, who answers only the questions asked of them (for_installer)."""
    path = project / ANSWERS_FILE
    before = validate_project(project)
    old_text = path.read_text("utf-8") if path.exists() else None
    answers = parse_answers(old_text or "") or Answers()
    parsed: dict[str, Answer | None] = {}
    for qid, raw in items.items():
        answer = _parse_answer(qid, raw)
        if isinstance(answer, Issue):
            return AnswerSaved([answer])
        old = answers.answers.get(qid)
        if answer is None and isinstance(old, TextAnswer) and old.resolved:
            message = "ответ уже перенесён в модель: его можно изменить, но не снять"
            return AnswerSaved([Issue(ANSWERS_FILE, f"answers.{qid}", message)])
        parsed[qid] = answer
    new_text = old_text or ""
    for qid, answer in parsed.items():
        new_text = edit_answers(new_text, qid, answer, note)
    path.write_text(new_text, encoding="utf-8")
    after = validate_project(project)
    questions = {q.id: q for q in [*before.questions, *after.questions]}
    known = {(i.file, i.path) for i in before.errors}
    issues = (
        [
            Issue(ANSWERS_FILE, f"answers.{qid}", f"вопроса «{qid}» нет")
            for qid, answer in parsed.items()
            if answer is not None and qid not in questions
        ]
        or [
            Issue(ANSWERS_FILE, f"answers.{qid}", "на этот вопрос отвечает студия")
            for qid in parsed
            if client and qid in questions and not for_client(questions[qid])
        ]
        or [
            Issue(ANSWERS_FILE, f"answers.{qid}", "этот вопрос задан не монтажнику")
            for qid in parsed
            if installer and qid in questions and not for_installer(questions[qid])
        ]
        or [
            Issue(
                ANSWERS_FILE,
                f"answers.{qid}",
                f"групп {', '.join(unknown)} нет в модели; "
                f"ожидается список групп из: {', '.join(questions[qid].options)}",
            )
            for qid, answer in parsed.items()
            if qid in questions
            and (unknown := _unknown_groups(questions[qid], answer, answers.answers.get(qid)))
        ]
        or [i for i in after.errors if (i.file, i.path) not in known]
    )
    if issues:
        if old_text is None:
            path.unlink()
        else:
            path.write_text(old_text, encoding="utf-8")
        blocked = [
            q
            for q in before.questions
            if q.id not in parsed
            and q.id in answers.answers
            and q.target is not None
            and any(q.target.split(".")[-1] in i.message for i in issues)
        ]
        return AnswerSaved(issues, blocked_by=blocked)
    return AnswerSaved(rebuild=build_digest(old_text) != build_digest(new_text))


def save_wizard(
    project: Path,
    variant: dict[str, Any] | None,
    items: dict[str, Any],
    note: AnswerNote | None,
    *,
    client: bool = False,
    installer: bool = False,
) -> AnswerSaved:
    """The setup wizard: a wiring variant and answers together, for one rebuild. If the answers
    are refused, variant.yaml goes back too: either everything is saved or nothing is."""
    path = project / VARIANT_FILE
    old_variant = path.read_text("utf-8") if path.exists() else None
    if variant is not None:
        issues = save_variant(project, variant)
        if issues:
            return AnswerSaved(issues)
    saved = (
        save_answers(project, items, note, client=client, installer=installer)
        if items
        else AnswerSaved()
    )
    if saved.issues and variant is not None:
        if old_variant is None:
            path.unlink()
        else:
            path.write_text(old_variant, encoding="utf-8")
    saved.rebuild = not saved.issues and (saved.rebuild or variant is not None)
    return saved


_PANEL_KEY = re.compile(r"panel:[ \t]*(#.*)?")
_FLOW_BACKUP = re.compile(r"backup:[ \t]*[^,}\s]+[ \t]*,?[ \t]*")


def _panel_without_backup(lines: list[str]) -> list[str]:
    """Lines of electrical.yaml without `backup` in the top-level `panel` block (block or flow
    style). A block left empty goes with its header and the comments right above it: they
    describe it."""
    out = list(lines)
    for i, line in enumerate(out):
        if line.startswith("panel:") and "{" in line:  # panel: { backup: none, demand: 0.4 }
            line = _FLOW_BACKUP.sub("", line, count=1).replace(", }", " }")
            if re.match(r"panel:[ \t]*\{[ \t]*\}", line):
                return _drop_block(out, i, i + 1)
            out[i] = line
            return out
        if not _PANEL_KEY.fullmatch(line.rstrip("\n")):
            continue
        end = i + 1
        while end < len(out) and (not out[end].strip() or out[end][0] in " \t#"):
            end += 1
        while end > i + 1 and (not out[end - 1].strip() or out[end - 1].startswith("#")):
            end -= 1  # blank lines and comments of the next key are not the block's
        body = [
            j for j in range(i + 1, end) if out[j].strip() and not out[j].lstrip().startswith("#")
        ]
        indent = min((len(out[j]) - len(out[j].lstrip()) for j in body), default=0)
        backup = [
            j for j in body if out[j][indent:].startswith("backup:") and out[j][:indent].isspace()
        ]
        if not backup:
            return out
        if len(body) == 1:
            return _drop_block(out, i, end)
        del out[backup[0]]
        return out
    return out


def _drop_block(lines: list[str], start: int, end: int) -> list[str]:
    while start > 0 and lines[start - 1].startswith("#"):
        start -= 1
    return lines[:start] + lines[end:]


def drop_panel_backup(text: str) -> str | None:
    """electrical.yaml without panel.backup, comments and order kept, so the wizard asks about the
    backup again (panel_backup); None if there is none or the text edit would change anything
    else (the file is then left alone)."""
    try:
        data = yaml.safe_load(text)
    except yaml.YAMLError:
        return None
    panel = data.get("panel") if isinstance(data, dict) else None
    if not isinstance(panel, dict) or "backup" not in panel:
        return None
    new = "".join(_panel_without_backup(text.splitlines(keepends=True)))
    want = {k: v for k, v in data.items() if k != "panel"}
    if rest := {k: v for k, v in panel.items() if k != "backup"}:
        want["panel"] = rest
    try:
        return new if yaml.safe_load(new) == want else None
    except yaml.YAMLError:
        return None


def reset_setup(project: Path) -> AnswerSaved:
    """Back to the project as drawn: the wiring variant with its mounting settings and the ceiling
    height from the viewer (variant.yaml), the panel answers (panel_…), the backup written in the
    model (panel.backup, so the wizard asks it again) and old manual wiring edits (wiring.yaml) go,
    so cables and the panel are calculated anew. Answers about the flat itself stay. If the model
    gets a new error without them, every file goes back. Nothing to reset — no rebuild."""
    names = (VARIANT_FILE, WIRING_FILE, ANSWERS_FILE, ELECTRICAL_FILE)
    old = {p: p.read_text("utf-8") for p in (project / n for n in names) if p.exists()}
    answers_path = project / ANSWERS_FILE
    electrical_path = project / ELECTRICAL_FILE
    text = old.get(answers_path, "")
    answers = parse_answers(text) or Answers()  # a broken file is left for the check to report
    asked = [qid for qid in answers.answers if qid.startswith(AUTO_PREFIX)]
    electrical = drop_panel_backup(old.get(electrical_path, ""))
    dropped = old.keys() - {answers_path, electrical_path}
    if not asked and not dropped and electrical is None:
        return AnswerSaved()
    known = {(i.file, i.path) for i in validate_project(project).errors}
    for path in dropped:
        path.unlink()
    for qid in asked:
        text = edit_answers(text, qid, None, None)
    if asked:
        answers_path.write_text(text, encoding="utf-8")
    if electrical is not None:
        electrical_path.write_text(electrical, encoding="utf-8")
    issues = [i for i in validate_project(project).errors if (i.file, i.path) not in known]
    if issues:
        for path, before in old.items():
            path.write_text(before, encoding="utf-8")
    return AnswerSaved(issues, rebuild=not issues)


def review_answer(
    project: Path,
    qid: str,
    outcome: Literal["resolve", "return"],
    comment: str | None,
    note: AnswerNote | None,
) -> AnswerSaved:
    """The developer reviews a text answer waiting for them (a client one first of all): resolve
    — taken into account, the question closes (the sources are edited separately, if needed);
    return — sent back with a comment, the question is open again. The client's answer and log
    entry stay; the reviewer is added to the log. Resolving changes the build (the stage weight),
    returning does not."""
    path = project / ANSWERS_FILE
    where = f"answers.{qid}"
    old_text = path.read_text("utf-8") if path.exists() else None
    answers = parse_answers(old_text or "")
    answer = answers.answers.get(qid) if answers is not None else None
    if answers is None or not isinstance(answer, TextAnswer):
        return AnswerSaved([Issue(ANSWERS_FILE, where, "нет текстового ответа на этот вопрос")])
    if answer.resolved or answer.returned is not None:
        return AnswerSaved([Issue(ANSWERS_FILE, where, "ответ уже разобран")])
    text = (comment or "").strip()
    if outcome == "return" and not text:
        return AnswerSaved(
            [Issue(ANSWERS_FILE, where, "вернуть ответ можно только с комментарием")]
        )
    if len(text) > MAX_ANSWER_TEXT:
        message = f"комментарий длиннее {MAX_ANSWER_TEXT} символов"
        return AnswerSaved([Issue(ANSWERS_FILE, where, message)])
    reviewed = (
        TextAnswer(text=answer.text, resolved=True)
        if outcome == "resolve"
        else TextAnswer(text=answer.text, returned=text)
    )
    logged = answers.log.get(qid)
    if note is not None:
        logged = (logged or AnswerNote(at=note.at)).model_copy(
            update={"reviewed_at": note.at, "reviewed_by": note.by}
        )
    new_text = edit_answers(old_text or "", qid, reviewed, logged)
    path.write_text(new_text, encoding="utf-8")
    return AnswerSaved(rebuild=build_digest(old_text) != build_digest(new_text))
