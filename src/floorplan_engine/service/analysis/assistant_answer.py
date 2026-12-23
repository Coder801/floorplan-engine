"""Answers of the chat assistant to questions about the drawing and the mounting
(docs/assistant-answers.md, step 1): the data a model answers from and what the code checks.

The first call (Haiku, assistant.py) reads the message: a question is the envelope `kind =
answer` with `topic`, `refs` and `needs_reasoning`. A simple question about the drawing it answers
itself from the brief and the selected object's card; a «почему» about the drawing and every
general question about mounting go to the second call (Sonnet, `make_answer_backend`) with the
cards of the objects (`objects` of the latest build's .epd), their way up to the panel (`chains`),
the group's panel card, the project's wiring variant and the client-facing knowledge file
(assistant_knowledge.md). Prices are hidden (PRICES.shown = false): a question about the estimate
is not answered yet, it goes to the studio.

The code trusts no answer: `refs` are kept only if the build has a card of the object
(`filter_refs`), a reply with an internal name (`QF3`, `wire_12`, `point:…`, `YAML`) goes back to
the model once (`internals`), an answer without data under it — «уточню у студии».

Pure functions, no database; the rules of both calls — assistant_prompt.md.
"""

from __future__ import annotations

import json
import re
from collections.abc import Callable, Iterable
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, cast

from floorplan_engine.model.schema.variant import ElectricalMode, mode_conduit, mode_path
from floorplan_engine.service.analysis import quick_replies as qr
from floorplan_engine.service.analysis.assistant_brief import yaml_mapping
from floorplan_engine.service.analysis.llm_backends import (
    PRICES,
    AnalyzerError,
    ApiBackend,
    Backend,
    ClaudeCodeBackend,
    Usage,
)

HERE = Path(__file__).parent
PROMPT_TEXT = (HERE / "assistant_prompt.md").read_text(encoding="utf-8")
KNOWLEDGE = (HERE / "assistant_knowledge.md").read_text(encoding="utf-8")
ANSWER_SECTION = "Ответ по данным (второй вызов)"  # the heading of the second call's rules
ANSWER_SHARED = ("Правила",)  # sections both calls need

TOPICS = ("drawing", "estimate", "mounting", "other")
ANSWERED = ("drawing", "mounting")  # the estimate waits for the prices (step 3 of the plan)
DEFAULT_ANSWER_MODEL = "claude-sonnet-5-5"  # SHTROBA_ASSISTANT_ANSWER_MODEL
ANSWER_EFFORT = "low"
ANSWER_MAX_TOKENS = 3000  # the ceiling of one second call by a key (thinking counts too)
ANSWER_BUDGET_USD = 0.3  # the same by the subscription (`claude -p --max-budget-usd`)
MAX_CARDS = 14  # object cards in the second call's context
MAX_ROWS = 12  # rows of one card

ANSWER_SCHEMA: dict[str, Any] = {
    "type": "object",
    "properties": {
        "known": {"type": "boolean"},
        "reply": {"type": "string"},
        "refs": {"type": "array", "items": {"type": "string"}},
    },
    "required": ["known", "reply", "refs"],
    "additionalProperties": False,
}

# What a reply must not show (assistant_prompt.md, rule 4): ids of groups, lines and boxes, keys
# of objects, the file format
INTERNAL = re.compile(
    r"\bQF\d|\bwire_|\bbox_|\bYAML\b|\byaml\b|\bid\b|\bID\b"
    r"|\b(?:point|wire|box|vbox|lane|device|room|wall|board|led_strip|zone|opening):[\w.]"
)


class AnswerError(ValueError):
    """The second call's answer has the wrong shape."""


@dataclass(frozen=True)
class Answer:
    """What the assistant answered: the topic, the objects it is about (keys of the build's
    cards, for «Показать на чертеже») and the text for the chat."""

    topic: str
    refs: tuple[str, ...]
    reply: str

    def to_meta(self) -> dict[str, Any]:
        return {"topic": self.topic, "refs": list(self.refs)}


@dataclass(frozen=True)
class Reasoned:
    """The second call's envelope: known — the data answer the question; else «уточню у
    студии»."""

    known: bool
    reply: str
    refs: tuple[str, ...]


# --- The prompts ----------------------------------------------------------------------------


