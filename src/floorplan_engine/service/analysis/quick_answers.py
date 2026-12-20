"""Simple accepted answers without the AI (docs/automation-plan.md, step 5;
docs/question-threads.md, «Ответ без ИИ»). The studio accepted a message of a question thread;
before the model is asked, the code tries to read it as a form answer of a studio question with
a `target`:

- `answer: value` — one number with an optional unit: «1800», «1800 мм», «1,8 м», «2400mm»; a
  length is converted to the question's unit (the model is in mm);
- `answer: choice` — the text is an option value or its label (`option_labels`), case and the
  trailing full stop aside; «да»/«нет» pick the options `yes`/`no`;
- a yes to the assumption (the question has `assumption`) — «да», «так», «yes», «ок»,
  «підтверджую», «верно»/«вірно» — `{ accept: true }`: the assumption stays.

Anything else — more than one number, other words, a question mark, a sign, «1,800» (thousands or
a decimal?) — is not read: the AI checks it as before. A «нет» to the assumption is not applied
either: it says the assumption is wrong but not what is right, so the AI writes the follow-up
question (decision 2026-12-20). The answer found goes the form's way (pipeline.save_answer) in
service/answer_check.py: the same core check, a new model version, the thread resolved, a rebuild.

Pure functions, no database and no model: the words of Russian, Ukrainian and English answers.
"""

from __future__ import annotations

import re
from dataclasses import dataclass, field
from decimal import Decimal, InvalidOperation
from typing import Any

# A token: a number (a decimal comma or point) or a word (letters only)
TOKEN = re.compile(r"\d+(?:[.,]\d+)?|[^\W\d_]+")
# «1 800», «12 500» (a plain, no-break or thin space between the thousands) — one number;
# «200 300» stays two numbers
THOUSANDS = re.compile(r"\b(\d{1,2})[ \u00a0\u202f](\d{3})\b")
SIGNED = re.compile(r"[-+\u2212]\s*\d")  # «-200», «+50», «−200»: a sign is not read
AMBIGUOUS = re.compile(r"^\d{1,3}[.,]\d{3}$")  # «1,800», «1.800»: thousands or a decimal?

# Length units: how many mm in one
LENGTH: dict[str, Decimal] = {
    **dict.fromkeys(
        (
            "мм",
            "mm",
            "миллиметр",
            "миллиметра",
            "миллиметров",
            "міліметр",
            "міліметра",
            "міліметрів",
            "millimeter",
            "millimeters",
            "millimetre",
            "millimetres",
        ),
        Decimal(1),
    ),
    **dict.fromkeys(
        (
            "см",
            "cm",
            "сантиметр",
            "сантиметра",
            "сантиметров",
            "сантиметрів",
            "centimeter",
            "centimeters",
            "centimetre",
            "centimetres",
        ),
        Decimal(10),
    ),
    **dict.fromkeys(
        ("м", "m", "метр", "метра", "метров", "метрів", "meter", "meters", "metre", "metres"),
        Decimal(1000),
    ),
}
YES = frozenset(
    {
        "да",
        "так",
        "yes",
        "yep",
        "ок",
        "ok",
        "окей",
        "okay",
        "подтверждаю",
        "підтверджую",
        "confirm",
        "confirmed",
        "верно",
        "вірно",
        "правильно",
        "correct",
        "right",
        "согласен",
        "согласна",
        "згоден",
        "згодна",
        "agree",
        "ага",
    }
)
NO = frozenset({"нет", "ні", "no", "nope", "неверно", "невірно", "неправильно", "wrong", "не"})
# Words that do not change a yes or a no: «да, всё верно», «так, це правильно»
FILLER = frozenset({"все", "всё", "усе", "это", "це", "all", "is", "that", "it", "s"})
YES_OPTION, NO_OPTION = "yes", "no"


def _normal(text: str) -> str:
    return text.lower().replace("ё", "е").strip()


def tokens(text: str) -> list[str]:
    """Numbers and words of a message, lower case, «ё» as «е», thousands joined; punctuation
    dropped."""
    return TOKEN.findall(THOUSANDS.sub(r"\1\2", _normal(text)))


def is_number(token: str) -> bool:
    return token[:1].isdigit()


def number(token: str) -> Decimal | None:
    """A number token; «1,800» — thousands or a decimal — is None."""
    if AMBIGUOUS.match(token):
        return None
    try:
        return Decimal(token.replace(",", "."))
    except InvalidOperation:  # pragma: no cover - the token regex gives digits only
        return None


def as_float(value: Decimal) -> float:
    """A whole number of mm stays whole; else rounded to 0.1."""
    return float(value.quantize(Decimal(1)) if value == value.to_integral() else round(value, 1))


