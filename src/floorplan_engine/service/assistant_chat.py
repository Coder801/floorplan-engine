"""The chat assistant in the database (docs/ai-agents.md, agent 1, step 2): a client's message in
their general thread is marked `pending` («печатает…» in the viewer) and queued; the run gives the
thread and a brief of the latest model to the assistant (analysis/assistant.py) and writes its
answer as an `analyzer` message — with the change request in meta.request, or as «передал
студии» when it could not help. The client confirms a proposed request («Да»: confirm); «Исправить»
is just the next message — its answer supersedes the request. The studio still accepts the thread
(notes.write_general → accept): the edit by the AI (agent 2) sees the confirmed request.

Before a call the spend limits are checked (db/assistant_limits.py): over a limit the message waits
for the studio as without the assistant, and the assistant says so once.

A plain question about the object the client selected on a sheet (meta.about of the message:
«какая высота?», «какой автомат?») is answered by the code from the latest build's cards
(analysis/quick_replies.py, docs/automation-plan.md, step 7): no call, no usage row, the answer
has `by: code`, and it is given over a limit of spend too (not when the assistant is off).

A question about the drawing or the mounting the model answers itself (docs/assistant-answers.md,
step 1; analysis/assistant_answer.py): the first call reads it, a «почему» and a general question
about mounting go to the second call (make_answer_backend) with the cards of the latest build, the
wiring variant and the knowledge file. The answer is an `analyzer` message with `assistant:
answered`, `topic` and `refs` (the objects it is about, keys of the build's cards). Anything else
— a talk — is an answer of topic `other` (docs/assistant-conversation.md). Both calls go into
usage and the limits.

The studio sees only what the client sent it: the client's messages and the assistant's replies
are kept with `studio_visible = false`. A reply may offer a question to the studio
(meta.forward = {text}); the client sends it (forward: a client message with meta.forwarded_from,
seen by the studio) or declines it (dismiss); the offer keeps meta.forward.status = sent |
dismissed. «Да» to a request shows the request and the confirmation to the studio. Where there is
no model — a limit, the assistant switched off, a failed call — the message goes to the studio as
without the assistant: it and the template reply become visible. A message that becomes visible
in «Мой ремонт» is a notice to the operator (notifier).

Nothing here changes the model. One run per thread at a time on this server (TaskQueue keyed by
the thread); messages left `pending` by a stop are queued again on start (recover). A message that
came during a run stays pending and is answered by the next run.
"""

from __future__ import annotations

import logging
import tempfile
import threading
import uuid
from collections import OrderedDict
from collections.abc import Callable
from datetime import datetime
from pathlib import Path
from typing import TYPE_CHECKING, Any

from sqlalchemy import select
from sqlalchemy.orm import Session, sessionmaker

from floorplan_engine.pipeline import ARTIFACT_FILE
from floorplan_engine.service import project_store as ps
from floorplan_engine.service.analysis import assistant as asst
from floorplan_engine.service.analysis import assistant_answer as aa
from floorplan_engine.service.analysis import quick_replies as qr
from floorplan_engine.service.analysis.assistant_brief import ProjectBrief
from floorplan_engine.service.analysis.check_answer import Said
from floorplan_engine.service.analysis.llm_backends import Backend
from floorplan_engine.service.db import assistant_limits as al
from floorplan_engine.service.db import notes as nt
from floorplan_engine.service.db import repositories as repo
from floorplan_engine.service.db import threads as th
from floorplan_engine.service.db.models import Project, QuestionThread, ThreadMessage
from floorplan_engine.service.db.models.base import now
from floorplan_engine.service.objects import ObjectStore
from floorplan_engine.service.tasks import TaskQueue

if TYPE_CHECKING:
    from floorplan_engine.service.api.notify import Notice, Notifier

log = logging.getLogger(__name__)