def _sections(text: str) -> tuple[str, dict[str, str]]:
    """The text before the first `## ` heading and the sections by heading (with the heading)."""
    parts = re.split(r"(?m)^## ", text)
    found: dict[str, str] = {}
    for part in parts[1:]:
        heading = part.split("\n", 1)[0].strip()
        found[heading] = "## " + part.rstrip() + "\n"
    return parts[0], found


def first_prompt(text: str = PROMPT_TEXT) -> str:
    """The first call's system prompt: assistant_prompt.md without the second call's section."""
    intro, sections = _sections(text)
    return intro + "\n".join(v for k, v in sections.items() if k != ANSWER_SECTION)


def answer_system(text: str = PROMPT_TEXT, knowledge: str = KNOWLEDGE) -> str:
    """The second call's system prompt: the role, the common rules, its own section and the
    knowledge file — the same text every call, a stable prefix for prompt caching."""
    intro, sections = _sections(text)
    kept = [sections[k] for k in (*ANSWER_SHARED, ANSWER_SECTION) if k in sections]
    return intro + "\n".join(kept) + "\n# Справочник для заказчика\n\n" + knowledge


# --- The data under an answer --------------------------------------------------------------


def _card_lines(key: str, card: dict[str, Any]) -> list[str]:
    title = str(card.get("title") or "").strip()
    rows = [
        f"{r[0]}: {r[1]}"
        for r in (card.get("rows") or [])[:MAX_ROWS]
        if isinstance(r, list | tuple) and len(r) == 2
    ]
    return [f"- {key} «{title}»" + (": " + "; ".join(rows) if rows else "")]


def object_context(cards: qr.Cards | None, keys: Iterable[str], chain: bool = True) -> str:
    """The cards of the objects, each followed by its way to the panel (`chains`, cards of the
    lines and boxes on it) and its group's panel card; at most MAX_CARDS cards. "" — none."""
    if cards is None:
        return ""
    shown: list[str] = []
    lines: list[str] = []

    def add(key: str) -> None:
        card = cards.objects.get(key)
        if card is None or key in shown or len(shown) >= MAX_CARDS:
            return
        shown.append(key)
        lines.extend(_card_lines(key, card))

    for raw in keys:
        key = qr.object_key(raw)
        if key not in cards.objects:
            continue
        add(key)
        way = [k for k in cards.chains.get(key, []) if k != key] if chain else []
        if way:
            lines.append(f"  путь до щита ({key}): " + " → ".join(way))
            for k in way:
                add(k)
        group = qr.card_group(cards.objects[key])
        if group:
            add(f"device:{group}")
    return "\n".join(lines)


def filter_refs(refs: Iterable[str], cards: qr.Cards | None) -> tuple[str, ...]:
    """The keys of objects the build has a card of, as cards are keyed, without repeats; the
    others are dropped (the model may name what is not drawn)."""
    if cards is None:
        return ()
    kept: list[str] = []
    for raw in refs:
        key = qr.object_key(raw.strip())
        if key in cards.objects and key not in kept:
            kept.append(key)
    return tuple(kept)


def internals(text: str, ids: Iterable[str] = ()) -> list[str]:
    """Internal names in a reply: `QF3`, `wire_`, object keys, `YAML`, and the model's ids with
    an underscore (`k_sock_5`); empty — the reply may be shown."""
    found = [m.group(0) for m in INTERNAL.finditer(text)]
    words = set(re.findall(r"[\w]+", text))
    found += sorted(i for i in ids if "_" in i and i in words)
    return found


# How the project's wiring variant reads for the model (docs/wiring-variants.md)
MODES = {
    "economy": "эконом — меньше автоматов, самые короткие трассы",
    "standard": "стандарт — свет и розетки каждого помещения своими группами, прямые углы",
    "proper": "премиум — как стандарт, плюс гофра на потолке и всё по правильному",
}
ROUTES = {"ceiling": "по потолку", "floor": "по полу, в стяжке (свет — всё равно по потолку)"}
DISTRIBUTIONS = {
    "boxes": "через распаечные коробки",
    "loop": "розетки шлейфом через подрозетники, без коробок",
}
PATHS = {
    "right": "под прямыми углами",
    "shortest": "кратчайшим путём",
    "axes": "под прямыми углами по осям помещения: коробки на одной линии, от неё к спускам",
}
CONDUITS = {
    "none": "без гофры (по полу гофра всегда)",
    "ceiling": "гофра на потолке",
    "walls": "гофра на потолке и в стенах",
}
LIGHTS = {
    "boxes": "через коробки",
    "chain": "цепочкой без коробок: щит → выключатель → светильники",
}
LEDS = {"room": "у ленты", "board": "в щите, к ленте своя линия 12 В"}
PLASTERS = {"after": "после штукатурки, в штробах", "before": "до штукатурки"}
LOOPS = {"separate": "приход и уход в двух гофрах", "shared": "в одной гофре"}


