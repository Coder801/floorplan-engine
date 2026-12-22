"""What the folder viewer (viewer.py) and the database viewer (viewer_db.py) share: the .epd
manifest check, the caller's side (`side_of`: studio, client, installer) and which questions
it sees (`sees`, `shown`), what it may do (`permitted`), who answered (`answer_note`), and the
bodies of POST /answers, /answers/review and /wizard, the right to /wizard/reset."""

from __future__ import annotations

import json
import zipfile
from collections.abc import Callable
from datetime import UTC, datetime
from typing import Any, Literal

from fastapi import HTTPException, Request

from floorplan_engine.epd.artifact import FORMAT_VERSION, MANIFEST
from floorplan_engine.model.intake import AnswerNote, Stage
from floorplan_engine.pipeline import AnswerSaved
from floorplan_engine.service.db import access as acc
from floorplan_engine.service.db.models import Project
from floorplan_engine.service.db.setup_talk import TalkError, TalkLine, parse_talk
from floorplan_engine.validation.answers_file import with_pending_text


def check_manifest(zf: zipfile.ZipFile) -> dict[str, Any]:
    """The .epd manifest, if this server understands its format version (409 otherwise)."""
    data: dict[str, Any] = json.loads(zf.read(MANIFEST))
    if data.get("version") != FORMAT_VERSION:
        raise HTTPException(
            409, f"версия .epd {data.get('version')}, поддерживается {FORMAT_VERSION}"
        )
    return data


def refused_answer(saved: AnswerSaved) -> HTTPException:
    """422 of a refused answer: errors by field and the answers in the way of them, for the
    question card."""
    return HTTPException(
        422,
        {
            "issues": [
                {"file": i.file, "path": i.path, "message": i.message} for i in saved.issues
            ],
            "blocked_by": [{"id": q.id, "text": q.text} for q in saved.blocked_by],
        },
    )


def permitted(request: Request, action: acc.Action) -> bool:
    """The caller's right in the project of the request, as Auth.check decided it: the role
    (request.state.role) minus what the project's workspace withholds (request.state.withheld,
    acc.withheld) — the card's `can` and the routes agree with the guard."""
    role = getattr(request.state, "role", None)
    return acc.can(role, action) and action not in getattr(request.state, "withheld", ())


def answer_note(who: acc.Principal | None) -> AnswerNote:
    """Who answered and when, for the log of answers.yaml: a user by name, a client code by its
    label ("код: Иван"); a guest has no name."""
    user = who.user if who is not None else None
    by = (user.name or user.email) if user is not None else None
    if who is not None and who.by_code:
        by = f"код: {who.code_label}" if who.code_label else "код доступа"
    return AnswerNote(at=datetime.now(UTC).isoformat(timespec="seconds"), by=by)


Outcome = Literal["resolve", "return"]
OUTCOMES: dict[str, Outcome] = {"resolve": "resolve", "return": "return"}


Side = Literal["studio", "client", "installer"]


def side_of(role: str | None) -> Side:
    """Whose questions a project role sees and answers: the client side only the client ones
    (decision 2026-11-11), the installer only theirs (decision 2026-11-28), the rest — all, as
    the studio. Login off (no role) — the studio."""
    if role in acc.CLIENT_SIDE:
        return "client"
    if role in acc.INSTALLER_SIDE:
        return "installer"
    return "studio"


def request_side(request: Request) -> Side:
    return side_of(getattr(request.state, "role", None))


def chat_side(role: str | None, project: Project | None) -> Side:
    """Whose side a person is on in the chat, the threads and the notes: as side_of, but the owner
    of a «Мой ремонт» project is the client (acc.personal_owner)."""
    return "client" if acc.personal_owner(role, project) else side_of(role)


def client_side(request: Request) -> bool:
    """The caller is the client side: sees and answers only the client questions (decision
    2026-11-11). Login off (no role) — the studio."""
    return request_side(request) == "client"


def installer_side(request: Request) -> bool:
    """The caller is the installer: sees and answers only the installer questions."""
    return request_side(request) == "installer"


