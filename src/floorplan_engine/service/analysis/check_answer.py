"""The answer check (docs/question-threads.md, «Проверка ответа ИИ»): the studio accepted a message
of a question thread as the answer; the model decides whether it answers the question and, if it
does, patches the stage YAML by it. The rules are in analyzer_prompt.md, «Проверка ответа».

No database here: the service (service/answer_check.py) gathers the input (CheckInput), this
module makes the prompt, parses the envelope (parse_verdict) and makes the backends — the same
ones as the analyzer (llm_backends: `claude -p` by subscription or the API by key), with their own
JSON schema, without the sources and with only the sections of the rules the task needs
(check_system, note_system). The core checks what comes back, as after a round.

The edit by a note on a sheet (docs/notes-mode.md, «Правка ИИ») is a second task of the same
kind: the studio accepted a message of a note, the model changes electrical.yaml by it
(analyzer_prompt.md, «Правка по заметке»). The same envelope, but an unsatisfied verdict has a
`question` to the note's author instead of a follow-up question (NoteInput, note_prompt,
parse_note_verdict, NOTE_SCHEMA). A general thread (a message to the studio without a place on the
drawing, decision 2026-12-15) is the same task without an anchor (NoteInput.anchored false): the
prompt says so and gives no element.
"""

from __future__ import annotations

import json
from collections.abc import Callable
from dataclasses import dataclass, field
from typing import Any

import yaml

from floorplan_engine.model.furniture import FURNITURE_FILE
from floorplan_engine.model.plumbing import PLUMBING_FILE
from floorplan_engine.service.analysis import prompt_sections as sections
from floorplan_engine.service.analysis.llm_backends import (
    DEFAULT_EFFORT,
    DEFAULT_MODEL,
    ApiBackend,
    Backend,
    ClaudeCodeBackend,
)
from floorplan_engine.validation.issues import ELECTRICAL_FILE, ROOM_FILE

TASK = "Проверка ответа"  # the first words of the prompt: the section of the rules
NOTE_TASK = "Правка по заметке"
# The anchor line of a general thread: the rules (analyzer_prompt.md) say what to do without one
NO_ANCHOR = "нет — общее сообщение студии, без места на чертеже"
VERDICTS = ("satisfied", "unsatisfied")
AUDIENCES = ("studio", "client", "installer")
SEVERITIES = ("critical", "major", "minor")
STAGES = ("plan", "electrical", "furniture", "lighting", "power", "wiring", "plumbing")
CHECK_FILES = (ROOM_FILE, ELECTRICAL_FILE, PLUMBING_FILE, FURNITURE_FILE)
# The model files shown for a question of a stage and written by its answer; room.yaml is the
# ground every stage refers to
STAGE_FILES: dict[str, tuple[str, ...]] = {
    "plan": (ROOM_FILE,),
    "electrical": (ROOM_FILE, ELECTRICAL_FILE),
    "lighting": (ROOM_FILE, ELECTRICAL_FILE),
    "power": (ROOM_FILE, ELECTRICAL_FILE),
    "wiring": (ROOM_FILE, ELECTRICAL_FILE),
    "panel": (ROOM_FILE, ELECTRICAL_FILE),
    "furniture": (ROOM_FILE, FURNITURE_FILE),
    "plumbing": (ROOM_FILE, PLUMBING_FILE),
}

_FOLLOWUP: dict[str, Any] = {
    "type": "object",
    "properties": {
        "text": {"type": "string"},
        "audience": {"type": "string", "enum": list(AUDIENCES)},
        "severity": {"type": "string", "enum": list(SEVERITIES)},
        "stage": {"type": "string", "enum": list(STAGES)},
    },
    "required": ["text"],
    "additionalProperties": False,
}
CHECK_SCHEMA: dict[str, Any] = {
    "type": "object",
    "properties": {
        "verdict": {"type": "string", "enum": list(VERDICTS)},
        "reason": {"type": "string"},
        "changes": {"type": "array", "items": {"type": "string"}},
        "files": {
            "type": "array",
            "items": {
                "type": "object",
                "properties": {
                    "name": {"type": "string", "enum": list(CHECK_FILES)},
                    "content": {"type": "string"},
                },
                "required": ["name", "content"],
                "additionalProperties": False,
            },
        },
        "followup": {"anyOf": [{"type": "null"}, _FOLLOWUP]},
    },
    "required": ["verdict", "reason", "changes", "files", "followup"],
    "additionalProperties": False,
}