def variant_text(electrical_yaml: str | None, variant_yaml: str | None) -> str:
    """The wiring variant of the project in words: variant.yaml (chosen in the viewer) over the
    choices of electrical.yaml; what neither says — as the mode gives. Tolerant of broken YAML."""
    chosen = {**yaml_mapping(electrical_yaml), **yaml_mapping(variant_yaml)}

    def pick(name: str, table: dict[str, str], default: str) -> str:
        value = chosen.get(name)
        return table[value] if isinstance(value, str) and value in table else table[default]

    raw_mode = chosen.get("mode")
    mode = cast(ElectricalMode, raw_mode if raw_mode in MODES else "standard")
    return "\n".join(
        [
            f"- раскладка: {MODES[mode]}",
            f"- трасса: {pick('route', ROUTES, 'ceiling')}",
            f"- разводка розеток: {pick('distribution', DISTRIBUTIONS, 'boxes')}",
            f"- форма трассы: {pick('path', PATHS, mode_path(mode))}",
            f"- гофра: {pick('conduit', CONDUITS, mode_conduit(mode))}",
            f"- свет: {pick('light_wiring', LIGHTS, 'boxes')}",
            f"- блоки питания LED: {pick('led_supply', LEDS, 'room')}",
            f"- монтаж кабеля: {pick('plaster', PLASTERS, 'after')}",
            f"- шлейф на спуске в гофре: {pick('loop_conduit', LOOPS, 'separate')}",
        ]
    )


def answer_prompt(
    *,
    thread: str,
    brief: str,
    topic: str,
    about: str,
    refs: Iterable[str],
    cards: qr.Cards | None,
    variant: str,
    draft: str,
    personal_rule: str = "",
) -> str:
    """The second call's message: the question with the thread, the brief, the cards of the
    selected and the named objects with their way to the panel, the wiring variant and what the
    first call drafted."""
    keys = [k for k in (about, *refs) if k]
    objects = object_context(cards, keys)
    parts = [
        f"Вопрос заказчика, тема: {topic}.",
        "Сообщения треда, по порядку (последнее — вопрос):\n" + thread,
        "Сводка проекта (помещения и точки электрики):\n" + brief,
        "Выбранный на чертеже объект: " + (qr.object_key(about) if about else "нет"),
        "Карточки объектов последней сборки (то, что заказчик видит на чертеже):\n"
        + (objects or "- нет: сборки нет или объект не найден"),
        "Вариант проводки проекта:\n" + variant,
    ]
    if draft:
        parts.append("Черновик первого разбора (может быть неполным):\n" + draft)
    if personal_rule:
        parts.append(personal_rule)
    return "\n\n".join(parts)


def answer_retry(problems: list[str]) -> str:
    listed = "\n".join(f"- {p}" for p in problems)
    return f"Ответ не прошёл проверку:\n{listed}\nИсправь и верни конверт заново целиком."


def parse_answer(raw: Any) -> Reasoned:
    if isinstance(raw, str):
        try:
            raw = json.loads(raw)
        except json.JSONDecodeError as exc:
            raise AnswerError("ответ ИИ — не JSON") from exc
    if not isinstance(raw, dict):
        raise AnswerError("ответ ИИ — не объект JSON")
    known, reply, refs = raw.get("known"), raw.get("reply", ""), raw.get("refs", [])
    if not isinstance(known, bool):
        raise AnswerError("known — не да/нет")
    if not isinstance(reply, str):
        raise AnswerError("reply — не строка")
    if not isinstance(refs, list) or not all(isinstance(r, str) for r in refs):
        raise AnswerError("refs — не список строк")
    return Reasoned(known=known, reply=reply.strip(), refs=tuple(refs))