def sees(side: Side, audience: str | None, stage: str | None) -> bool:
    """A question this side sees: the studio all; the client those asked of them and the panel
    settings (pipeline.for_client), the installer those asked of them (pipeline.for_installer).
    An older build has no audience — its questions are the studio's."""
    if side == "client":
        return audience == "client" or stage == Stage.PANEL.value
    if side == "installer":
        return audience == "installer"
    return True


def shown(
    report: dict[str, Any] | None, answers: dict[str, Any], side: Side
) -> tuple[dict[str, Any] | None, dict[str, Any]]:
    """The report and the answers as the caller sees them: question states after text answers
    saved since the build; the client and installer sides get only their questions and their
    answers."""
    report = with_pending_text(report, answers)
    if report is None or side == "studio":
        return report, answers
    questions = [
        q for q in report.get("questions", []) if sees(side, q.get("audience"), q.get("stage"))
    ]
    ids = {q.get("id") for q in questions}
    return {**report, "questions": questions}, {k: v for k, v in answers.items() if k in ids}


def question_counts(questions: list[dict[str, Any]]) -> dict[str, int]:
    """Cards of the project list: questions without an answer (sent back ones too) and answers
    waiting for the developer."""
    return {
        "open_questions": sum(1 for q in questions if q.get("state") in ("open", "returned")),
        "waiting_answers": sum(1 for q in questions if q.get("state") == "text"),
    }


def review_body(data: dict[str, Any]) -> tuple[str, Outcome, str | None]:
    """{id, outcome: resolve | return, comment?} of POST /answers/review."""
    qid, comment = data.get("id"), data.get("comment")
    outcome = OUTCOMES.get(str(data.get("outcome")))
    if not isinstance(qid, str) or not qid:
        raise HTTPException(422, "id: нужен id вопроса")
    if outcome is None:
        raise HTTPException(422, "outcome: resolve или return")
    if comment is not None and not isinstance(comment, str):
        raise HTTPException(422, "comment: нужна строка")
    return qid, outcome, comment


def answer_body(data: dict[str, Any]) -> tuple[str, Any]:
    """{id, answer} of POST /answers; answer null removes it."""
    qid = data.get("id")
    if not isinstance(qid, str) or not qid:
        raise HTTPException(422, "id: нужен id вопроса")
    return qid, data.get("answer")


def reset_right(allowed: Callable[[acc.Action], bool]) -> None:
    """POST /wizard/reset drops both the variant and the panel answers: both rights are needed."""
    if not (allowed("choose_variant") and allowed("answer")):
        raise HTTPException(403, "нет права на это действие")


def wizard_body(
    data: dict[str, Any], allowed: Callable[[acc.Action], bool]
) -> tuple[dict[str, Any] | None, dict[str, Any]]:
    """{variant?, answers?} of POST /wizard. One call writes both, so each part needs its own
    right: a studio client answers, but does not choose the variant."""
    variant, answers = data.get("variant"), data.get("answers", {})
    if variant is not None and not isinstance(variant, dict):
        raise HTTPException(422, "variant: нужен объект")
    if not isinstance(answers, dict):
        raise HTTPException(422, "answers: нужен объект { id: ответ }")
    if (variant is not None and not allowed("choose_variant")) or (
        answers and not allowed("answer")
    ):
        raise HTTPException(403, "нет права на это действие")
    return variant, answers


def wizard_talk(
    data: dict[str, Any], allowed: Callable[[acc.Action], bool]
) -> list[TalkLine] | None:
    """`talk` of POST /wizard (decision 2026-12-22, db/setup_talk.py): the setup chat as the viewer
    rendered it; None — not sent. Kept by the one who sets the project up: either right of the
    wizard is enough."""
    raw = data.get("talk")
    if raw is None:
        return None
    try:
        lines = parse_talk(raw)
    except TalkError as exc:
        raise HTTPException(422, str(exc)) from exc
    if not (allowed("choose_variant") or allowed("answer")):
        raise HTTPException(403, "нет права на это действие")
    return lines