META = "assistant"  # the meta key of a client's message: pending | done
PENDING, DONE = "pending", "done"
REQUEST = "request"  # the meta key of the assistant's message: the change request
REPLY_TO = "reply_to"
FORWARDED = "forwarded"  # meta.assistant of an answer without a request: sent to the studio
ANSWERED = "answered"  # meta.assistant of an answer by the code (quick_replies), with BY_CODE
BY_CODE = {"by": "code"}  # as answer_check.BY_CODE: made without the AI
ABOUT = "about"  # the meta key of a client's message: the object selected on a sheet
TOPIC = "topic"  # the meta keys of an answer by the model: what about (drawing | mounting …)
REFS = "refs"  # and the objects it is about (keys of the build's cards)
FORWARD = aa.FORWARD  # the meta key of a reply offering a question to the studio: {text, status?}
SENT, DISMISSED = "sent", "dismissed"  # meta.forward.status: the client sent it or declined
FORWARDED_FROM = "forwarded_from"  # the meta key of the sent question: the offer's message id
CACHED_BUILDS = 16  # the cards of so many builds stay in memory: a .epd is megabytes of JSON
CONFIRM = "confirm"  # meta.assistant of the client's «Да, верно»
CONFIRMED_TEXT = "Да, верно."
LISTENS_TO = "client"  # the side whose general threads the assistant reads
WORKERS = 1
LIMIT = "limit"  # the meta key of «передал студии» because of a limit: which one (al.Limit)
# A limit of the day says so; one of the month — only that the message is with the studio
OVER_TODAY = "На сегодня у меня всё — передал студии, ответят здесь."
OVER_TODAY_PERSONAL = "На сегодня у меня всё — передал специалисту, ответят здесь."


def listens(thread: QuestionThread) -> bool:
    """The assistant answers in the client side's general threads only."""
    return nt.is_general(thread) and thread.audience == LISTENS_TO


def _meta(message: ThreadMessage) -> dict[str, Any]:
    return message.meta if isinstance(message.meta, dict) else {}


def is_pending(message: ThreadMessage) -> bool:
    return message.author == "user" and _meta(message).get(META) == PENDING


def thinking(messages: list[ThreadMessage]) -> bool:
    """The assistant has a message to answer («печатает…»)."""
    return any(is_pending(m) for m in messages)


def mark_pending(message: ThreadMessage) -> None:
    """The client's message is for the assistant: «печатает…», and the studio does not see it."""
    message.meta = {**_meta(message), META: PENDING}  # a new dict: JSONB sees the change
    message.studio_visible = False


def show(messages: list[ThreadMessage]) -> list[ThreadMessage]:
    """The messages become visible to the studio; returns those that were hidden."""
    shown = [m for m in messages if th.hidden(m)]
    for m in shown:
        m.studio_visible = True
    return shown


def request_of(message: ThreadMessage) -> dict[str, Any] | None:
    raw = _meta(message).get(REQUEST) if message.author == "analyzer" else None
    return raw if isinstance(raw, dict) else None


def asks(message: ThreadMessage) -> bool:
    """The assistant's message waits for the client: «Понял так… Верно?» not confirmed yet, or a
    question to them."""
    request = request_of(message)
    return request is not None and (
        request.get("status") == "proposed" or request.get("kind") == "clarification"
    )


def latest_request(messages: list[ThreadMessage]) -> ThreadMessage | None:
    """The thread's latest assistant message with a request (any status)."""
    for message in reversed(messages):
        if request_of(message) is not None:
            return message
    return None


def confirmed_requests(messages: list[ThreadMessage]) -> list[dict[str, Any]]:
    """The requests of the thread the client confirmed, oldest first, for the edit by the AI
    (agent 2). None of them is in the model yet: the edit closes the thread for messages."""
    found = (request_of(m) for m in messages)
    return [r for r in found if r is not None and r.get("status") == "confirmed"]


def _set_request(message: ThreadMessage, **fields: Any) -> None:
    meta = _meta(message)
    message.meta = {**meta, REQUEST: {**meta[REQUEST], **fields}}


def confirm(
    session: Session, thread: QuestionThread, message_id: uuid.UUID, writer: th.Writer
) -> ThreadMessage:
    """«Да»: the client confirms the proposed request of the thread's latest assistant answer; the
    confirmation is kept in the request and as the client's message «Да, верно.» (not for the
    assistant to answer). An older request, one already confirmed or superseded, or a thread that
    is not open — ThreadError."""
    if thread.state != "open":
        raise th.ThreadError("тред не открыт: подтверждать нечего")
    messages = th.messages(session, thread)
    latest = latest_request(messages)
    if latest is None or latest.id != message_id:
        raise th.ThreadError("подтвердить можно только последнюю заявку ассистента")
    request = request_of(latest) or {}
    if request.get("status") != "proposed":
        raise th.ThreadError(f"заявка уже {request.get('status')}: подтверждать нечего")
    if thinking(messages):
        raise th.ThreadError("ассистент ещё отвечает на новое сообщение: дождитесь ответа")
    _set_request(
        latest,
        status="confirmed",
        confirmed_at=now().isoformat(),
        confirmed_by=writer.label or str(writer.user_id or writer.code_id or ""),
    )
    latest.studio_visible = True  # the studio sees the request and the «Да»
    return th.add_message(session, thread, writer, CONFIRMED_TEXT, {META: CONFIRM})


