"""Plain chat questions about a selected object answered without the AI (docs/automation-plan.md,
step 7; docs/assistant-answers.md, «Ответ без ИИ»). The client selected an object on a sheet and
asked one short factual question about it; the answer is read from the object's card in the
latest build's .epd (`objects`: what the viewer shows on hover, in the project language) and
written in the language of the question (ru, uk, en):

- what is it — «что это», «що це», «what is this» — the name of the object and its room;
- height — «какая высота», «яка висота», «how high» — the height row of a point, a box, a board
  (a point and a board — mm from the floor), the ceiling height of a room;
- group — «какая группа», «какой автомат», «which breaker» — the breaker (its rating from the
  panel card) and the group's purpose; a point without a group says so;
- cable — «какой кабель», «сечение», «which cable» — the cable of a line; of a point — the cable
  of the line to it (from a box card), else the group's cable;
- length — «какая длина», «скільки метрів», «how long» — the length of a line (with the reserve)
  or of the line to a point, of a wall, of an LED strip.

Anything else is the AI's: a word that is not a question word or a name of an object («сделайте»,
«почему», «где»), a number (a change, not a question), several sentences or several intents
(«какой автомат и кабель»), an object the build has no card of, or a card without the row asked.
An answer that would show a technical id (`QF`, `wire_`) goes to the AI too: the client does not
read ids (assistant_prompt.md, rule 4).

Pure functions, no database and no model; `epd_cards` reads a .epd as plain zip and JSON.
"""

from __future__ import annotations

import json
import re
import zipfile
from dataclasses import dataclass, field
from io import BytesIO
from typing import Any, Literal, cast

from floorplan_engine.epd.object_info import TEXT

Intent = Literal["what", "height", "group", "cable", "length"]
Lang = Literal["ru", "uk", "en"]
MANIFEST = "manifest.json"  # epd/artifact.MANIFEST
WIRING = "wiring"  # the stage of the wiring sheet: its chains go up to the panel
MAX_WORDS = 12  # a longer message is not a plain question
WORD = re.compile(r"[^\W\d_]+|\d+")
SENTENCE_END = re.compile(r"[.!?;]+")
UK_LETTERS = re.compile(r"[іїєґ']")
LATIN = re.compile(r"[a-z]")
GROUP_PREFIX = re.compile(r"^QF[\d.]*:\s*")  # «QF4: К3 → Розетка, Кухня» — the id is not shown
IDS = re.compile(r"\bQF\d|\bwire_|\bbox_")  # what a reply must not show (assistant_prompt.md, 4)
MM = re.compile(r"^\d+ мм$")
# The views of the elevation sheets select the same objects as the wiring sheet
VIEW_KINDS = {"lane": "wire", "vbox": "box"}

