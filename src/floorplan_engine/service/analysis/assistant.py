"""The chat assistant, agent 1 (docs/ai-agents.md): it reads what the client writes in a general
thread and turns it into a change request — JSON with the changes and a short «Понял так…» for
the chat. It changes nothing: the request waits for the client's «Да» and the studio's «Принять»,
then agent 2 (the edit by a note, check_answer.py) patches the model and the core checks it.

A question about the drawing or the mounting it answers (`kind = answer`, docs/assistant-answers.md,
step 1): a simple one itself, a «почему» and a general question about mounting by a second call
with the data and the knowledge file (assistant_answer.py). Anything else it talks about in its
own words (`kind = chat`, docs/assistant-conversation.md): greetings, the renovation, how the work
goes. A question only the studio decides it offers to send (`forward`): the client sends it with a
button, the code never does by itself. An answer changes nothing either.

No database here, as in check_answer.py: the service gathers the input (AssistantInput), this
module makes the prompt, parses the envelope (parse_request) and checks its references against the
project (ProjectBrief, assistant_brief.py); `ask` runs one call with one retry. The model sees a
brief of the project, not the YAML: a cheap model (Haiku) reads less and names only ids that
exist. The rules — assistant_prompt.md, the system prompt of this task alone.
"""

from __future__ import annotations

import json
from collections.abc import Callable
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

from floorplan_engine.model.schema.electrical import PointType
from floorplan_engine.service.analysis import assistant_answer as aa
from floorplan_engine.service.analysis import quick_replies as qr
from floorplan_engine.service.analysis.assistant_brief import ProjectBrief
from floorplan_engine.service.analysis.check_answer import Said, who
from floorplan_engine.service.analysis.llm_backends import (
    PRICES,
    AnalyzerError,
    ApiBackend,
    Backend,
    ClaudeCodeBackend,
    Usage,
)

TASK = "Ассистент в чате"
PROMPT = aa.first_prompt()  # assistant_prompt.md without the second call's section
DEFAULT_MODEL = "claude-haiku-5-5"  # docs/ai-agents.md; the service takes ASSISTANT_MODEL
# other — the older name of chat: read as chat
KINDS = ("modification", "clarification", "answer", "chat", "other")
ANSWER = "answer"
TALK = ("chat", "other")  # a reply without a request and without a question about the data
REQUESTS = ("modification", "clarification")  # these carry no forward
ACTIONS = ("add", "remove", "move", "change", "separate_circuit", "connect")
GROUP = "group"
ELEMENTS = (*(t.value for t in PointType), GROUP)
# What needs an existing element: without a target the location must say which one
ON_EXISTING = ("remove", "move", "change", "separate_circuit", "connect")
DEFAULT_EFFORT = "low"  # thinking counts in max_tokens and in the price; the task is simple
MAX_MESSAGES = 20  # the thread's last messages the model sees (docs/assistant-chat.md, limits)
MAX_TEXT = 2000  # characters of one message
MAX_QUANTITY = 20
MAX_HEIGHT_MM = 3000
REQUEST_VERSION = 1
FORWARDED = "Передал студии, ответят здесь."  # the reply when the assistant cannot help
# «Мой ремонт» has no studio: the operator decides
FORWARDED_PERSONAL = "Передал специалисту, ответят здесь."
# A question the assistant understood with no model to answer it (no second call)
UNSURE = "Уточню у студии, ответят здесь."
UNSURE_PERSONAL = "Уточню у специалиста, ответят здесь."
PERSONAL_RULE = (
    "Это личный проект заказчика: студии нет, решения принимает специалист. В ответе и в "
    "`forward` говори «специалист», а не «студия»: «Это решает специалист. Отправить ему вопрос?»"
)

