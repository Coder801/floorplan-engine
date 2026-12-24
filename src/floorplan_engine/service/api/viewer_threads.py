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

A general thread (kind general; db/notes.write_general) is a message to the
studio with neither a question nor an anchor: POST /threads with {text} (right `note`) writes into
the caller's open general thread or starts one; listed with `?kind=general`; seen, written,
accepted and closed as a note (the side of its author, the right `note`).

The chat assistant (docs/ai-agents.md, agent 1; service/assistant_chat.py), when given: a client's
message in their general thread is marked pending and queued after the response; the thread has
`assistant.thinking` meanwhile. POST …/request/confirm with {message_id} — the client's «Да» to
the assistant's latest proposed request. A thread the assistant is still answering cannot be
accepted (409). A message to a general thread may name the object the client selected on a sheet
({text, about: "point:s1"}): the assistant answers a plain question about it by the code
(analysis/quick_replies.py).

The studio sees only what the client sent it (docs/assistant-conversation.md): with the assistant
on, the client's messages in their general thread and the assistant's replies are hidden from it
(studio_visible false, viewer_thread_view.Caller.shown), and the operator of «Мой ремонт» is told
only of what the studio sees. A reply may offer a question to the studio (meta.forward):
POST …/messages/{message_id}/forward with {text?} sends it (the client's edit, or the offer's
text) as the client's message the studio sees; …/forward/dismiss declines it.

The folder viewer (viewer.py without the database) has no threads.
"""

from __future__ import annotations

import uuid
from collections.abc import Callable, Iterator, Sequence
from contextlib import contextmanager
from typing import Annotated, Any

from fastapi import BackgroundTasks, Body, FastAPI, HTTPException, Request, Response
from sqlalchemy import select
from sqlalchemy.orm import Session

from floorplan_engine.service import assistant_chat as ac
from floorplan_engine.service.api.auth import Auth
from floorplan_engine.service.api.viewer_thread_view import (
    Caller,
    body_text,
    latest_wording,
    parse_uuid,
    thread_json,
)
from floorplan_engine.service.db import access as acc
from floorplan_engine.service.db import assistant_limits as al
from floorplan_engine.service.db import notes as nt
from floorplan_engine.service.db import questions as qs
from floorplan_engine.service.db import repositories as repo
from floorplan_engine.service.db import threads as th
from floorplan_engine.service.db.models import (
    Project,
    Question,
    QuestionThread,
    ThreadMessage,
)

# Caller, body_text and thread_json are imported from here by api/viewer_notes.py
__all__ = [
    "ANSWER_CHECK_ENV",
    "Caller",
    "DrawnOf",
    "ThreadCheck",
    "body_text",
    "install_thread_routes",
    "no_check",
    "thread_json",
]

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
# Why a thread takes no messages: only an open one is written to
READ_ONLY = {
    "checking": "на проверке",
    "applied": "правка ждёт перерисовки",
    "resolved": "решён",
    "superseded": "заменён новым тредом",
    "closed": "закрыт",
}


def no_check(project_id: uuid.UUID, thread_id: uuid.UUID) -> None:
    """No check is wired: the accepted thread stays `checking`."""


@contextmanager
def conflict() -> Iterator[None]:
    """A state of the thread that does not allow the action (threads.ThreadError) — 409."""
    try:
        yield
    except th.ThreadError as exc:
        raise HTTPException(409, str(exc)) from exc


def message_id(data: dict[str, Any]) -> uuid.UUID:
    """{message_id} of the body, 422 if it is not an id."""
    mid = parse_uuid(data.get("message_id"))
    if mid is None:
        raise HTTPException(422, "message_id: нужен id сообщения")
    return mid


def about_meta(data: dict[str, Any]) -> dict[str, Any]:
    """{about} of a message: the key of the object selected on a sheet (`point:<id>`,
    `wire:<id>`, `box:<id>`, `wall:<room>.<wall>`…), into the message's meta; none — {}."""
    raw = data.get("about")
    if raw is None or raw == "":
        return {}
    if not isinstance(raw, str) or len(raw) > nt.KEY_MAX or not raw.partition(":")[2]:
        raise HTTPException(422, "about: нужен ключ объекта на листе (point:<id>, wire:<id>…)")
    return {ac.ABOUT: raw}


