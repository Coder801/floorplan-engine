"""A question thread as the caller sees it (api/viewer_threads.py, api/viewer_notes.py): who the
caller is and which threads they see and write in, whose turn it is in an open thread, the JSON of
a thread, its question and messages, and the text of a message from a request body.

The studio does not see the client's talk with the chat assistant (thread_message.studio_visible
false): not in a thread, not in the list, not in the counters; a thread with nothing it sees is
not there for it. The platform's people (superuser, support) see everything, the hidden messages
marked `studio_visible: false`.
"""

from __future__ import annotations

import uuid
from datetime import datetime
from typing import Any

from fastapi import HTTPException, Request
from sqlalchemy import select
from sqlalchemy.orm import Session

from floorplan_engine.pipeline import MAX_ANSWER_TEXT
from floorplan_engine.service import assistant_chat as ac
from floorplan_engine.service.api.auth import Auth
from floorplan_engine.service.api.viewer_common import (
    Side,
    answer_note,
    chat_side,
    request_side,
    sees,
)
from floorplan_engine.service.db import access as acc
from floorplan_engine.service.db import notes as nt
from floorplan_engine.service.db import threads as th
from floorplan_engine.service.db.models import (
    ModelVersion,
    Project,
    Question,
    QuestionRevision,
    QuestionThread,
    ThreadMessage,
)


def addressee(question: Question | None, thread: QuestionThread | None = None) -> Side:
    """Whose answer the thread waits for: the client or the installer if asked of them (a note or
    a general thread — if written by them), else the studio (a studio question, a panel setting, a
    studio note)."""
    if thread is not None and nt.is_free(thread):
        audience: str | None = thread.audience
    else:
        audience = question.audience if question is not None else "studio"
    if audience in ("client", "installer"):
        return "client" if audience == "client" else "installer"
    return "studio"


def waiting_for(
    thread: QuestionThread,
    question: Question | None,
    messages: list[ThreadMessage],
    project: Project | None = None,
) -> Side | None:
    """Who acts next in an open thread (not a state, a reading of its messages): none yet or the
    last from the studio — the addressee; the last from the addressee or a system note (a failed
    check) — the studio, to decide. The chat assistant's
    «Понял так… Верно?» or question — the addressee (ac.asks). The quote opening a
    follow-up thread waits for the addressee. A message whose author's role is not known (an
    answer from a file) counts as the addressee's. A studio question always waits for the
    studio; a thread under the check or over — for nobody. project — to tell the owner of
    «Мой ремонт», who writes as the client."""
    if thread.state != "open":
        return None
    to = addressee(question, thread)
    if to == "studio":
        return to
    last = messages[-1] if messages else None
    if last is not None and th.hidden(last) and ac.asks(last):
        return to  # the assistant asked the client
    seen = th.studio_messages(messages)
    if len(seen) < len(messages) and not seen:
        return None  # only the client's talk with the assistant: the studio owes nothing
    turn = _turn(to, seen, project)
    if turn == to and last is not None and th.hidden(last):
        return None  # the client went on talking to the assistant after the studio's answer
    return turn


def _turn(to: Side, messages: list[ThreadMessage], project: Project | None) -> Side:
    if not messages:
        return to
    last = messages[-1]
    if last.author == "system" and "quote" in last.meta:
        return to
    if last.author != "user":
        return to if ac.asks(last) else "studio"
    by = chat_side(last.role, project) if last.role else to
    return to if by == "studio" else "studio"


class Caller:
    """Who calls: their side, their user id or code label (to mark their own messages)."""

    def __init__(self, db: Session, auth: Auth, request: Request, project: Project) -> None:
        who = auth.principal(db, request)
        self.side = request_side(request)  # what they see
        self.role = str(getattr(request.state, "role", None) or "")
        # Whom they talk as: the owner of «Мой ремонт» sees all and writes as the client
        self.chat = chat_side(self.role or None, project)
        self.project = project
        self.user_id = who.user.id if who is not None and who.user is not None else None
        self.label = answer_note(who).by or ""
        self.code_id = who.code_id if who is not None and who.by_code else None
        # The client's talk with the assistant: the client side sees it, the platform's people
        # too; the studio does not
        self.sees_hidden = self.chat != "studio" or self.role in ("superuser", "support")

    def writer(self) -> th.Writer:
        return th.Writer("user", self.user_id, self.label, self.role, self.code_id)

    def wrote(self, message: ThreadMessage) -> bool:
        """The message is the caller's: the same user; in a code session — the same access code
        (meta `code`), or for a message from before the code was kept — the same label."""
        if message.author != "user":
            return False
        if self.user_id is not None:
            return message.user_id == self.user_id
        if message.user_id is not None:
            return False
        code = message.meta.get(th.CODE_META) if isinstance(message.meta, dict) else None
        if code is not None:
            return self.code_id is not None and code == str(self.code_id)
        return bool(self.label) and message.author_label == self.label

    def shown(self, messages: list[ThreadMessage]) -> list[ThreadMessage]:
        """The messages the caller sees (the studio — not the client's talk with the assistant)."""
        return messages if self.sees_hidden else th.studio_messages(messages)

    def sees_messages(self, messages: list[ThreadMessage]) -> bool:
        """A thread with messages, none of which the caller sees, is not there for them."""
        return not messages or bool(self.shown(messages))

    def sees(self, question: Question | None, thread: QuestionThread | None = None) -> bool:
        """A note or a general thread — by the side of its author; a question thread — by its
        question."""
        if thread is not None and nt.is_free(thread):
            return self.side == "studio" or self.side == thread.audience
        if question is None:
            return self.side == "studio"
        return sees(self.side, question.audience, question.stage)

    def awaited(
        self,
        thread: QuestionThread,
        question: Question | None,
        messages: list[ThreadMessage],
        waits: Side | None,
    ) -> bool:
        """The thread waits for the caller. The owner of «Мой ремонт» is also asked the studio's
        questions (there is no studio to know), until they have answered; not the code-built ones
        (the panel, the heating): those are set in the wizard."""
        asked = (question is None or question.source != "code") and (
            addressee(question, thread) == "studio"
        )
        if waits == "studio" and self.side != self.chat and asked:
            return _turn("client", messages, self.project) == "client"
        return waits is not None and waits == self.chat

    def may_write(self, thread: QuestionThread) -> bool:
        """The right to write in the thread: `note` in a note or a general thread, `answer` in a
        question thread."""
        return acc.can(self.role or None, "note" if nt.is_free(thread) else "answer")