_NULLABLE_STR = {"type": ["string", "null"]}
_NULLABLE_INT = {"type": ["integer", "null"]}
CHANGE_SCHEMA: dict[str, Any] = {
    "type": "object",
    "properties": {
        "action": {"type": "string", "enum": list(ACTIONS)},
        "element": {"type": "string", "enum": list(ELEMENTS)},
        "room": _NULLABLE_STR,
        "quantity": _NULLABLE_INT,
        "location": {"type": "string"},
        "target": _NULLABLE_STR,
        "appliance": _NULLABLE_STR,
        "height_mm": _NULLABLE_INT,
        "detail": {"type": "string"},
    },
    "required": [
        "action",
        "element",
        "room",
        "quantity",
        "location",
        "target",
        "appliance",
        "height_mm",
        "detail",
    ],
    "additionalProperties": False,
}
SCHEMA: dict[str, Any] = {
    "type": "object",
    "properties": {
        "kind": {"type": "string", "enum": list(KINDS)},
        "summary": {"type": "string"},
        "changes": {"type": "array", "items": CHANGE_SCHEMA},
        "clarify": {"type": "array", "items": {"type": "string"}},
        "topic": {"type": "string", "enum": list(aa.TOPICS)},
        "refs": {"type": "array", "items": {"type": "string"}},
        "needs_reasoning": {"type": "boolean"},
        "reply": {"type": "string"},
        "forward": aa.FORWARD_SCHEMA,
    },
    "required": [
        "kind",
        "summary",
        "changes",
        "clarify",
        "topic",
        "refs",
        "needs_reasoning",
        "reply",
        "forward",
    ],
    "additionalProperties": False,
}


class AssistantError(ValueError):
    """The model's answer has the wrong shape: it cannot be used at all."""


# --- The request --------------------------------------------------------------------------


@dataclass(frozen=True)
class Change:
    action: str
    element: str
    room: str | None
    quantity: int | None
    location: str
    target: str | None
    appliance: str | None
    height_mm: int | None
    detail: str

    def to_dict(self) -> dict[str, Any]:
        return {
            "action": self.action,
            "element": self.element,
            "room": self.room,
            "quantity": self.quantity,
            "location": self.location,
            "target": self.target,
            "appliance": self.appliance,
            "height_mm": self.height_mm,
            "detail": self.detail,
        }


@dataclass(frozen=True)
class Request:
    """The assistant's understanding of a message: what to change, what to ask, what to say."""

    kind: str
    summary: str
    changes: tuple[Change, ...]
    clarify: tuple[str, ...]
    reply: str
    # A question (kind = answer): drawing | estimate | mounting | other, the objects it is about
    # (keys of the build's cards), whether the second call with the data answers it
    topic: str = "other"
    refs: tuple[str, ...] = ()
    needs_reasoning: bool = False
    forward: str = ""  # a question to the studio offered to the client; "" — none

    @property
    def proposes(self) -> bool:
        """There is something for the client to confirm («Понял так… Верно?»)."""
        return self.kind == "modification"

    def to_meta(self, brief: ProjectBrief | None = None) -> dict[str, Any]:
        """`thread_message.meta.request` of the assistant's message (docs/ai-agents.md); brief —
        names for people next to the ids (`room_name`, `target_note`), as they were then."""
        return {
            "version": REQUEST_VERSION,
            "status": "proposed" if self.proposes else "noted",
            "kind": self.kind,
            "summary": self.summary,
            "changes": [
                {**c.to_dict(), **(brief.names(c.room, c.target) if brief else {})}
                for c in self.changes
            ],
            "clarify": list(self.clarify),
        }


@dataclass(frozen=True)
class AssistantInput:
    brief: ProjectBrief
    messages: list[Said]  # the thread by order, the client's new message last
    pending: dict[str, Any] | None = None  # the last unconfirmed request (meta.request)
    personal: bool = False  # «Мой ремонт»: a specialist instead of the studio
    about: str = ""  # the object selected on a sheet with the new message (meta.about)
    cards: qr.Cards | None = None  # the latest build's object cards; None — no build
    variant: str = ""  # the project's wiring variant in words (assistant_answer.variant_text)


def forwarded(personal: bool) -> str:
    return FORWARDED_PERSONAL if personal else FORWARDED


def unsure(personal: bool) -> str:
    return UNSURE_PERSONAL if personal else UNSURE


def _clip(text: str) -> str:
    text = text.strip()
    return text if len(text) <= MAX_TEXT else text[:MAX_TEXT] + " […обрезано]"


def _thread(inp: AssistantInput) -> str:
    said = [f"- [{who(m)}]: {_clip(m.text)}" for m in inp.messages[-MAX_MESSAGES:]]
    return "\n".join(said) or "- нет"


