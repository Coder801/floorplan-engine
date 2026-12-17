"""The chat assistant, agent 1 (docs/ai-agents.md): it reads what the client writes in a general
thread and turns it into a change request — JSON with the changes and a short «Понял так…» for
the chat. It changes nothing: the request waits for the client's «Да» and the studio's «Принять»,
then agent 2 (the edit by a note, check_answer.py) patches the model and the core checks it.

No database here, as in check_answer.py: the service gathers the input (AssistantInput), this
module makes the prompt, parses the envelope (parse_request) and checks its references against the
project (ProjectBrief); `ask` runs one call with one retry. The model sees a brief of the project,
not the YAML: a cheap model (Haiku) reads less and names only ids that exist. The rules —
assistant_prompt.md, the system prompt of this task alone.
"""

from __future__ import annotations

import json
from collections.abc import Callable
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

import yaml

from floorplan_engine.model.schema.electrical import PointType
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
PROMPT = (Path(__file__).parent / "assistant_prompt.md").read_text(encoding="utf-8")
DEFAULT_MODEL = "claude-haiku-5-5"  # docs/ai-agents.md; the service takes ASSISTANT_MODEL
KINDS = ("modification", "clarification", "other")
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
# «Мой ремонт» has no studio: the operator decides (decision 2026-12-17)
FORWARDED_PERSONAL = "Передал специалисту, ответят здесь."
PERSONAL_RULE = (
    "Это личный проект заказчика: студии нет, решения принимает специалист. В ответе говори "
    f"«специалист», а не «студия»; вместо «{FORWARDED}» — «{FORWARDED_PERSONAL}»"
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
        "reply": {"type": "string"},
    },
    "required": ["kind", "summary", "changes", "clarify", "reply"],
    "additionalProperties": False,
}


class AssistantError(ValueError):
    """The model's answer has the wrong shape: it cannot be used at all."""


# --- The project as the model sees it ------------------------------------------------------


@dataclass(frozen=True)
class PointBrief:
    id: str
    type: str
    note: str = ""
    group: str = ""


@dataclass(frozen=True)
class RoomBrief:
    id: str
    name: str
    zones: tuple[str, ...] = ()
    points: tuple[PointBrief, ...] = ()


@dataclass(frozen=True)
class ProjectBrief:
    """Rooms with their points and the panel groups: what the client can mean by words."""

    rooms: tuple[RoomBrief, ...]
    groups: dict[str, str] = field(default_factory=dict)  # QF3 -> «Розетки кухні»

    @classmethod
    def from_files(cls, files: dict[str, str]) -> ProjectBrief:
        """From room.yaml and electrical.yaml as text. Tolerant: a model with errors still has
        rooms and points to talk about; what cannot be read is left out."""
        plan = _yaml(files.get("room.yaml"))
        electrical = _yaml(files.get("electrical.yaml"))
        points: dict[str, list[PointBrief]] = {}
        for p in _list(electrical.get("points")):
            if isinstance(p.get("id"), str) and isinstance(p.get("room"), str):
                points.setdefault(p["room"], []).append(
                    PointBrief(
                        id=p["id"],
                        type=str(p.get("type", "")),
                        note=str(p.get("note") or ""),
                        group=str(p.get("group") or ""),
                    )
                )
        rooms = tuple(
            RoomBrief(
                id=r["id"],
                name=str(r.get("name") or r["id"]),
                zones=tuple(str(z["name"]) for z in _list(r.get("zones")) if z.get("name")),
                points=tuple(points.get(r["id"], [])),
            )
            for r in _list(plan.get("rooms"))
            if isinstance(r.get("id"), str)
        )
        raw_groups = electrical.get("groups")
        groups = {
            str(k): str((v or {}).get("name") or "") if isinstance(v, dict | None) else ""
            for k, v in (raw_groups.items() if isinstance(raw_groups, dict) else [])
        }
        return cls(rooms=rooms, groups=groups)

    @property
    def room_ids(self) -> set[str]:
        return {r.id for r in self.rooms}

    def point_room(self, point_id: str) -> str | None:
        for room in self.rooms:
            if any(p.id == point_id for p in room.points):
                return room.id
        return None

    def names(self, room: str | None, target: str | None) -> dict[str, str]:
        """What a person reads instead of the ids of a change: the room's name, the note of the
        point or the name of the group (empty — none)."""
        point = next((p for r in self.rooms for p in r.points if p.id == target), None)
        return {
            "room_name": next((r.name for r in self.rooms if r.id == room), ""),
            "target_note": point.note if point else self.groups.get(target or "", ""),
        }

    def text(self) -> str:
        lines: list[str] = []
        for room in self.rooms:
            zones = f" (зоны: {', '.join(room.zones)})" if room.zones else ""
            lines.append(f"- {room.id} — {room.name}{zones}")
            for p in room.points:
                extra = ", ".join(x for x in (p.note, p.group) if x)
                lines.append(f"    - {p.id}: {p.type}{f' ({extra})' if extra else ''}")
            if not room.points:
                lines.append("    - точек нет")
        if self.groups:
            lines.append("Группы щита:")
            lines += [f"- {k}{f' — {v}' if v else ''}" for k, v in self.groups.items()]
        return "\n".join(lines) or "- помещений нет"