def project_threads(db: Session, project_id: uuid.UUID, kind: str) -> Sequence[QuestionThread]:
    """The threads of a kind in the project: notes by number; question and general threads
    oldest first."""
    order = (
        (QuestionThread.number,)
        if kind == nt.KIND
        else (QuestionThread.created_at, QuestionThread.id)
    )
    return db.scalars(
        select(QuestionThread)
        .where(QuestionThread.project_id == project_id, QuestionThread.kind == kind)
        .order_by(*order)
    ).all()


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

    def told(
        project: Project,
        thread: QuestionThread,
        question: Question | None,
        caller: Caller,
        text: str,
        background: BackgroundTasks,
        queued: uuid.UUID | None,
    ) -> None:
        """The operator hears of a message the studio sees: not one the assistant is answering."""
        if queued is None:
            tell_operator(project, thread, question, caller, text, background)

    def drawn(db: Session, thread: QuestionThread) -> nt.Drawn | None:
        if drawn_of is None or not nt.is_note(thread):
            return None
        return drawn_of(db, thread.project_id)

    def thread_of(
        db: Session, project: Project, caller: Caller, thread_id: str, lock: bool = False
    ) -> tuple[QuestionThread, Question | None]:
        """The thread of the address: of this project and seen by the caller, else 404."""
        tid = parse_uuid(thread_id)
        thread = db.get(QuestionThread, tid, with_for_update=lock) if tid is not None else None
        question = (
            db.get(Question, thread.question_id)
            if thread is not None and thread.question_id is not None
            else None
        )
        if (
            thread is None
            or thread.project_id != project.id
            or not caller.sees(question, thread)
            or not caller.sees_messages(th.messages(db, thread))
        ):
            raise HTTPException(404, f"треда {thread_id} нет")
        return thread, question

    def own_chat(
        db: Session, request: Request, key: str, thread_id: str
    ) -> tuple[QuestionThread, Question | None, Caller, Project]:
        """The client's own general thread with the assistant, locked; else 403 (404 — not
        seen)."""
        project, caller = entered(db, request, key)
        t, question = thread_of(db, project, caller, thread_id, lock=True)
        if not ac.listens(t) or caller.chat != ac.LISTENS_TO or not caller.may_write(t):
            raise HTTPException(403, "это делает заказчик в своём треде")
        return t, question, caller, project

    def one(
        db: Session, thread: QuestionThread, question: Question | None, caller: Caller
    ) -> dict[str, Any]:
        wording = latest_wording(db, question) if question is not None else None
        return thread_json(db, thread, question, wording, caller, drawn=drawn(db, thread))

    def entered(db: Session, request: Request, key: str) -> tuple[Project, Caller]:
        """The project of the address (project_of) and who calls."""
        project = project_of(db, request, key)
        return project, Caller(db, auth, request, project)

    def submit(background: BackgroundTasks, queued: uuid.UUID | None) -> None:
        """Queue the thread heard() marked for the assistant, after the commit."""
        if queued is not None and assistant is not None:
            background.add_task(assistant.submit, queued)

    @app.get("/api/projects/{key}/threads")
    def threads(request: Request, key: str, kind: str = "question") -> dict[str, Any]:
        """The threads of the project the caller's side sees, oldest first, with their last
        messages; kind — question threads (by default), notes (`note`, by number) or general
        threads (`general`); waiting_for_you — how many wait for the caller."""
        if kind not in KINDS:
            raise HTTPException(422, f"kind: {' | '.join(KINDS)}, а не {kind}")
        with auth.db() as db:
            project, caller = entered(db, request, key)
            current = {c.row.id: c for c in qs.current(db, project.id).values()}
            rows = project_threads(db, project.id, kind)
            elements = drawn_of(db, project.id) if drawn_of and kind == nt.KIND else None
            out = []
            for t in rows:
                c = current.get(t.question_id) if t.question_id is not None else None
                question = c.row if c is not None else None
                if caller.sees(question, t) and caller.sees_messages(th.messages(db, t)):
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
        """{text, about?} — a message to the studio without a question or a place on the drawing
        (right `note`): into the caller's open general thread (200), or a new one (201) when they
        have none live; about — the object selected on a sheet (about_meta). Their general thread
        under the check takes no messages — 409."""
        text = body_text(data.get("text"), "text", required=True)
        about = about_meta(data)
        with auth.db() as db:
            project, caller = entered(db, request, key)
            if not acc.can(caller.role or None, "note"):
                raise HTTPException(403, "нет прав писать студии")
            version = repo.latest_model(db, project.id)
            with conflict():
                t, created = nt.write_general(
                    db, project, caller.writer(), text, version.id if version else None, about
                )
            if not created:
                response.status_code = 200
            queued = heard(db, t, caller)
            told(project, t, None, caller, text, background, queued)
            body = one(db, t, None, caller)
        submit(background, queued)
        return body

    @app.get("/api/projects/{key}/threads/{thread_id}")
    def thread(request: Request, key: str, thread_id: str) -> dict[str, Any]:
        """A thread with all its messages and the chain before it (newest first): the unresolved
        threads of the same question, as far as the caller sees them."""
        with auth.db() as db:
            project, caller = entered(db, request, key)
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
        read-only. The person of a «Мой ремонт» project writing in a
        question thread or the chat — a notice to the operator, who accepts it
        (api/notify.py). about — the object selected on a sheet, only in a general thread
        (about_meta)."""
        text = body_text(data.get("text"), "text", required=True)
        about = about_meta(data)
        with auth.db() as db:
            project, caller = entered(db, request, key)
            t, question = thread_of(db, project, caller, thread_id, lock=True)
            if not caller.may_write(t):
                raise HTTPException(403, "нет прав писать в этот тред")
            if t.state != "open":
                raise HTTPException(409, f"тред {READ_ONLY[t.state]}: писать в него нельзя")
            if about and not nt.is_general(t):
                raise HTTPException(422, "about: объект прикладывается только в общем треде")
            th.add_message(db, t, caller.writer(), text, about)
            queued = heard(db, t, caller)
            told(project, t, question, caller, text, background, queued)
            body = one(db, t, question, caller)
        submit(background, queued)
        return body

    @app.post("/api/projects/{key}/threads/{thread_id}/request/confirm")
    def confirm_request(
        request: Request,
        key: str,
        thread_id: str,
        data: Annotated[dict[str, Any], Body()],
        background: BackgroundTasks,
    ) -> dict[str, Any]:
        """{message_id} — the client's «Да» to the assistant's latest proposed request (the
        thread's author side, right `note`): the studio sees the request and the «Да» now, the
        operator of «Мой ремонт» is told. Not the latest request, not proposed, a thread that
        is not open or the assistant still answering — 409."""
        mid = message_id(data)
        with auth.db() as db:
            t, question, caller, project = own_chat(db, request, key, thread_id)
            with conflict():
                ac.confirm(db, t, mid, caller.writer())
            summary = (ac.request_of(db.get_one(ThreadMessage, mid)) or {}).get("summary")
            told(project, t, question, caller, str(summary or ""), background, None)
            return one(db, t, question, caller)

    @app.post("/api/projects/{key}/threads/{thread_id}/messages/{message_id}/forward")
    def forward(
        request: Request,
        key: str,
        thread_id: str,
        message_id: str,
        background: BackgroundTasks,
        data: Annotated[dict[str, Any] | None, Body()] = None,
    ) -> dict[str, Any]:
        """{text?} — «Отправить»: the question the assistant's reply offers (meta.forward), or the
        client's edit of it, is the client's message the studio sees (meta.forwarded_from), the
        thread waits for the studio, the operator of «Мой ремонт» is told. The client in their
        own general thread (right `note`); no offer, already sent or declined, a thread not
        open — 409."""
        text = body_text((data or {}).get("text"), "text", required=False)
        mid = parse_uuid(message_id)
        with auth.db() as db:
            t, question, caller, project = own_chat(db, request, key, thread_id)
            if mid is None:
                raise HTTPException(404, f"сообщения {message_id} нет")
            with conflict():
                sent = ac.forward(db, t, mid, caller.writer(), text)
            told(project, t, question, caller, sent.text, background, None)
            return one(db, t, question, caller)

    @app.post("/api/projects/{key}/threads/{thread_id}/messages/{message_id}/forward/dismiss")
    def dismiss_forward(
        request: Request, key: str, thread_id: str, message_id: str
    ) -> dict[str, Any]:
        """«Не надо»: the offer of the assistant's reply is declined (meta.forward.status), nothing
        is sent. The same rights and conflicts as forward."""
        mid = parse_uuid(message_id)
        with auth.db() as db:
            t, question, caller, _ = own_chat(db, request, key, thread_id)
            if mid is None:
                raise HTTPException(404, f"сообщения {message_id} нет")
            with conflict():
                ac.dismiss(db, t, mid)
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
        mid = message_id(data)
        with auth.db() as db:
            project, caller = entered(db, request, key)
            t, question = thread_of(db, project, caller, thread_id, lock=True)
            m = db.get(ThreadMessage, mid)
            if m is None or not caller.shown([m]):
                raise HTTPException(404, f"сообщения {mid} нет")
            if ac.listens(t) and ac.thinking(th.messages(db, t)):
                raise HTTPException(409, "ассистент ещё отвечает заказчику: дождитесь ответа")
            with conflict():
                th.accept(db, t, m)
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
            project, caller = entered(db, request, key)
            t, question = thread_of(db, project, caller, thread_id, lock=True)
            with conflict():
                th.close(db, t, caller.writer(), comment)
            return one(db, t, question, caller)