def offer_of(message: ThreadMessage) -> dict[str, Any] | None:
    """The question to the studio an assistant's reply offers: {text, status?}; None — none."""
    raw = _meta(message).get(FORWARD) if message.author == "analyzer" else None
    return raw if isinstance(raw, dict) and isinstance(raw.get("text"), str) else None


def _offer(session: Session, thread: QuestionThread, message_id: uuid.UUID) -> ThreadMessage:
    """The assistant's reply of the thread with an open offer, else ThreadError."""
    if thread.state != "open":
        raise th.ThreadError("тред не открыт: отправлять нечего")
    message = session.get(ThreadMessage, message_id)
    offer = offer_of(message) if message is not None and message.thread_id == thread.id else None
    if message is None or offer is None:
        raise th.ThreadError("у этого сообщения нет вопроса для студии")
    if offer.get("status"):
        done = "уже отправлен" if offer["status"] == SENT else "уже отклонён"
        raise th.ThreadError(f"вопрос студии {done}")
    return message


def forward(
    session: Session,
    thread: QuestionThread,
    message_id: uuid.UUID,
    writer: th.Writer,
    text: str = "",
) -> ThreadMessage:
    """«Отправить»: the question the assistant offered (or the client's edit of it) is the
    client's message the studio sees (meta.forwarded_from — the offer); the offer is `sent`.
    Not an offer of this thread, one already sent or declined, a thread not open — ThreadError."""
    offer_message = _offer(session, thread, message_id)
    offer = offer_of(offer_message) or {}
    said = text.strip() or str(offer["text"]).strip()
    if not said:
        raise th.ThreadError("вопрос студии пустой")
    sent = th.add_message(session, thread, writer, said, {FORWARDED_FROM: str(offer_message.id)})
    stamp = now().isoformat()
    offer_message.meta = {
        **_meta(offer_message),
        FORWARD: {**offer, "status": SENT, "sent_at": stamp, "message_id": str(sent.id)},
    }
    session.flush()
    return sent


def dismiss(session: Session, thread: QuestionThread, message_id: uuid.UUID) -> None:
    """«Не надо»: the offer is declined; nothing is sent."""
    offer_message = _offer(session, thread, message_id)
    offer = offer_of(offer_message) or {}
    offer_message.meta = {
        **_meta(offer_message),
        FORWARD: {**offer, "status": DISMISSED, "dismissed_at": now().isoformat()},
    }
    session.flush()


def answered(messages: list[ThreadMessage], upto: datetime) -> None:
    """The client's messages up to `upto` are dealt with; what they say replaces a request the
    client has not confirmed."""
    for m in messages:
        if is_pending(m) and m.created_at <= upto:
            m.meta = {**_meta(m), META: DONE}
        request = request_of(m)
        if request is not None and request.get("status") == "proposed":
            _set_request(m, status="superseded")


def about_of(message: ThreadMessage) -> str:
    """The object the client selected when writing the message (`point:s1`, `wire:wire_3`); ""
    — none."""
    raw = _meta(message).get(ABOUT)
    return raw if isinstance(raw, str) else ""


CardsOf = Callable[[Session, Project], qr.Cards | None]


class BuildCards:
    """The object cards of a project's latest build (quick_replies.epd_cards), cached by build;
    None — no build with sheets, or its .epd is lost."""

    def __init__(self, store: ObjectStore) -> None:
        self.store = store
        self._cards: OrderedDict[uuid.UUID, qr.Cards] = OrderedDict()
        self._lock = threading.Lock()

    def __call__(self, db: Session, project: Project) -> qr.Cards | None:
        build = ps.latest_build(db, project)
        f = ps.build_file(db, build, ARTIFACT_FILE) if build is not None else None
        if build is None or f is None:
            return None
        with self._lock:
            found = self._cards.get(build.id)
        if found is not None:
            return found
        try:
            found = qr.epd_cards(self.store.get(f.object_key))
        except FileNotFoundError:
            return None
        with self._lock:
            self._cards[build.id] = found
            while len(self._cards) > CACHED_BUILDS:
                self._cards.popitem(last=False)
        return found


def _personal(project: Project) -> bool:
    """A «Мой ремонт» project: no studio, the operator («специалист») decides."""
    return project.studio.kind == "personal"