def _yaml(text: str | None) -> dict[str, Any]:
    if not text:
        return {}
    try:
        data = yaml.safe_load(text)
    except yaml.YAMLError:
        return {}
    return data if isinstance(data, dict) else {}


def _list(value: Any) -> list[dict[str, Any]]:
    return [x for x in value if isinstance(x, dict)] if isinstance(value, list) else []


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


def forwarded(personal: bool) -> str:
    return FORWARDED_PERSONAL if personal else FORWARDED


def _clip(text: str) -> str:
    text = text.strip()
    return text if len(text) <= MAX_TEXT else text[:MAX_TEXT] + " […обрезано]"


def assistant_prompt(inp: AssistantInput) -> str:
    said = [f"- [{who(m)}]: {_clip(m.text)}" for m in inp.messages[-MAX_MESSAGES:]]
    parts = [
        f"{TASK}.",
        "Сводка проекта (помещения и точки электрики):\n" + inp.brief.text(),
        "Сообщения треда, по порядку (последнее — новое):\n" + ("\n".join(said) or "- нет"),
    ]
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
    return Request(
        kind=kind,
        summary=_text(raw.get("summary", ""), "summary"),
        changes=tuple(_change(c, n) for n, c in enumerate(changes)),
        clarify=tuple(q for q in (_text(c, "clarify[]") for c in clarify) if q),
        reply=_text(raw.get("reply", ""), "reply"),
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
    if request.kind == "other" and (fixed or request.clarify):
        problems.append("kind = other — changes и clarify должны быть пустыми")
    if not request.reply:
        problems.append("reply пустой")
    checked = Request(
        kind=request.kind,
        summary=request.summary,
        changes=tuple(fixed),
        clarify=request.clarify,
        reply=request.reply,
    )
    return checked, problems


def _with_room(c: Change, room: str | None) -> Change:
    if room == c.room:
        return c
    return Change(**{**c.to_dict(), "room": room})


# --- One run: a call and at most one retry --------------------------------------------------


@dataclass
class Outcome:
    """What the service writes: the request (None — forward the message to the studio as is),
    the calls' usage and why the assistant gave up."""

    request: Request | None
    usage: list[Usage] = field(default_factory=list)
    problem: str = ""
    personal: bool = False

    @property
    def reply(self) -> str:
        return self.request.reply if self.request else forwarded(self.personal)


def ask(make: Callable[[], Backend], inp: AssistantInput, workdir: Path) -> Outcome:
    """Ask the model; problems against the project are sent back once. A failed call, a broken
    envelope or a second bad request is not an error for the chat: the message goes to the
    studio without a request (docs/assistant-chat.md, decision 5)."""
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
        if not problems:
            outcome.request = request
            return outcome
        outcome.problem = "; ".join(problems)
        prompt = retry_prompt(problems)
    return outcome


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
