"""Question threads in the database viewer (docs/question-threads.md, step 3; docs/service-api.md,
«Треды вопросов»): the threads the caller's side sees, a thread with its chain, a message, the
studio accepting a message as the answer and closing a thread. The rules of the states are in
db/threads.py; here — who sees and writes what, and the HTTP errors: a thread of another project
or of another side is 404, a state that does not allow the action is 409 (ThreadError), the right
(`answer`, `review`) is checked by auth.check (403).

Who sees (request.state.role → viewer_common.side_of): the client side (client, client_code, viewer)
the threads of the client questions and the panel settings, the installer those of the installer
questions, the studio (owner, designer, superuser; support and a guest read only) all of them.

After an accepted message the thread is `checking`; the check itself (step 2: the AI) is a
callable given to create_viewer (check_thread), run after the response. The default leaves the
thread in `checking`.

Notes on sheets (docs/notes-mode.md) are threads too (kind note, db/notes.py): listed with
`?kind=note`, with their anchor and number; a side sees the notes of its own authors, the studio
all of them; a message to a note needs the right `note` instead of `answer`. Putting a pin and
the redraw are api/viewer_notes.py.

A general thread (kind general, decision 2026-12-15; db/notes.write_general) is a message to the
studio with neither a question nor an anchor: POST /threads with {text} (right `note`) writes into
the caller's open general thread or starts one; listed with `?kind=general`; seen, written,
accepted and closed as a note (the side of its author, the right `note`).

The chat assistant (docs/ai-agents.md, agent 1; service/assistant_chat.py), when given: a client's
message in their general thread is marked pending and queued after the response; the thread has
`assistant.thinking` meanwhile. POST …/request/confirm with {message_id} — the client's «Да» to
the assistant's latest proposed request. A thread the assistant is still answering cannot be
accepted (409).

The folder viewer (viewer.py without the database) has no threads.
"""

from __future__ import annotations

import uuid
from collections.abc import Callable
from datetime import datetime
from typing import Annotated, Any

from fastapi import BackgroundTasks, Body, FastAPI, HTTPException, Request, Response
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
from floorplan_engine.service.db import assistant_limits as al
from floorplan_engine.service.db import notes as nt
from floorplan_engine.service.db import questions as qs
from floorplan_engine.service.db import repositories as repo
from floorplan_engine.service.db import threads as th
from floorplan_engine.service.db.models import (
    ModelVersion,
    Project,
    Question,
    QuestionRevision,
    QuestionThread,
    ThreadMessage,
)

# The elements of the latest build's .epd of a project (viewer_notes.NoteIndex), None — no build
# with sheets: a note's anchor.present
DrawnOf = Callable[[Session, uuid.UUID], nt.Drawn | None]
# The check of an accepted answer (step 2): (project id, thread id), run after the 202 response;
# it moves the thread on itself (threads.resolve, reopen, follow_up) in its own session
ThreadCheck = Callable[[uuid.UUID, uuid.UUID], None]
# The AI check backend of accepted answers: claude-code (subscription) | api (key); unset — off
ANSWER_CHECK_ENV = "SHTROBA_ANSWER_CHECK"
LAST_MESSAGES = 3  # messages of a thread in the list
KINDS = ("question", nt.KIND, nt.GENERAL)  # GET /threads?kind=…
# Why a thread takes no messages: only an open one is written to (decision 2026-11-28)
READ_ONLY = {
    "checking": "на проверке",
    "applied": "правка ждёт перерисовки",
    "resolved": "решён",
    "superseded": "заменён новым тредом",
    "closed": "закрыт",
}


def no_check(project_id: uuid.UUID, thread_id: uuid.UUID) -> None:
    """No check is wired: the accepted thread stays `checking`."""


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
    """Who acts next in an open thread (not a state, a reading of its messages; decision
    2026-11-28): none yet or the last from the studio — the addressee; the last from the
    addressee or a system note (a failed check) — the studio, to decide. The chat assistant's
    «Понял так… Верно?» or question — the addressee (ac.asks). The quote opening a
    follow-up thread waits for the addressee. A message whose author's role is not known (an
    answer from a file) counts as the addressee's. A studio question always waits for the
    studio; a thread under the check or over — for nobody. project — to tell the owner of
    «Мой ремонт», who writes as the client."""
    if thread.state != "open":
        return None
    to = addressee(question, thread)
    return to if to == "studio" else _turn(to, messages, project)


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