def assistant_prompt(inp: AssistantInput) -> str:
    parts = [
        f"{TASK}.",
        "Сводка проекта (помещения и точки электрики):\n" + inp.brief.text(),
        "Сообщения треда, по порядку (последнее — новое):\n" + _thread(inp),
    ]
    if inp.about:
        card = aa.object_context(inp.cards, [inp.about], chain=False)
        parts.append(
            f"Заказчик выбрал на чертеже объект {qr.object_key(inp.about)}:\n"
            + (card or "- карточки нет: сборки нет или объект не найден")
        )
    if inp.pending:
        shown = {k: inp.pending.get(k) for k in ("summary", "changes", "clarify")}
        parts.append(
            "Прежняя заявка (заказчик ещё не подтвердил, возможно уточняет):\n"
            + json.dumps(shown, ensure_ascii=False, indent=1)
        )
    if inp.personal:
        parts.append(PERSONAL_RULE)
    return "\n\n".join(parts)


def retry_prompt(problems: list[str]) -> str:
    listed = "\n".join(f"- {p}" for p in problems)
    return (
        "Заявка не прошла проверку по проекту:\n"
        f"{listed}\n"
        "Исправь и верни конверт заново целиком. Чего нет в сводке — не называй: `null` и вопрос "
        "в `clarify`."
    )


def _text(raw: Any, name: str) -> str:
    if not isinstance(raw, str):
        raise AssistantError(f"поле {name} — не строка")
    return raw.strip()


def _int(raw: Any, name: str) -> int | None:
    if raw is None:
        return None
    if isinstance(raw, bool) or not isinstance(raw, int):
        raise AssistantError(f"поле {name} — не целое число")
    return raw


def _opt(raw: Any, name: str) -> str | None:
    if raw is None:
        return None
    value = _text(raw, name)
    return value or None


def _change(raw: Any, n: int) -> Change:
    if not isinstance(raw, dict):
        raise AssistantError(f"changes[{n}] — не объект")
    action, element = raw.get("action"), raw.get("element")
    if action not in ACTIONS:
        raise AssistantError(f"changes[{n}].action: {action!r} — не из {', '.join(ACTIONS)}")
    if element not in ELEMENTS:
        raise AssistantError(f"changes[{n}].element: {element!r} — неизвестный вид")
    return Change(
        action=action,
        element=element,
        room=_opt(raw.get("room"), f"changes[{n}].room"),
        quantity=_int(raw.get("quantity"), f"changes[{n}].quantity"),
        location=_text(raw.get("location", ""), f"changes[{n}].location"),
        target=_opt(raw.get("target"), f"changes[{n}].target"),
        appliance=_opt(raw.get("appliance"), f"changes[{n}].appliance"),
        height_mm=_int(raw.get("height_mm"), f"changes[{n}].height_mm"),
        detail=_text(raw.get("detail", ""), f"changes[{n}].detail"),
    )


def parse_request(raw: Any) -> Request:
    """The envelope as a Request; a wrong shape is an AssistantError. References to the project
    are checked separately (check_request): those the model can fix on a retry."""
    if isinstance(raw, str):
        try:
            raw = json.loads(raw)
        except json.JSONDecodeError as exc:
            raise AssistantError("ответ ИИ — не JSON") from exc
    if not isinstance(raw, dict):
        raise AssistantError("ответ ИИ — не объект JSON")
    kind = raw.get("kind")
    if kind not in KINDS:
        raise AssistantError(f"kind: {kind!r} — не из {', '.join(KINDS)}")
    changes, clarify = raw.get("changes", []), raw.get("clarify", [])
    if not isinstance(changes, list) or not isinstance(clarify, list):
        raise AssistantError("changes и clarify — списки")
    topic, refs = raw.get("topic", "other"), raw.get("refs", [])
    if topic not in aa.TOPICS:
        raise AssistantError(f"topic: {topic!r} — не из {', '.join(aa.TOPICS)}")
    if not isinstance(refs, list):
        raise AssistantError("refs — список")
    reasoning = raw.get("needs_reasoning", False)
    if not isinstance(reasoning, bool):
        raise AssistantError("needs_reasoning — не да/нет")
    try:
        forward = aa.parse_forward(raw.get("forward"))
    except ValueError as exc:
        raise AssistantError(str(exc)) from exc
    return Request(
        kind="chat" if kind == "other" else kind,
        summary=_text(raw.get("summary", ""), "summary"),
        changes=tuple(_change(c, n) for n, c in enumerate(changes)),
        clarify=tuple(q for q in (_text(c, "clarify[]") for c in clarify) if q),
        reply=_text(raw.get("reply", ""), "reply"),
        topic=topic,
        refs=tuple(r for r in (_text(x, "refs[]") for x in refs) if r),
        needs_reasoning=reasoning,
        forward=forward,
    )