WHAT = frozenset({"что", "що", "шо", "what"})
STRONG: dict[str, frozenset[str]] = {
    "height": frozenset(
        {
            *("высота", "высоте", "высоту", "высоты", "высотой"),
            *("висота", "висоті", "висоту", "висоти", "висотою"),
            *("height", "high", "tall"),
        }
    ),
    "group": frozenset(
        {
            *("группа", "группы", "группе", "группу", "группой"),
            *("група", "групи", "групі", "групу", "групою"),
            *("автомат", "автомата", "автомате", "автоматом", "автомату", "автоматі"),
            *("group", "breaker", "circuit", "fuse", "mcb"),
        }
    ),
    "cable": frozenset(
        {
            *("сечение", "сечения", "сечением", "переріз", "перерізу", "перетин", "перетину"),
            *("section", "gauge"),
        }
    ),
    "length": frozenset(
        {
            *("длина", "длины", "длину", "длиной", "длине"),
            *("довжина", "довжини", "довжину", "довжиною", "довжині"),
            *("метров", "метра", "метрів", "метри"),
            *("length", "long", "meters", "metres"),
        }
    ),
}
# A cable named is the question «какой кабель», or the object of another one: «длина кабеля»
CABLE_WORDS = frozenset(
    {
        *("кабель", "кабеля", "кабелем", "кабелю", "кабеле"),
        *("провод", "провода", "проводом", "проводе", "провід", "проводу"),
        *("cable", "wire"),
    }
)
# Question words and names of objects: they do not change what is asked
FILLER = frozenset(
    {
        # ru
        *("какой", "какая", "какое", "какие", "какую", "каким", "какого", "каков"),
        *("какова", "это", "этот", "эта", "эти", "этой", "этого", "этому", "этом", "тут"),
        *("здесь", "вот", "у", "в", "на", "к", "от", "до", "за", "с", "по", "такое", "такой"),
        *("тип", "точка", "точки", "точке", "точку", "розетка", "розетки", "розетке", "розетку"),
        *("выключатель", "выключателя", "светильник", "светильника", "коробка", "коробки"),
        *("коробке", "линия", "линии", "линию", "щит", "щита", "стена", "стены", "стене"),
        *("помещение", "помещения", "объект", "элемент", "сколько", "скажите", "подскажите"),
        *("потолок", "потолка", "стеля", "стелі", "ceiling", "room"),
        *("пожалуйста", "пол", "пола", "мне", "нее", "него", "ее", "его", "идет", "подключен"),
        *("подключена", "подключено", "запитан", "запитана", "питается", "висит", "будет"),
        # uk
        *("який", "яка", "яке", "які", "яку", "якою", "якого", "яким", "це", "цей", "ця"),
        *("ці", "цієї", "цього", "цю", "ось", "від", "з", "таке", "такий", "точці", "розетці"),
        *("вимикач", "вимикача", "світильник", "світильника", "лінія", "лінії", "лінію"),
        *("стіна", "стіни", "стіні", "приміщення", "скільки", "підкажіть", "скажіть", "будь"),
        *("ласка", "підлога", "підлоги", "мені", "неї", "нього", "її", "його", "йде", "іде"),
        *("підключена", "підключено", "підключений", "живиться", "висить", "буде"),
        # en
        *("the", "a", "an", "is", "it", "s", "this", "that", "its", "of", "for", "on", "to"),
        *("from", "which", "how", "does", "do", "point", "socket", "outlet", "switch", "light"),
        *("box", "line", "here", "please", "tell", "me", "floor", "above", "runs", "feeds"),
        *("powered", "connected", "at", "in", "kind", "type"),
    }
)
UK_WORDS = frozenset({"що", "шо", "це", "цей", "ця", "який", "яка", "яке", "яку", "група", "групу"})