# A note changes the points and their links: electrical.yaml; the plan is shown, not written
NOTE_FILES = (ELECTRICAL_FILE,)
NOTE_SHOWN = (ROOM_FILE, ELECTRICAL_FILE)
NOTE_SCHEMA: dict[str, Any] = {
    "type": "object",
    "properties": {
        "verdict": {"type": "string", "enum": list(VERDICTS)},
        "reason": {"type": "string"},
        "changes": {"type": "array", "items": {"type": "string"}},
        "files": {
            "type": "array",
            "items": {
                "type": "object",
                "properties": {
                    "name": {"type": "string", "enum": list(NOTE_FILES)},
                    "content": {"type": "string"},
                },
                "required": ["name", "content"],
                "additionalProperties": False,
            },
        },
        "question": {"anyOf": [{"type": "null"}, {"type": "string"}]},
    },
    "required": ["verdict", "reason", "changes", "files", "question"],
    "additionalProperties": False,
}


class CheckError(ValueError):
    """The model's answer cannot be used: the message is for the thread, in Russian."""


@dataclass(frozen=True)
class Said:
    """A message of the thread as the model sees it."""

    author: str  # user | analyzer | system
    role: str  # the author's project role, "" — not known
    label: str
    text: str
    accepted: bool = False


@dataclass(frozen=True)
class Earlier:
    """An unresolved thread before this one: its question and the answer accepted there."""

    question: str
    answer: str


@dataclass(frozen=True)
class CheckInput:
    qid: str
    stage: str | None
    audience: str
    text: str
    target: str | None
    assumption: Any
    messages: list[Said]
    accepted: str
    earlier: list[Earlier] = field(default_factory=list)
    files: dict[str, str] = field(default_factory=dict)  # the stage's model files (STAGE_FILES)
    errors: list[str] = field(default_factory=list)  # the check of the current model

    @property
    def writable(self) -> tuple[str, ...]:
        return stage_files(self.stage)


@dataclass(frozen=True)
class Followup:
    text: str
    audience: str | None = None
    severity: str | None = None
    stage: str | None = None


@dataclass(frozen=True)
class Verdict:
    satisfied: bool
    reason: str
    changes: list[str]
    files: dict[str, str]
    followup: Followup | None = None
    question: str | None = None  # a note: the question to its author when not satisfied


@dataclass(frozen=True)
class NoteInput:
    """A note the studio accepted: its anchor, its thread and the model (NOTE_SHOWN). A general
    thread has no number and no anchor (empty key, sheet and click)."""

    number: int  # 0 — a general thread
    author: str  # the side of the note's author: studio | client | installer
    anchor_key: str  # point:<id> | wall:<room>.<wall>; "" — a general thread
    anchor_sheet: str
    anchor_at: dict[str, Any]
    messages: list[Said]
    accepted: str
    files: dict[str, str] = field(default_factory=dict)
    errors: list[str] = field(default_factory=list)
    # The change requests the client confirmed in the chat, oldest first (docs/ai-agents.md,
    # agent 1): a hint for the edit, the rules of the prompt come first
    requests: list[dict[str, Any]] = field(default_factory=list)

    @property
    def writable(self) -> tuple[str, ...]:
        return NOTE_FILES

    @property
    def element(self) -> str:
        return note_element(self.files, self.anchor_key)

    @property
    def anchored(self) -> bool:
        """A note on an element; false — a general thread: no place on the drawing."""
        return bool(self.anchor_key)


def stage_files(stage: str | None) -> tuple[str, ...]:
    return STAGE_FILES.get(stage or "", CHECK_FILES)


def who(m: Said) -> str:
    if m.author == "analyzer":
        return "ИИ"
    if m.author == "system":
        return "система"
    who = ", ".join(x for x in (m.label, m.role) if x)
    return who or "участник"


def check_system(inp: CheckInput) -> str:
    """The rules of a check (prompt_sections): the general ones, the sections of the files the
    stage may change, intake.yaml (the follow-up question) and «Проверка ответа»."""
    return sections.system_prompt(sections.Need(sections.CHECK, frozenset(inp.writable)))


def note_system() -> str:
    """The rules of an edit by a note: the general ones, room.yaml, electrical.yaml and «Правка
    по заметке»."""
    return sections.system_prompt(sections.Need(sections.NOTE, frozenset(NOTE_FILES)))


def check_prompt(inp: CheckInput) -> str:
    """The first message of a check: the question, the thread, the accepted answer, the earlier
    threads of the chain, the stage's model and its errors."""
    question = [f"id: {inp.qid}", f"этап: {inp.stage or '—'}", f"адресат: {inp.audience}"]
    question.append(f"текст: {inp.text}")
    if inp.target:
        question.append(f"target: {inp.target}")
    if inp.assumption is not None:
        question.append(f"assumption: {inp.assumption}")
    parts = [f"{TASK}.", "Вопрос:\n" + "\n".join(question)]
    if inp.earlier:
        lines = [f"- вопрос: {e.question}\n  принятый ответ: {e.answer}" for e in inp.earlier]
        parts.append("Предыдущие треды цепочки (ответ не закрыл вопрос):\n" + "\n".join(lines))
    said = [
        f"- [{who(m)}]{' (принято студией)' if m.accepted else ''}: {m.text}" for m in inp.messages
    ]
    parts.append("Сообщения треда, по порядку:\n" + ("\n".join(said) or "- нет"))
    parts.append(f"Принятый ответ:\n{inp.accepted}")
    parts.append(f"Файлы, которые можно менять: {', '.join(inp.writable)}.")
    if inp.files:
        parts.append("Текущая модель:")
        parts += [f"--- {name}\n{text}" for name, text in inp.files.items()]
    else:
        parts.append("Файлов этапа в модели нет.")
    if inp.errors:
        parts.append("Ошибки проверки текущей модели (до ответа):\n" + "\n".join(inp.errors))
    return "\n\n".join(parts)