def _time(t: datetime | None) -> str | None:
    return t.isoformat() if t is not None else None


def latest_wording(db: Session, question: Question) -> QuestionRevision | None:
    """The newest wording of a question."""
    return db.scalar(
        select(QuestionRevision)
        .where(QuestionRevision.question_id == question.id)
        .order_by(QuestionRevision.number.desc())
        .limit(1)
    )


def question_json(question: Question, wording: QuestionRevision | None) -> dict[str, Any]:
    """The question of a thread: its definition and latest wording; in_intake — it is in
    intake.yaml now (not removed, not superseded, not a code question)."""
    return {
        "id": question.qid,
        "text": wording.text if wording is not None else "",
        "stage": question.stage,
        "audience": question.audience,
        "kind": question.kind,
        "severity": wording.severity if wording is not None else None,
        "assumption": wording.assumption if wording is not None else None,
        "target": question.target,
        # The element of the drawing it is about (point:<id> | wall:<room>.<wall>), None — none
        "object": question.object,
        "unit": question.unit,
        "options": question.options,
        "option_labels": question.option_labels,
        "source": question.source,
        "in_intake": question.position is not None and wording is not None,
    }


def message_json(
    message: ThreadMessage, caller: Caller, accepted: uuid.UUID | None
) -> dict[str, Any]:
    return {
        "id": str(message.id),
        "author": message.author,
        "author_label": message.author_label,
        "role": message.role,
        "text": message.text,
        "meta": message.meta,
        "created_at": _time(message.created_at),
        "mine": caller.wrote(message),
        "accepted": message.id == accepted,
        # false — the client's talk with the assistant, the studio does not see it
        "studio_visible": not th.hidden(message),
    }


def thread_json(
    db: Session,
    thread: QuestionThread,
    question: Question | None,
    wording: QuestionRevision | None,
    caller: Caller,
    last: int | None = None,
    drawn: nt.Drawn | None = None,
) -> dict[str, Any]:
    """A thread as the caller sees it; last — only so many latest messages (the list); drawn —
    the elements of the latest build (a note's anchor.present; None — no build with sheets). The
    studio gets only the messages it sees (Caller.shown), and the turn by them."""
    messages = caller.shown(th.messages(db, thread))
    shown = messages[-last:] if last is not None else messages
    waits = waiting_for(thread, question, messages, caller.project)
    return {
        "id": str(thread.id),
        "kind": thread.kind,
        "state": thread.state,
        "question": question_json(question, wording) if question is not None else None,
        # A note: its number, the side of its author, the anchor and the version it was left on
        "number": thread.number,
        "audience": thread.audience,
        "anchor": _anchor_json(thread, drawn) if nt.is_note(thread) else None,
        # The caller started the thread: wrote its first message (a note — its author)
        "mine": bool(messages) and caller.wrote(messages[0]),
        "model_version": _version(db, thread.model_version_id),
        "created_at": _time(thread.created_at),
        "closed_at": _time(thread.closed_at),
        "previous_thread_id": _str(thread.previous_thread_id),
        "chain": len(th.chain(db, thread)),  # «3-й тред по вопросу»
        "accepted_message_id": _str(thread.accepted_message_id),
        "result_version": _version(db, thread.result_version_id),
        "messages_count": len(messages),
        "messages": [message_json(m, caller, thread.accepted_message_id) for m in shown],
        "waiting_for": waits,
        "waiting_for_you": caller.awaited(thread, question, messages, waits),
        # The chat assistant is answering a message of the thread («печатает…»)
        "assistant": {"thinking": ac.thinking(messages)} if ac.listens(thread) else None,
    }


def _anchor_json(thread: QuestionThread, drawn: nt.Drawn | None) -> dict[str, Any]:
    """A note's place on the drawing; present — the element is on the drawing of the latest build
    (gone — a grey pin)."""
    return {
        "key": thread.anchor_key,
        "sheet": thread.anchor_sheet,
        "at": thread.anchor_at,
        "present": drawn is not None and thread.anchor_key in drawn.elements,
    }


def _version(db: Session, version_id: uuid.UUID | None) -> int | None:
    """The number of a model version by its id, None — no version."""
    version = db.get(ModelVersion, version_id) if version_id is not None else None
    return version.version if version is not None else None


def _str(value: uuid.UUID | None) -> str | None:
    return str(value) if value is not None else None


def parse_uuid(value: Any) -> uuid.UUID | None:
    try:
        return uuid.UUID(str(value))
    except ValueError:
        return None


def body_text(value: Any, field: str, required: bool) -> str:
    """A message or comment from the body: a string, not empty if required, not too long."""
    if value is None and not required:
        return ""
    if not isinstance(value, str):
        raise HTTPException(422, f"{field}: нужна строка")
    text = value.strip()
    if required and not text:
        raise HTTPException(422, f"{field}: пустое сообщение")
    if len(text) > MAX_ANSWER_TEXT:
        raise HTTPException(422, f"{field}: длиннее {MAX_ANSWER_TEXT} символов")
    return text