def check_request(request: Request, brief: ProjectBrief) -> tuple[Request, list[str]]:
    """The request with rooms taken from known targets, and what is wrong in it against the
    project: unknown rooms, points and groups, numbers out of range, a kind that says one thing
    while the fields say another. Empty problems — the request may be shown to the client."""
    problems: list[str] = []
    rooms = brief.room_ids
    fixed: list[Change] = []
    for n, c in enumerate(request.changes):
        at = f"changes[{n}]"
        room = c.room
        if c.element == GROUP:
            if c.target is not None and c.target not in brief.groups:
                problems.append(f"{at}.target: группы {c.target} нет в проекте")
        elif c.target is not None:
            owner = brief.point_room(c.target)
            if owner is None:
                problems.append(f"{at}.target: точки {c.target} нет в проекте")
            elif room is None:
                room = owner  # the point says where it is
            elif room != owner:
                problems.append(f"{at}: точка {c.target} в помещении {owner}, а не {room}")
        if room is not None and room not in rooms:
            problems.append(f"{at}.room: помещения {room} нет в проекте")
        if room is None and c.element != GROUP and request.kind == "modification":
            problems.append(f"{at}.room: не указано помещение — вопрос в clarify")
        if c.action in ON_EXISTING and c.target is None and not c.location:
            problems.append(f"{at}: непонятно, о какой точке речь — нужен target или location")
        if c.quantity is not None and not 1 <= c.quantity <= MAX_QUANTITY:
            problems.append(f"{at}.quantity: {c.quantity} — от 1 до {MAX_QUANTITY}")
        if c.height_mm is not None and not 0 <= c.height_mm <= MAX_HEIGHT_MM:
            problems.append(f"{at}.height_mm: {c.height_mm} — от 0 до {MAX_HEIGHT_MM}")
        fixed.append(_with_room(c, room))
    if request.kind == "modification" and not fixed:
        problems.append("kind = modification, но changes пустой")
    if request.kind == "modification" and not request.summary:
        problems.append("kind = modification, но summary пустой")
    if request.kind == "clarification" and not request.clarify:
        problems.append("kind = clarification, но clarify пустой")
    if request.kind in (*TALK, ANSWER) and (fixed or request.clarify):
        problems.append(f"kind = {request.kind} — changes и clarify должны быть пустыми")
    if request.kind in REQUESTS and request.forward:
        problems.append(
            f"kind = {request.kind} — forward только у answer и chat: заявку студия и так увидит"
        )
    # A question for the second call may come without a reply: that call writes it
    later = request.kind == ANSWER and (request.needs_reasoning or request.topic == "mounting")
    if not request.reply and not later:
        problems.append("reply пустой")
    shown = aa.internals(request.reply, brief.ids)
    if shown:
        problems.append(
            f"reply: внутренние обозначения ({', '.join(shown)}) — заказчик их не читает, "
            "называй объекты словами, как на чертеже"
        )
    checked = Request(
        kind=request.kind,
        summary=request.summary,
        changes=tuple(fixed),
        clarify=request.clarify,
        reply=request.reply,
        topic=request.topic,
        refs=request.refs,
        needs_reasoning=request.needs_reasoning,
        forward=request.forward,
    )
    return checked, problems


def without_forward(request: Request) -> Request:
    return Request(
        kind=request.kind,
        summary=request.summary,
        changes=request.changes,
        clarify=request.clarify,
        reply=request.reply,
        topic=request.topic,
        refs=request.refs,
        needs_reasoning=request.needs_reasoning,
    )


def _with_room(c: Change, room: str | None) -> Change:
    if room == c.room:
        return c
    return Change(**{**c.to_dict(), "room": room})


# --- One run: a call and at most one retry --------------------------------------------------


@dataclass
class Outcome:
    """What the service writes: the request, or the answer — to a question or to a talk (topic
    other); neither — no model to answer, the message goes to the studio as is: «передал
    студии», or «уточню у студии» when the assistant understood a question with no second call
    to answer it (unsure). The calls' usage and why the assistant gave up."""

    request: Request | None
    usage: list[Usage] = field(default_factory=list)
    problem: str = ""
    personal: bool = False
    answer: aa.Answer | None = None
    unsure: bool = False
    topic: str = ""  # the topic of a question the assistant could not answer

    @property
    def reply(self) -> str:
        if self.request is not None:
            return self.request.reply
        if self.answer is not None:
            return self.answer.reply
        return unsure(self.personal) if self.unsure else forwarded(self.personal)

    @property
    def forward(self) -> str:
        """The question to the studio the assistant offers; "" — none."""
        return self.answer.forward if self.answer is not None else ""