# Reply templates by intent and language; {name} — the object as the drawing calls it
SAY: dict[str, dict[Lang, str]] = {
    "what": {"ru": "Это {name}.", "uk": "Це {name}.", "en": "This is: {name}."},
    "what_room": {
        "ru": "Это {name}, помещение «{room}».",
        "uk": "Це {name}, приміщення «{room}».",
        "en": "This is: {name}, room «{room}».",
    },
    "what_line": {
        "ru": "Это кабельная линия: {name}.",
        "uk": "Це кабельна лінія: {name}.",
        "en": "This is the cable line: {name}.",
    },
    "height_floor": {
        "ru": "{name}: высота — {value} от пола.",
        "uk": "{name}: висота — {value} від підлоги.",
        "en": "{name}: height {value} from the floor.",
    },
    "height": {
        "ru": "{name}: высота — {value}.",
        "uk": "{name}: висота — {value}.",
        "en": "{name}: height — {value}.",
    },
    "ceiling": {
        "ru": "{name}: высота потолка — {value}.",
        "uk": "{name}: висота стелі — {value}.",
        "en": "{name}: ceiling height — {value}.",
    },
    "group": {
        "ru": "{name}: автомат {breaker}, группа «{purpose}».",
        "uk": "{name}: автомат {breaker}, група «{purpose}».",
        "en": "{name}: breaker {breaker}, circuit «{purpose}».",
    },
    "group_breaker": {
        "ru": "{name}: автомат {breaker}.",
        "uk": "{name}: автомат {breaker}.",
        "en": "{name}: breaker {breaker}.",
    },
    "group_purpose": {
        "ru": "{name}: группа «{purpose}».",
        "uk": "{name}: група «{purpose}».",
        "en": "{name}: circuit «{purpose}».",
    },
    "group_none": {"ru": "{name}: {value}.", "uk": "{name}: {value}.", "en": "{name}: {value}."},
    "cable": {
        "ru": "{name}: кабель {value}.",
        "uk": "{name}: кабель {value}.",
        "en": "{name}: cable {value}.",
    },
    "cable_feed": {
        "ru": "{name}: к точке идёт кабель {value}.",
        "uk": "{name}: до точки йде кабель {value}.",
        "en": "{name}: the cable to this point is {value}.",
    },
    "cable_group": {
        "ru": "{name}: кабель группы — {value}.",
        "uk": "{name}: кабель групи — {value}.",
        "en": "{name}: the circuit's cable is {value}.",
    },
    "length": {
        "ru": "{name}: длина — {value}.",
        "uk": "{name}: довжина — {value}.",
        "en": "{name}: length {value}.",
    },
    "length_reserve": {
        "ru": "{name}: длина — {value}; {reserve}: {total}.",
        "uk": "{name}: довжина — {value}; {reserve}: {total}.",
        "en": "{name}: length {value}; {reserve}: {total}.",
    },
    "length_feed": {
        "ru": "{name}: длина кабеля к точке — {value}.",
        "uk": "{name}: довжина кабелю до точки — {value}.",
        "en": "{name}: the cable to this point is {value} long.",
    },
}


# --- The question ---------------------------------------------------------------------------


@dataclass(frozen=True)
class Asked:
    intent: Intent
    language: Lang


def _normal(text: str) -> str:
    return text.lower().replace("ё", "е").replace("’", "'").replace("ʼ", "'").strip()


def _language(words: list[str]) -> Lang:
    """English if a word is Latin, Ukrainian by its letters or words, else Russian."""
    if any(LATIN.search(w) for w in words):
        return "en"
    if any(UK_LETTERS.search(w) or w in UK_WORDS for w in words):
        return "uk"
    return "ru"


def parse_question(text: str) -> Asked | None:
    """What one short question asks; None — not a plain question (several sentences or intents,
    a number, a word that is neither a question word nor an object): the AI reads it."""
    normal = _normal(text)
    if len([s for s in SENTENCE_END.split(normal) if s.strip()]) != 1:
        return None
    words = WORD.findall(normal.replace("'", ""))
    if not words or len(words) > MAX_WORDS or any(w[0].isdigit() for w in words):
        return None
    strong: set[str] = set()
    what = cable = False
    for w in words:
        found = [k for k, v in STRONG.items() if w in v]
        if found:
            strong.update(found)
        elif w in WHAT:
            what = True
        elif w in CABLE_WORDS:
            cable = True
        elif w not in FILLER:
            return None
    if cable and strong - {"length", "cable"}:
        return None  # «какой автомат у этого кабеля», «какой кабель и высота» — not plain
    if len(strong) > 1:
        return None
    intent: str | None = next(iter(strong), None)
    if intent is None:
        intent = "what" if what else "cable" if cable else None
    if intent is None:
        return None
    return Asked(cast(Intent, intent), _language(words))


# --- The build's cards ----------------------------------------------------------------------


@dataclass(frozen=True)
class Cards:
    """The object cards of a build (`objects` of all its pages; the first page's card of a key)
    and the wiring sheet's `chains`: of a line, a point or a box — the objects on its way up to
    the panel (docs/epd-format.md), for the assistant's answers (assistant_answer.py)."""

    objects: dict[str, dict[str, Any]] = field(default_factory=dict)
    chains: dict[str, list[str]] = field(default_factory=dict)