def _rows(data: Any, key: str) -> list[dict[str, Any]]:
    rows = data.get(key) if isinstance(data, dict) else None
    return [r for r in rows if isinstance(r, dict)] if isinstance(rows, list) else []


def _load(text: str | None) -> Any:
    try:
        return yaml.safe_load(text or "")
    except yaml.YAMLError:
        return None


def note_element(files: dict[str, str], key: str) -> str:
    """The YAML of a note's element: a point whole; a wall with its points and LED strips. ""
    — the model has no such element (removed, renamed)."""
    kind, _, rest = key.partition(":")
    electrical = _load(files.get(ELECTRICAL_FILE))
    found: dict[str, Any] = {}
    if kind == "point":
        found = {"points": [p for p in _rows(electrical, "points") if p.get("id") == rest]}
    elif kind == "wall" and "." in rest:
        room_id, wall_id = rest.rsplit(".", 1)
        room = next(
            (r for r in _rows(_load(files.get(ROOM_FILE)), "rooms") if r.get("id") == room_id),
            None,
        )
        wall = next((w for w in _rows(room, "walls") if w.get("id") == wall_id), None)
        if wall is not None:
            on = [
                r
                for r in _rows(electrical, "points")
                if r.get("room") == room_id and r.get("wall") == wall_id
            ]
            strips = [
                r
                for r in _rows(electrical, "led_strips")
                if r.get("room") == room_id and r.get("wall") == wall_id
            ]
            found = {"room": room_id, "wall": wall, "points": on}
            if strips:
                found["led_strips"] = strips
    if not any(found.get(k) for k in ("points", "wall")):
        return ""
    return yaml.safe_dump(found, allow_unicode=True, sort_keys=False)


def _where(at: dict[str, Any]) -> str:
    if "plan" in at:
        x, y = at["plan"]
        return f"на плане x = {x:g}, y = {y:g} мм модели"
    return (
        f"на стене {at.get('wall')}: {at.get('x', 0):g} мм от левого угла, "
        f"{at.get('y', 0):g} мм от пола"
    )


def note_prompt(inp: NoteInput) -> str:
    """The first message of a note's edit: the note, its anchor and the element, the thread, the
    accepted message, the model and its errors."""
    if inp.anchored:
        about = [
            f"номер: {inp.number}",
            f"автор: {inp.author}",
            f"якорь: {inp.anchor_key}",
            f"лист: {inp.anchor_sheet}",
            f"место нажатия: {_where(inp.anchor_at)}",
        ]
    else:
        about = [f"автор: {inp.author}", f"якорь: {NO_ANCHOR}"]
    parts = [f"{NOTE_TASK}.", "Заметка:\n" + "\n".join(about)]
    # A general thread has no element: where to change comes from the messages alone
    element = inp.element if inp.anchored else None
    if element:
        parts.append(f"Элемент в модели:\n{element}")
    elif element is not None:
        parts.append("Элемента в модели нет: его удалили или переименовали.")
    if inp.requests:
        shown = [{k: r.get(k) for k in ("summary", "changes")} for r in inp.requests]
        several = (
            " Заявок несколько, по порядку, ни одна ещё не внесена: внеси все. Более поздняя про "
            "то же самое заменяет раннюю, а не складывается с ней; неясно, замена это или "
            "добавка, — вопрос автору."
            if len(shown) > 1
            else ""
        )
        parts.append(
            "Заявки ассистента, подтверждены заказчиком (подсказка: правила главнее, неясное — "
            f"вопрос автору).{several}\n" + json.dumps(shown, ensure_ascii=False, indent=1)
        )
    said = [
        f"- [{who(m)}]{' (принято студией)' if m.accepted else ''}: {m.text}" for m in inp.messages
    ]
    parts.append("Сообщения заметки, по порядку:\n" + ("\n".join(said) or "- нет"))
    parts.append(f"Принятое сообщение:\n{inp.accepted}")
    parts.append(f"Файлы, которые можно менять: {', '.join(inp.writable)}.")
    if inp.files:
        parts.append("Текущая модель:")
        parts += [f"--- {name}\n{text}" for name, text in inp.files.items()]
    if inp.errors:
        parts.append("Ошибки проверки текущей модели (до правки):\n" + "\n".join(inp.errors))
    return "\n\n".join(parts)