def _wording(db: Session, question: Question) -> QuestionRevision | None:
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
    the elements of the latest build (a note's anchor.present; None — no build with sheets)."""
    messages = th.messages(db, thread)
    shown = messages[-last:] if last is not None else messages
    waits = waiting_for(thread, question, messages, caller.project)
    result = (
        db.get(ModelVersion, thread.result_version_id)
        if thread.result_version_id is not None
        else None
    )
    born = (
        db.get(ModelVersion, thread.model_version_id)
        if thread.model_version_id is not None
        else None
    )
    note = nt.is_note(thread)
    anchor: dict[str, Any] | None = None
    if note:
        anchor = {
            "key": thread.anchor_key,
            "sheet": thread.anchor_sheet,
            "at": thread.anchor_at,
            # The element is on the drawing of the latest build (gone — a grey pin)
            "present": drawn is not None and thread.anchor_key in drawn.elements,
        }
    return {
        "id": str(thread.id),
        "kind": thread.kind,
        "state": thread.state,
        "question": question_json(question, wording) if question is not None else None,
        # A note: its number, the side of its author, the anchor and the version it was left on
        "number": thread.number,
        "audience": thread.audience,
        "anchor": anchor,
        # The caller started the thread: wrote its first message (a note — its author)
        "mine": bool(messages) and caller.wrote(messages[0]),
        "model_version": born.version if born is not None else None,
        "created_at": _time(thread.created_at),
        "closed_at": _time(thread.closed_at),
        "previous_thread_id": str(thread.previous_thread_id)
        if thread.previous_thread_id is not None
        else None,
        "chain": len(th.chain(db, thread)),  # «3-й тред по вопросу»
        "accepted_message_id": str(thread.accepted_message_id)
        if thread.accepted_message_id is not None
        else None,
        "result_version": result.version if result is not None else None,
        "messages_count": len(messages),
        "messages": [message_json(m, caller, thread.accepted_message_id) for m in shown],
        "waiting_for": waits,
        "waiting_for_you": caller.awaited(thread, question, messages, waits),
        # The chat assistant is answering a message of the thread («печатает…»)
        "assistant": {"thinking": ac.thinking(messages)} if ac.listens(thread) else None,
    }


def _uuid(value: Any) -> uuid.UUID | None:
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


def install_thread_routes(
    app: FastAPI,
    auth: Auth,
    project_of: Callable[[Session, Request, str], Project],
    check_thread: ThreadCheck | None = no_check,
    drawn_of: DrawnOf | None = None,
    assistant: ac.AssistantReplies | None = None,
) -> None:
    """GET /threads, GET /threads/{id}, POST …/messages, …/accept, …/close. check_thread None —
    the AI check is off (no SHTROBA_ANSWER_CHECK): accept answers 503 instead of leaving the
    thread `checking` forever. drawn_of — the elements of the latest build, for the notes'
    anchor.present (None — always false). assistant — the chat assistant's queue (None — off:
    the client's messages wait for the studio as before)."""

    def heard(db: Session, thread: QuestionThread, caller: Caller) -> uuid.UUID | None:
        """Mark the caller's newest message for the assistant: the thread's id to queue after the
        commit, or None — the assistant is off or does not listen here."""
        if assistant is None or caller.chat != ac.LISTENS_TO or not ac.listens(thread):
            return None
        messages = th.messages(db, thread)
        newest = messages[-1]
        if not db.get_one(Project, thread.project_id).assistant_on:
            # Not switched on by the admin: the studio answers, and an old «Верно?» is over
            ac.answered(messages, newest.created_at)
            return None
        ac.mark_pending(newest)
        db.flush()
        return thread.id

    def tell_operator(
        project: Project,
        thread: QuestionThread,
        question: Question | None,
        caller: Caller,
        text: str,
        background: BackgroundTasks,
    ) -> None:
        """The person of a «Мой ремонт» project wrote in a question or the chat: a notice to the
        operator, who accepts it (api/notify.py)."""
        if (
            project.studio.kind != "personal"
            or nt.is_note(thread)
            or caller.role in ("superuser", "support")
        ):
            return
        qid = question.qid if question is not None else None
        notice = auth.notifier.thread_message(project, qid, caller.label, text)
        background.add_task(auth.notifier.operator, notice)

    def drawn(db: Session, thread: QuestionThread) -> nt.Drawn | None:
        if drawn_of is None or not nt.is_note(thread):
            return None
        return drawn_of(db, thread.project_id)

    def thread_of(
        db: Session, project: Project, caller: Caller, thread_id: str, lock: bool = False
    ) -> tuple[QuestionThread, Question | None]:
        """The thread of the address: of this project and seen by the caller, else 404."""
        tid = _uuid(thread_id)
        thread = db.get(QuestionThread, tid, with_for_update=lock) if tid is not None else None
        question = (
            db.get(Question, thread.question_id)
            if thread is not None and thread.question_id is not None
            else None
        )
        if thread is None or thread.project_id != project.id or not caller.sees(question, thread):
            raise HTTPException(404, f"треда {thread_id} нет")
        return thread, question

    def one(
        db: Session, thread: QuestionThread, question: Question | None, caller: Caller
    ) -> dict[str, Any]:
        wording = _wording(db, question) if question is not None else None
        return thread_json(db, thread, question, wording, caller, drawn=drawn(db, thread))

    @app.get("/api/projects/{key}/threads")
    def threads(request: Request, key: str, kind: str = "question") -> dict[str, Any]:
        """The threads of the project the caller's side sees, oldest first, with their last
        messages; kind — question threads (by default), notes (`note`, by number) or general
        threads (`general`); waiting_for_you — how many wait for the caller."""
        if kind not in KINDS:
            raise HTTPException(422, f"kind: {' | '.join(KINDS)}, а не {kind}")
        with auth.db() as db:
            project = project_of(db, request, key)
            caller = Caller(db, auth, request, project)
            current = {c.row.id: c for c in qs.current(db, project.id).values()}
            order = (
                (QuestionThread.number,)
                if kind == nt.KIND
                else (QuestionThread.created_at, QuestionThread.id)
            )  # notes by number; question and general threads oldest first
            rows = db.scalars(
                select(QuestionThread)
                .where(QuestionThread.project_id == project.id, QuestionThread.kind == kind)
                .order_by(*order)
            ).all()
            elements = drawn_of(db, project.id) if drawn_of and kind == nt.KIND else None
            out = []
            for t in rows:
                c = current.get(t.question_id) if t.question_id is not None else None
                question = c.row if c is not None else None
                if caller.sees(question, t):
                    wording = c.wording if c is not None else None
                    out.append(
                        thread_json(db, t, question, wording, caller, LAST_MESSAGES, elements)
                    )
            body = {"threads": out, "waiting_for_you": sum(t["waiting_for_you"] for t in out)}
            if kind == nt.GENERAL and caller.chat == "studio" and assistant is not None:
                body["assistant"] = al.project_view(db, project)
            if kind == nt.GENERAL and caller.chat == ac.LISTENS_TO:
                # Who answers in the chat, for its heading; the spend is the studio's
                body["assistant"] = {"on": assistant is not None and project.assistant_on}
            return body

    @app.post("/api/projects/{key}/threads", status_code=201)
    def general(
        request: Request,
        key: str,
        data: Annotated[dict[str, Any], Body()],
        response: Response,
        background: BackgroundTasks,
    ) -> dict[str, Any]:
        """{text} — a message to the studio without a question or a place on the drawing (right
        `note`): into the caller's open general thread (200), or a new one (201) when they have
        none live. Their general thread under the check takes no messages — 409."""
        text = body_text(data.get("text"), "text", required=True)
        with auth.db() as db:
            project = project_of(db, request, key)
            caller = Caller(db, auth, request, project)
            if not acc.can(caller.role or None, "note"):
                raise HTTPException(403, "нет прав писать студии")
            version = repo.latest_model(db, project.id)
            try:
                t, created = nt.write_general(
                    db, project, caller.writer(), text, version.id if version else None
                )
            except th.ThreadError as exc:
                raise HTTPException(409, str(exc)) from exc
            if not created:
                response.status_code = 200
            tell_operator(project, t, None, caller, text, background)
            queued = heard(db, t, caller)
            body = one(db, t, None, caller)
        if queued is not None and assistant is not None:
            background.add_task(assistant.submit, queued)  # after the commit
        return body

    @app.get("/api/projects/{key}/threads/{thread_id}")
    def thread(request: Request, key: str, thread_id: str) -> dict[str, Any]:
        """A thread with all its messages and the chain before it (newest first): the unresolved
        threads of the same question, as far as the caller sees them."""
        with auth.db() as db:
            project = project_of(db, request, key)
            caller = Caller(db, auth, request, project)
            t, question = thread_of(db, project, caller, thread_id)
            previous = []
            for p in th.chain(db, t)[1:]:
                q = db.get(Question, p.question_id) if p.question_id is not None else None
                if caller.sees(q, p):
                    previous.append(one(db, p, q, caller))
            return {**one(db, t, question, caller), "previous": previous}

    @app.post("/api/projects/{key}/threads/{thread_id}/messages", status_code=201)
    def message(
        request: Request,
        key: str,
        thread_id: str,
        data: Annotated[dict[str, Any], Body()],
        background: BackgroundTasks,
    ) -> dict[str, Any]:
        """{text} — a message of the caller (right `answer`; in a note — `note`), only to an open
        thread: a thread on check or over (resolved, superseded, closed; a note applied) is
        read-only (decision 2026-11-28). The person of a «Мой ремонт» project writing in a
        question thread or the chat — a notice to the operator, who accepts it
        (api/notify.py)."""
        text = body_text(data.get("text"), "text", required=True)
        with auth.db() as db:
            project = project_of(db, request, key)
            caller = Caller(db, auth, request, project)
            t, question = thread_of(db, project, caller, thread_id, lock=True)
            if not caller.may_write(t):
                raise HTTPException(403, "нет прав писать в этот тред")
            if t.state != "open":
                raise HTTPException(409, f"тред {READ_ONLY[t.state]}: писать в него нельзя")
            th.add_message(db, t, caller.writer(), text)
            queued = heard(db, t, caller)
            tell_operator(project, t, question, caller, text, background)
            body = one(db, t, question, caller)
        if queued is not None and assistant is not None:
            background.add_task(assistant.submit, queued)  # after the commit
        return body

    @app.post("/api/projects/{key}/threads/{thread_id}/request/confirm")
    def confirm_request(
        request: Request, key: str, thread_id: str, data: Annotated[dict[str, Any], Body()]
    ) -> dict[str, Any]:
        """{message_id} — the client's «Да» to the assistant's latest proposed request (the
        thread's author side, right `note`). Not the latest request, not proposed, a thread that
        is not open or the assistant still answering — 409."""
        mid = _uuid(data.get("message_id"))
        if mid is None:
            raise HTTPException(422, "message_id: нужен id сообщения")
        with auth.db() as db:
            project = project_of(db, request, key)
            caller = Caller(db, auth, request, project)
            t, question = thread_of(db, project, caller, thread_id, lock=True)
            if not ac.listens(t) or caller.chat != ac.LISTENS_TO or not caller.may_write(t):
                raise HTTPException(403, "подтверждает заявку заказчик в своём треде")
            try:
                ac.confirm(db, t, mid, caller.writer())
            except th.ThreadError as exc:
                raise HTTPException(409, str(exc)) from exc
            return one(db, t, question, caller)

    @app.post("/api/projects/{key}/threads/{thread_id}/accept", status_code=202)
    def accept(
        request: Request,
        key: str,
        thread_id: str,
        data: Annotated[dict[str, Any], Body()],
        background: BackgroundTasks,
    ) -> dict[str, Any]:
        """{message_id} — the studio accepts a message as the answer (right `review`): the thread
        is `checking`, the check (check_thread) runs after the response."""
        if check_thread is None:
            raise HTTPException(503, f"проверка ответов ИИ выключена: нет {ANSWER_CHECK_ENV}")
        mid = _uuid(data.get("message_id"))
        if mid is None:
            raise HTTPException(422, "message_id: нужен id сообщения")
        with auth.db() as db:
            project = project_of(db, request, key)
            caller = Caller(db, auth, request, project)
            t, question = thread_of(db, project, caller, thread_id, lock=True)
            m = db.get(ThreadMessage, mid)
            if m is None:
                raise HTTPException(404, f"сообщения {mid} нет")
            if ac.listens(t) and ac.thinking(th.messages(db, t)):
                raise HTTPException(409, "ассистент ещё отвечает заказчику: дождитесь ответа")
            try:
                th.accept(db, t, m)
            except th.ThreadError as exc:
                raise HTTPException(409, str(exc)) from exc
            body = one(db, t, question, caller)
            ids = (project.id, t.id)
        background.add_task(check_thread, *ids)  # after the commit: the check sees `checking`
        return body

    @app.post("/api/projects/{key}/threads/{thread_id}/close")
    def close(
        request: Request,
        key: str,
        thread_id: str,
        data: Annotated[dict[str, Any] | None, Body()] = None,
    ) -> dict[str, Any]:
        """{comment?} — the studio closes an open thread by hand (right `review`): solved by
        editing the sources or no longer relevant; the comment is its last message."""
        comment = body_text((data or {}).get("comment"), "comment", required=False)
        with auth.db() as db:
            project = project_of(db, request, key)
            caller = Caller(db, auth, request, project)
            t, question = thread_of(db, project, caller, thread_id, lock=True)
            try:
                th.close(db, t, caller.writer(), comment)
            except th.ThreadError as exc:
                raise HTTPException(409, str(exc)) from exc
            return one(db, t, question, caller)