def ask(
    make: Callable[[], Backend],
    inp: AssistantInput,
    workdir: Path,
    make_answer: Callable[[], Backend] | None = None,
) -> Outcome:
    """Ask the model; problems against the project are sent back once. A failed call, a broken
    envelope or a second bad request is not an error for the chat: the message goes to the
    studio without a request (docs/assistant-chat.md, decision 5). A question (`kind = answer`)
    is answered by `answer`: make_answer — the second call's backend (None — no second call:
    what needs it is «уточню у студии»). A talk (`kind = chat`) is an answer of topic other.
    A bad `forward` is sent back once too; the second time it is dropped, the reply stays."""
    outcome = Outcome(request=None, personal=inp.personal)
    try:
        backend = make()
    except Exception as exc:
        outcome.problem = f"ИИ недоступен: {exc}"
        return outcome
    prompt = assistant_prompt(inp)
    for attempt in range(2):
        try:
            reply = (
                backend.start(workdir, prompt)
                if attempt == 0
                else backend.follow_up(workdir, prompt)
            )
        except Exception as exc:  # the SDK's errors too: the chat never waits for a broken call
            if isinstance(exc, AnalyzerError) and exc.usage is not None:
                outcome.usage.append(exc.usage)
            outcome.problem = f"ИИ недоступен: {exc}"
            return outcome
        outcome.usage.append(reply.usage)
        try:
            request, problems = check_request(parse_request(reply.envelope), inp.brief)
        except AssistantError as exc:
            outcome.problem = f"ответ ИИ не разобран: {exc}"
            return outcome
        bad_forward = aa.forward_problems(request.forward, inp.brief.ids)
        if not problems and (not bad_forward or attempt == 1):
            if bad_forward:
                request = without_forward(request)
            if request.kind == ANSWER:
                answer(make_answer, inp, request, outcome, workdir)
            elif request.kind in TALK:
                outcome.answer = aa.Answer("other", (), request.reply, request.forward)
            else:
                outcome.request = request
            if bad_forward:
                outcome.problem = "; ".join(x for x in [*bad_forward, outcome.problem] if x)
            return outcome
        problems += bad_forward
        outcome.problem = "; ".join(problems)
        prompt = retry_prompt(problems)
    return outcome


def answer(
    make_answer: Callable[[], Backend] | None,
    inp: AssistantInput,
    request: Request,
    outcome: Outcome,
    workdir: Path,
) -> None:
    """Answer a question the first call read (assistant_answer.respond) into outcome."""
    done = aa.respond(
        make_answer,
        aa.Question(
            topic=request.topic,
            refs=request.refs,
            needs_reasoning=request.needs_reasoning,
            draft=request.reply,
            about=inp.about,
            forward=request.forward,
            cards=inp.cards,
            thread=_thread(inp),
            brief=inp.brief.text(),
            ids=frozenset(inp.brief.ids),
            variant=inp.variant,
            personal_rule=PERSONAL_RULE if inp.personal else "",
        ),
        workdir,
    )
    outcome.usage += done.usage
    outcome.answer, outcome.unsure, outcome.problem = done.answer, done.unsure, done.problem
    outcome.topic = request.topic


def make_assistant_backend(
    kind: str, model: str = DEFAULT_MODEL, effort: str = DEFAULT_EFFORT
) -> Callable[[], Backend]:
    """A new backend per run: claude-code — subscription (development), api — key. No sources,
    its own rules and schema, a small answer. By a key only a model with a known price: the spend
    limits count dollars (db/assistant_limits.py)."""
    if kind == "api" and model not in PRICES:
        raise ValueError(
            f"нет цены модели {model} в PRICES: лимиты расхода не работают; "
            f"есть {', '.join(PRICES)}"
        )
    if kind == "claude-code":
        return lambda: ClaudeCodeBackend(
            model=model,
            effort=effort,
            max_budget_usd=0.5,
            schema=SCHEMA,
            sources=False,
            system=PROMPT,
        )
    if kind == "api":
        return lambda: ApiBackend(
            model=model, effort=effort, max_tokens=4000, schema=SCHEMA, sources=False, system=PROMPT
        )
    raise ValueError(f"ассистент: claude-code | api, а не {kind}")