def retry_prompt(problems: list[str]) -> str:
    return (
        "Проверка модели с твоими файлами нашла новые ошибки. Исправь их и верни ответ целиком "
        "(те же поля, файлы — полностью):\n" + "\n".join(f"- {p}" for p in problems)
    )


def _envelope(raw: Any) -> dict[str, Any]:
    if isinstance(raw, str):
        try:
            raw = json.loads(raw)
        except json.JSONDecodeError as exc:
            raise CheckError("ответ ИИ — не JSON") from exc
    if not isinstance(raw, dict):
        raise CheckError("ответ ИИ — не объект JSON")
    return raw


def _choice(value: Any, allowed: tuple[str, ...]) -> str | None:
    return value if isinstance(value, str) and value in allowed else None


def _followup(raw: Any) -> Followup | None:
    if not isinstance(raw, dict):
        return None
    text = str(raw.get("text") or "").strip()
    if not text:
        return None
    return Followup(
        text,
        _choice(raw.get("audience"), AUDIENCES),
        _choice(raw.get("severity"), SEVERITIES),
        _choice(raw.get("stage"), STAGES),
    )


def parse_verdict(raw: Any) -> Verdict:
    """The check envelope: a verdict, why, what changed and the files; an unsatisfied verdict needs
    a follow-up question. An unknown audience, severity or stage of the follow-up is dropped (the
    old question's is taken); a file outside CHECK_FILES makes the answer unusable."""
    data = _envelope(raw)
    verdict = data.get("verdict")
    if verdict not in VERDICTS:
        raise CheckError(f"ответ ИИ: verdict — {' | '.join(VERDICTS)}, а не {verdict!r}")
    files = _files(data, CHECK_FILES, "проверке ответа")
    changes = [str(c) for c in data.get("changes") or [] if str(c).strip()]
    followup = _followup(data.get("followup"))
    satisfied = verdict == "satisfied"
    if not satisfied and followup is None:
        raise CheckError("ответ ИИ: не закрывает вопрос, но нового вопроса (followup) нет")
    return Verdict(
        satisfied,
        str(data.get("reason") or "").strip(),
        changes if satisfied else [],
        files if satisfied else {},
        None if satisfied else followup,
    )


def _files(data: dict[str, Any], allowed: tuple[str, ...], what: str) -> dict[str, str]:
    files: dict[str, str] = {}
    for f in data.get("files") or []:
        if not isinstance(f, dict) or not isinstance(f.get("content"), str):
            raise CheckError("ответ ИИ: в files нужны name и content")
        name = f.get("name")
        if name not in allowed:
            raise CheckError(f"ответ ИИ: файл {name!r} в {what} не пишется")
        files[str(name)] = f["content"]
    return files


def parse_note_verdict(raw: Any) -> Verdict:
    """The envelope of a note's edit: as parse_verdict, but an unsatisfied verdict needs a
    `question` to the author; only NOTE_FILES are written."""
    data = _envelope(raw)
    verdict = data.get("verdict")
    if verdict not in VERDICTS:
        raise CheckError(f"ответ ИИ: verdict — {' | '.join(VERDICTS)}, а не {verdict!r}")
    files = _files(data, NOTE_FILES, "правке по заметке")
    changes = [str(c) for c in data.get("changes") or [] if str(c).strip()]
    question = str(data.get("question") or "").strip() or None
    satisfied = verdict == "satisfied"
    if not satisfied and question is None:
        raise CheckError("ответ ИИ: правки нет, но и вопроса автору (question) нет")
    return Verdict(
        satisfied,
        str(data.get("reason") or "").strip(),
        changes if satisfied else [],
        files if satisfied else {},
        question=None if satisfied else question,
    )


def make_check_backend(
    kind: str,
    model: str = DEFAULT_MODEL,
    effort: str = DEFAULT_EFFORT,
    schema: dict[str, Any] | None = None,
) -> Callable[[], Backend]:
    """A new backend for every check (it holds the conversation): claude-code — subscription,
    api — key. No sources: the thread and the model are the whole input. schema — the envelope:
    CHECK_SCHEMA by default, NOTE_SCHEMA for the edits by notes."""
    shape = schema or CHECK_SCHEMA
    if kind == "claude-code":
        return lambda: ClaudeCodeBackend(
            model=model, effort=effort, max_budget_usd=2.0, schema=shape, sources=False
        )
    if kind == "api":
        return lambda: ApiBackend(
            model=model, effort=effort, max_tokens=32000, schema=shape, sources=False
        )
    raise ValueError(f"проверка ответа: claude-code | api, а не {kind}")