def epd_cards(data: bytes) -> Cards:
    objects: dict[str, dict[str, Any]] = {}
    chains: dict[str, list[str]] = {}
    with zipfile.ZipFile(BytesIO(data)) as zf:
        manifest = json.loads(zf.read(MANIFEST))
        for entry in manifest.get("pages") or []:
            if not isinstance(entry, dict) or not isinstance(entry.get("file"), str):
                continue
            page = json.loads(zf.read(entry["file"]))
            found = page.get("objects") if isinstance(page, dict) else None
            for key, card in (found or {}).items():
                if isinstance(key, str) and isinstance(card, dict) and key not in objects:
                    objects[key] = card
            linked = page.get("chains") if isinstance(page, dict) else None
            if entry.get("stage") != WIRING or not isinstance(linked, dict):
                continue
            for key, keys in linked.items():
                if isinstance(key, str) and isinstance(keys, list) and key not in chains:
                    chains[key] = [k for k in keys if isinstance(k, str)]
    return Cards(objects, chains)


def object_key(raw: str) -> str:
    """The card key of a selected object: a view of an elevation (`lane:<room>.<view>.<wire>`,
    `vbox:<room>.<view>.<box>`) is its line or box, an elevation of a wall is the wall."""
    kind, _, rest = raw.partition(":")
    if kind in VIEW_KINDS and rest.count(".") >= 2:
        return f"{VIEW_KINDS[kind]}:{rest.rsplit('.', 1)[1]}"
    if (
        kind == "elevation"
        and rest.count(".") == 1
        and rest.rsplit(".", 1)[1]
        not in (
            "ceiling",
            "floor",
        )
    ):
        return f"wall:{rest}"
    return raw


def _row(card: dict[str, Any], *names: str) -> tuple[str, str] | None:
    """A card row by its label in the project languages (epd/object_info.TEXT); a label with a
    value in it («С запасом {pct} %») is matched by its start."""
    whole = {v for n in names for v in TEXT[n].values() if "{" not in v}
    starts = {v.split("{", 1)[0] for n in names for v in TEXT[n].values() if "{" in v}
    for row in card.get("rows") or []:
        if isinstance(row, list | tuple) and len(row) == 2:
            label, value = str(row[0]), str(row[1])
            if label in whole or any(label.startswith(s) for s in starts):
                return label, value
    return None


def _value(card: dict[str, Any], *names: str) -> str | None:
    found = _row(card, *names)
    return found[1] if found else None


def card_group(card: dict[str, Any]) -> str | None:
    """The group of an object by its card («Автомат (группа)» row); None — no such row."""
    return _value(card, "group")


def _title(card: dict[str, Any]) -> str:
    return GROUP_PREFIX.sub("", str(card.get("title") or "")).strip()


def _lower_first(text: str) -> str:
    """«Розетка · № 21» → «розетка · № 21» after «Это»; «ЩР» stays."""
    if len(text) > 1 and text[0].isupper() and text[1].islower():
        return text[0].lower() + text[1:]
    return text


def _feed_cable(cards: Cards, key: str) -> str | None:
    """The cable of the line to a point: from the card of the box (or flush box) it starts in."""
    for card in cards.objects.values():
        for part in ("box", "splice"):
            found = card.get(part)
            outs = found.get("out") if isinstance(found, dict) else None
            for out in outs if isinstance(outs, list) else []:
                if isinstance(out, dict) and out.get("to_key") == key and out.get("mark"):
                    return str(out["mark"])
    return None


def _group(cards: Cards, card: dict[str, Any]) -> tuple[str | None, str | None, str | None]:
    """The group of an object: its id, the breaker's rating and the group's purpose (the panel
    sheet's card `device:<group>`)."""
    group = _value(card, "group")
    device = cards.objects.get(f"device:{group}") if group else None
    if device is None:
        return group, None, None
    breaker = _value(device, "device")
    title = str(device.get("title") or "")
    purpose = title.split(": ", 1)[1].strip() if title.startswith(f"{group}: ") else None
    return group, breaker, purpose or None