def make_answer_backend(
    kind: str, model: str = DEFAULT_ANSWER_MODEL, effort: str = ANSWER_EFFORT
) -> Callable[[], Backend]:
    """The second call's backend: its own rules (answer_system) and schema, a ceiling per call.
    By a key only a model with a known price, as the first call
    (assistant.make_assistant_backend)."""
    if kind == "api" and model not in PRICES:
        raise ValueError(
            f"нет цены модели {model} в PRICES: лимиты расхода не работают; "
            f"есть {', '.join(PRICES)}"
        )
    system = answer_system()
    if kind == "claude-code":
        return lambda: ClaudeCodeBackend(
            model=model,
            effort=effort,
            max_budget_usd=ANSWER_BUDGET_USD,
            schema=ANSWER_SCHEMA,
            sources=False,
            system=system,
        )
    if kind == "api":
        return lambda: ApiBackend(
            model=model,
            effort=effort,
            max_tokens=ANSWER_MAX_TOKENS,
            schema=ANSWER_SCHEMA,
            sources=False,
            system=system,
        )
    raise ValueError(f"ассистент: claude-code | api, а не {kind}")


# --- One answer: the checks and the second call ---------------------------------------------


@dataclass(frozen=True)
class Question:
    """A question the first call read (assistant.Request, kind = answer) with what the second
    call needs: the selected object, the build's cards, the thread and the brief as text."""

    topic: str
    refs: tuple[str, ...]
    needs_reasoning: bool
    draft: str  # the first call's reply
    about: str = ""
    cards: qr.Cards | None = None
    thread: str = ""
    brief: str = ""
    ids: frozenset[str] = frozenset()  # the model's ids: none of them belongs in a reply
    variant: str = ""
    personal_rule: str = ""


@dataclass
class Responded:
    """The answer (None — the message goes to the studio: unsure — «уточню у студии», else
    «передал студии»), the second call's usage and why there is no answer."""

    answer: Answer | None = None
    unsure: bool = False
    problem: str = ""
    usage: list[Usage] = field(default_factory=list)


def respond(make_answer: Callable[[], Backend] | None, q: Question, workdir: Path) -> Responded:
    """A topic not answered yet (the estimate) or no data under the answer — «уточню у студии»;
    a simple question about the drawing — the first call's reply; a «почему» and every general
    question about mounting (the first call has no knowledge file) — the second call, whose reply
    is checked for internal names and sent back once. A failed second call — «передал студии»;
    make_answer None — no second call, what needs it is «уточню у студии»."""
    done = Responded()
    if q.topic == "other":
        done.problem = "вопрос не о чертеже и не о монтаже"
        return done
    if q.topic not in ANSWERED:
        return _unsure(done, f"тема {q.topic} пока не отвечается")
    refs = filter_refs(q.refs, q.cards) or filter_refs([q.about], q.cards)
    if q.topic == "drawing" and not refs:
        return _unsure(done, "ответ о чертеже без объекта из последней сборки")
    if q.topic == "drawing" and not q.needs_reasoning:
        done.answer = Answer(q.topic, refs, q.draft)
        return done
    if make_answer is None:
        return _unsure(done, "второго вызова нет")
    try:
        backend = make_answer()
    except Exception as exc:
        done.problem = f"ИИ недоступен: {exc}"
        return done
    prompt = answer_prompt(
        thread=q.thread,
        brief=q.brief,
        topic=q.topic,
        about=q.about,
        refs=refs,
        cards=q.cards,
        variant=q.variant,
        draft=q.draft,
        personal_rule=q.personal_rule,
    )
    for attempt in range(2):
        try:
            reply = (
                backend.start(workdir, prompt)
                if attempt == 0
                else backend.follow_up(workdir, prompt)
            )
        except Exception as exc:  # as in assistant.ask: the chat never waits for a broken call
            if isinstance(exc, AnalyzerError) and exc.usage is not None:
                done.usage.append(exc.usage)
            done.problem = f"ИИ недоступен: {exc}"
            return done
        done.usage.append(reply.usage)
        try:
            reasoned = parse_answer(reply.envelope)
        except AnswerError as exc:
            done.problem = f"ответ ИИ не разобран: {exc}"
            return done
        if not reasoned.known:
            return _unsure(done, "в данных нет ответа")
        problems = [] if reasoned.reply else ["reply пустой"]
        shown = internals(reasoned.reply, q.ids)
        if shown:
            problems.append(
                f"reply: внутренние обозначения ({', '.join(shown)}) — называй объекты словами"
            )
        if not problems:
            found = filter_refs(reasoned.refs, q.cards) or refs
            done.answer, done.problem = Answer(q.topic, found, reasoned.reply), ""
            return done
        done.problem = "; ".join(problems)
        prompt = answer_retry(problems)
    return done


def _unsure(done: Responded, problem: str) -> Responded:
    done.unsure, done.problem = True, problem
    return done