def length_mm(words: list[str]) -> tuple[Decimal | None, list[str]]:
    """The one number of the words, in mm if a length unit follows it, and the other words;
    (None, words) — no number, two numbers, an unreadable one."""
    numbers = [k for k, w in enumerate(words) if is_number(w)]
    if len(numbers) != 1:
        return None, words
    k = numbers[0]
    value = number(words[k])
    if value is None:
        return None, words
    rest = words[:k] + words[k + 1 :]
    if k + 1 < len(words) and words[k + 1] in LENGTH:
        value *= LENGTH[words[k + 1]]
        rest = words[:k] + words[k + 2 :]
    return value, rest


def number_in(text: str, unit: str | None) -> float | None:
    """The answer is one number with an optional unit, nothing else; in the question's unit.
    A length («1,8 м», «180 см») is converted when the question is in mm, cm or m; a question
    without a unit takes a bare number only; another unit («шт», «Вт») — a bare number or that
    unit."""
    if "?" in text or SIGNED.search(text):
        return None
    words = tokens(text)
    mm, rest = length_mm(words)
    if mm is None:
        return None
    if len(words) == 1:
        return as_float(mm)  # a bare number: in the question's unit as it is
    own = tokens(unit or "")
    if own and rest == own:
        return as_float(mm)  # «3 шт»: the question's own unit, not a length
    base = LENGTH.get(_normal(unit or ""))
    if base is None or rest or len(words) != 2:
        return None
    return as_float(mm / base)


def yes_no(text: str) -> bool | None:
    """True — a plain yes («да», «так, вірно», «ok»), False — a plain no («нет», «ні», «no»),
    None — anything else (other words, a number, a question, yes and no together)."""
    if "?" in text:
        return None
    words = tokens(text)
    if not words or any(is_number(w) for w in words):
        return None
    if any(w not in YES | NO | FILLER for w in words):
        return None
    said_yes, said_no = any(w in YES for w in words), any(w in NO for w in words)
    if said_yes == said_no:
        return None
    return said_yes


def _phrase(text: str) -> str:
    """For comparing a choice: lower case, single spaces, no trailing full stop or «!»."""
    return " ".join(_normal(text).rstrip(".!").split())


def option_in(text: str, options: list[str], labels: dict[str, str]) -> str | None:
    """The option the text names: its value or its label, as is; a plain yes or no picks the
    options yes/no."""
    said = _phrase(text)
    if not said:
        return None
    for option in options:
        if said == _phrase(option) or said == _phrase(labels.get(option, "")):
            return option
    answer = yes_no(text)
    wanted = YES_OPTION if answer else NO_OPTION if answer is False else None
    return wanted if wanted in options else None


@dataclass(frozen=True)
class Asked:
    """What the code needs of a question: its kind and where its answer goes."""

    kind: str  # value | choice | text | groups
    audience: str
    target: str | None
    unit: str | None = None
    options: list[str] = field(default_factory=list)
    labels: dict[str, str] = field(default_factory=dict)
    assumption: Any = None


@dataclass(frozen=True)
class Found:
    """A form answer read from a message: what goes into answers.yaml and what to tell."""

    raw: Any  # as POST /answers takes it: a number, an option, {accept: true}
    reason: str  # for the thread
    change: str  # one line of `changes`


def _shown(value: float) -> str:
    return f"{value:g}"


def form_answer(asked: Asked, text: str) -> Found | None:
    """The form answer an accepted message gives, or None — the AI reads it. Only a studio
    question with a target: an answer of the client or the installer only clarifies, it is never
    put into the model by itself (model/intake.py)."""
    if asked.audience != "studio" or asked.target is None or asked.kind == "groups":
        return None
    unit = f" {asked.unit}" if asked.unit else ""
    if asked.kind == "value":
        value = number_in(text, asked.unit)
        if value is not None:
            return Found(
                value,
                f"Ответ — число {_shown(value)}{unit}: подставлено в {asked.target} без ИИ.",
                f"answers.yaml: {asked.target} = {_shown(value)}{unit}",
            )
    if asked.kind == "choice":
        option = option_in(text, asked.options, asked.labels)
        if option is not None:
            label = asked.labels.get(option, option)
            return Found(
                option,
                f"Ответ — вариант «{label}»: подставлен в {asked.target} без ИИ.",
                f"answers.yaml: {asked.target} = {option}",
            )
    if asked.assumption is not None and yes_no(text) is True:
        kept = (
            _shown(asked.assumption)
            if isinstance(asked.assumption, float | int)
            else str(asked.assumption)
        )
        return Found(
            {"accept": True},
            f"Ответ подтверждает допущение {kept}{unit}: оно остаётся, без ИИ.",
            f"answers.yaml: {asked.target} — допущение {kept}{unit} принято",
        )
    return None