def _say(key: str, lang: Lang, **values: str) -> str:
    return SAY[key][lang].format(**values)


def _what(card: dict[str, Any], kind: str, name: str, lang: Lang) -> str:
    if kind == "wire":
        return _say("what_line", lang, name=name)
    shown = name if lang == "en" else _lower_first(name)
    room = _value(card, "room")
    if room and room != name:
        return _say("what_room", lang, name=shown, room=room)
    return _say("what", lang, name=shown)


def _height(card: dict[str, Any], kind: str, name: str, lang: Lang) -> str | None:
    if kind == "room":
        value = _value(card, "ceiling_height")
        return _say("ceiling", lang, name=name, value=value) if value else None
    value = _value(card, "height", "box_height")
    if value is None:
        return None
    key = "height_floor" if MM.match(value) and kind in ("point", "board") else "height"
    return _say(key, lang, name=name, value=value)


def _group_reply(
    cards: Cards, card: dict[str, Any], kind: str, name: str, lang: Lang
) -> str | None:
    if kind == "device":
        title = str(card.get("title") or "")
        group = title.split(": ", 1)[0] if ": " in title else None
        # The card's name is the group's purpose already: only the rating is new
        breaker, purpose = _value(card, "device"), None
    else:
        group, breaker, purpose = _group(cards, card)
    if group is None:
        return None
    if group in TEXT["no_group"].values():  # «групи немає — до розрахунку проводки не входить»
        return _say("group_none", lang, name=name, value=group)
    if breaker and purpose:
        return _say("group", lang, name=name, breaker=breaker, purpose=purpose)
    if breaker:
        return _say("group_breaker", lang, name=name, breaker=breaker)
    if purpose:
        return _say("group_purpose", lang, name=name, purpose=purpose)
    return None


def _cable(
    cards: Cards, card: dict[str, Any], kind: str, key: str, name: str, lang: Lang
) -> str | None:
    if kind in ("wire", "device"):
        value = _value(card, "cable")
        say = "cable" if kind == "wire" else "cable_group"
        return _say(say, lang, name=name, value=value) if value else None
    if kind != "point":
        return None
    mark = _feed_cable(cards, key)
    if mark:
        return _say("cable_feed", lang, name=name, value=mark)
    group = _value(card, "group")
    device = cards.objects.get(f"device:{group}") if group else None
    value = _value(device, "cable") if device else None
    return _say("cable_group", lang, name=name, value=value) if value else None


def _length(card: dict[str, Any], kind: str, name: str, lang: Lang) -> str | None:
    value = _value(card, "length")
    if value is None:
        return None
    if kind == "point":
        return _say("length_feed", lang, name=name, value=value)
    reserve = _row(card, "with_reserve")
    if kind == "wire" and reserve is not None:
        label = reserve[0][:1].lower() + reserve[0][1:]
        return _say("length_reserve", lang, name=name, value=value, reserve=label, total=reserve[1])
    return _say("length", lang, name=name, value=value)


def reply_by_code(text: str, about: str, cards: Cards) -> str | None:
    """The answer to a plain question (parse_question) about the selected object `about` from
    its card in the build; None — the AI answers."""
    asked = parse_question(text)
    if asked is None or not about:
        return None
    key = object_key(about)
    card = cards.objects.get(key)
    if card is None:
        return None
    kind, lang = key.partition(":")[0], asked.language
    name = _title(card)
    if not name:
        return None
    reply: str | None
    if asked.intent == "what":
        reply = _what(card, kind, name, lang)
    elif asked.intent == "height":
        reply = _height(card, kind, name, lang)
    elif asked.intent == "group":
        reply = _group_reply(cards, card, kind, name, lang)
    elif asked.intent == "cable":
        reply = _cable(cards, card, kind, key, name, lang)
    else:
        reply = _length(card, kind, name, lang)
    if reply is None or IDS.search(reply):
        return None
    return reply