class AssistantReplies:
    """The assistant's queue. make_backend gives a new conversation per run
    (assistant.make_assistant_backend; a fake one in tests); workers=0 runs inside submit;
    cards — the latest build's object cards for answers by the code and the model (BuildCards;
    None — every message goes to the model without them); make_answer — the second call of an
    answer (assistant_answer.make_answer_backend; None — a question that needs it is «уточню у
    студии»); notifier — tells the operator of «Мой ремонт» about a message that goes to the
    studio because there is no model (None — nobody is told)."""

    def __init__(
        self,
        sessions: sessionmaker[Session],
        make_backend: Callable[[], Backend],
        workers: int = WORKERS,
        daily_usd: float = al.PLATFORM_DAY_USD,
        cards: CardsOf | None = None,
        make_answer: Callable[[], Backend] | None = None,
        notifier: Notifier | None = None,
    ) -> None:
        self.sessions = sessions
        self.notifier = notifier
        self.cards = cards
        self.make_answer = make_answer
        self.daily_usd = daily_usd  # the whole server's spend per day
        self.make_backend = make_backend
        self._queue = TaskQueue(self._task, workers)

    # --- What the API calls ------------------------------------------------------------

    def submit(self, thread_id: uuid.UUID) -> None:
        self._queue.submit(str(thread_id))

    def recover(self) -> list[uuid.UUID]:
        """Queue the threads with a message left pending (a stop during a run)."""
        with self.sessions() as db:
            ids = list(
                db.scalars(
                    select(ThreadMessage.thread_id)
                    .where(ThreadMessage.meta.op("->>")(META) == PENDING)
                    .distinct()
                )
            )
        for tid in ids:
            self.submit(tid)
        return ids

    def start(self) -> None:
        self._queue.start()
        self.recover()

    def stop(self) -> None:
        self._queue.stop()

    def join(self) -> None:
        self._queue.join()

    # --- The run -----------------------------------------------------------------------

    def _task(self, key: str) -> None:
        self.run(uuid.UUID(key))

    def run(self, thread_id: uuid.UUID) -> bool:
        """Answer the thread's pending messages at once; False — nothing to answer."""
        with self.sessions() as db:
            thread = db.get(QuestionThread, thread_id)
            if thread is None or not listens(thread):
                return False
            messages = th.messages(db, thread)
            pending = [m for m in messages if is_pending(m)]
            if not pending:
                return False
            project = db.get_one(Project, thread.project_id)
            limit = al.reached(db, project, thread, self.daily_usd)
            if limit != "off" and self._by_code(db, project, thread, messages, pending):
                db.commit()
                return True
            if limit is not None:
                log.info("ассистент, тред %s: лимит %s", thread_id, limit)
                shown = self._over(db, thread, messages, limit, _personal(project))
                notices = self._notices(project, shown)
                db.commit()
                self._tell(notices)
                return True
            version = repo.latest_model(db, thread.project_id)
            files = (
                {
                    "room.yaml": version.room_yaml or "",
                    "electrical.yaml": version.electrical_yaml or "",
                }
                if version is not None
                else {}
            )
            variant = aa.variant_text(
                files.get("electrical.yaml"), version.variant_yaml if version is not None else None
            )
            earlier = latest_request(messages)
            proposed = request_of(earlier) if earlier is not None else None
            inp = asst.AssistantInput(
                brief=ProjectBrief.from_files(files),
                messages=[
                    Said(m.author, m.role, m.author_label, m.text)
                    for m in messages
                    if _meta(m).get(META) != CONFIRM
                ],
                pending=proposed if proposed and proposed.get("status") == "proposed" else None,
                personal=_personal(project),
                about=about_of(pending[-1]),
                cards=self.cards(db, project) if self.cards is not None else None,
                variant=variant,
            )
            upto: datetime = pending[-1].created_at
            last_id = pending[-1].id
        # The model thinks outside the transaction
        used = ""

        def make() -> Backend:
            nonlocal used
            backend = self.make_backend()
            used = backend.name
            return backend

        with tempfile.TemporaryDirectory(prefix="assistant-") as tmp:
            outcome = asst.ask(make, inp, Path(tmp), self.make_answer)
        if outcome.problem:
            log.info("ассистент, тред %s: %s", thread_id, outcome.problem)
        more = self._write(thread_id, outcome, upto, last_id, inp.brief, used, inp.about)
        if more:
            self.submit(thread_id)
        return True

    def _by_code(
        self,
        db: Session,
        project: Project,
        thread: QuestionThread,
        messages: list[ThreadMessage],
        pending: list[ThreadMessage],
    ) -> bool:
        """One plain question about a selected object answered by the code (quick_replies);
        False — the model answers: several messages waiting, a request waiting for «Да» (the
        message may be about it), no object, no build, not a plain question."""
        said = pending[-1]
        about = about_of(said)
        if self.cards is None or len(pending) != 1 or not about:
            return False
        earlier = latest_request(messages)
        if earlier is not None and (request_of(earlier) or {}).get("status") == "proposed":
            return False
        cards = self.cards(db, project)
        reply = qr.reply_by_code(said.text, about, cards) if cards is not None else None
        if reply is None:
            return False
        answered(messages, said.created_at)
        meta = {REPLY_TO: str(said.id), META: ANSWERED, ABOUT: about, **BY_CODE}
        th.add_message(db, thread, th.ANALYZER, reply, meta, studio_visible=False)
        log.info("ассистент, тред %s: ответ кодом о %s", thread.id, about)
        return True

    def _notices(self, project: Project, shown: list[ThreadMessage]) -> list[Notice]:
        """The notices to the operator of «Мой ремонт» about the client's messages that went to
        the studio (made in the session: the project is read there)."""
        if self.notifier is None or not _personal(project):
            return []
        said = [m for m in shown if m.author == "user"]
        return [self.notifier.thread_message(project, None, m.author_label, m.text) for m in said]

    def _tell(self, notices: list[Notice]) -> None:
        for notice in notices:
            if self.notifier is not None:
                self.notifier.operator(notice)

    @staticmethod
    def _over(
        db: Session,
        thread: QuestionThread,
        messages: list[ThreadMessage],
        limit: al.Limit,
        personal: bool,
    ) -> list[ThreadMessage]:
        """Over a limit: the messages wait for the studio as without the assistant — the studio
        sees them now (returned). It says so once, not under every message; switched off for the
        project it is silent."""
        pending = [m for m in messages if is_pending(m)]
        shown = show(pending)
        answered(messages, pending[-1].created_at)
        said = next((m for m in reversed(messages) if m.author == "analyzer"), None)
        daily = limit in al.DAILY  # a limit of the day is said again on another day
        if limit == "off" or (
            said is not None
            and _meta(said).get(LIMIT) == limit
            and (not daily or said.created_at >= al.day_start())
        ):
            return shown
        over_today = OVER_TODAY_PERSONAL if personal else OVER_TODAY
        text = over_today if daily else asst.forwarded(personal)
        meta = {REPLY_TO: str(pending[-1].id), META: FORWARDED, LIMIT: limit}
        th.add_message(db, thread, th.ANALYZER, text, meta)
        return shown

    def _write(
        self,
        thread_id: uuid.UUID,
        outcome: asst.Outcome,
        upto: datetime,
        last_id: uuid.UUID,
        brief: ProjectBrief,
        backend: str,
        about: str = "",
    ) -> bool:
        """The answer into the thread; True — a newer message came during the run."""
        with self.sessions() as db:
            thread = db.get(QuestionThread, thread_id, with_for_update=True)
            if thread is None:
                return False
            messages = th.messages(db, thread)
            meta: dict[str, Any] = {REPLY_TO: str(last_id)}
            shown: list[ThreadMessage] = []
            if outcome.request is not None:
                meta[REQUEST] = outcome.request.to_meta(brief)
            elif outcome.answer is not None:
                meta.update({META: ANSWERED, **outcome.answer.to_meta()})
                if about:
                    meta[ABOUT] = about
            else:
                # No model to answer: the messages go to the studio as without the assistant
                shown = show([m for m in messages if is_pending(m) and m.created_at <= upto])
                meta[META] = FORWARDED
                if outcome.topic:
                    meta[TOPIC] = outcome.topic
            answered(messages, upto)
            visible = outcome.request is None and outcome.answer is None
            th.add_message(db, thread, th.ANALYZER, outcome.reply, meta, studio_visible=visible)
            project = db.get(Project, thread.project_id)
            for u in outcome.usage:
                u.priced()
                repo.record_usage(
                    db,
                    thread.project_id,
                    project.round if project is not None else 0,
                    backend,
                    u.ceiling(),
                    u.model,
                    u.input_tokens,
                    u.output_tokens,
                    kind=al.KIND,
                    thread=thread,
                    by_author=True,
                )
            more = any(is_pending(m) and m.created_at > upto for m in messages)
            notices = self._notices(project, shown) if project is not None else []
            db.commit()
        self._tell(notices)
        return more
