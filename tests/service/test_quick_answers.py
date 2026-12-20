"""Plain accepted answers read by the code, without the AI (service/analysis/quick_answers.py): a
number with a unit, a yes to the assumption, an option by its value or label; Russian, Ukrainian
and English. Everything else is None — the AI checks it."""

from __future__ import annotations

import pytest

from floorplan_engine.service.analysis.quick_answers import (
    Asked,
    form_answer,
    number_in,
    option_in,
    yes_no,
)


@pytest.mark.parametrize(
    ("text", "unit", "value"),
    [
        ("1800", "mm", 1800.0),
        ("1800 мм", "mm", 1800.0),
        ("1800 мм.", "мм", 1800.0),
        ("1,8 м", "mm", 1800.0),
        ("1.8 m", "mm", 1800.0),
        ("2400mm", "mm", 2400.0),
        ("180 см", "mm", 1800.0),
        ("180 сантиметрів", "mm", 1800.0),
        ("1 800", "mm", 1800.0),
        ("12\u00a0500 мм", "mm", 12500.0),
        ("1800 мм", "м", 1.8),
        ("2,5", "m", 2.5),
        ("3 шт", "шт", 3.0),
        ("3", None, 3.0),
        ("1800,5 мм", "mm", 1800.5),
    ],
)
def test_one_number_with_its_unit(text: str, unit: str | None, value: float) -> None:
    assert number_in(text, unit) == value


@pytest.mark.parametrize(
    ("text", "unit"),
    [
        ("1800 или 1900", "mm"),  # two numbers
        ("200 300", "mm"),  # not thousands: two numbers
        ("примерно 1800", "mm"),  # a word that matters
        ("1800 мм, как на кухне", "mm"),
        ("1800?", "mm"),  # a question, not an answer
        ("-200", "mm"),  # a sign is not read
        ("−200 мм", "mm"),
        ("1,800", "mm"),  # thousands or a decimal?
        ("1.800 м", "mm"),
        ("1800 мм", None),  # no unit of the question: a bare number only
        ("1800 мм", "шт"),  # a length for a count
        ("3 кг", "шт"),
        ("мм", "mm"),  # no number
        ("", "mm"),
    ],
)
def test_anything_else_is_not_a_number(text: str, unit: str | None) -> None:
    assert number_in(text, unit) is None


@pytest.mark.parametrize(
    "text",
    ["да", "Да.", "так", "Так, вірно!", "yes", "OK", "ок", "підтверджую", "верно", "вірно",
     "всё верно", "Yes, correct", "згоден"],
)  # fmt: skip
def test_a_plain_yes(text: str) -> None:
    assert yes_no(text) is True


@pytest.mark.parametrize("text", ["нет", "Ні.", "no", "неверно", "невірно"])
def test_a_plain_no(text: str) -> None:
    assert yes_no(text) is False


@pytest.mark.parametrize(
    "text",
    ["не верно", "да, но 1800", "да?", "так, але ні", "да 1800", "", "конечно нет", "может быть"],
)
def test_not_a_plain_yes_or_no(text: str) -> None:
    assert yes_no(text) is None


def test_option_by_its_value_or_label() -> None:
    options, labels = ["gas", "electric"], {"gas": "Газовая", "electric": "Электрическая плита"}
    assert option_in("gas", options, labels) == "gas"
    assert option_in(" ELECTRIC. ", options, labels) == "electric"
    assert option_in("газовая", options, labels) == "gas"
    assert option_in("Электрическая  плита!", options, labels) == "electric"
    assert option_in("газовая или электрическая", options, labels) is None
    assert option_in("", options, labels) is None
    # A plain yes or no picks the options yes / no
    assert option_in("так", ["yes", "no"], {}) == "yes"
    assert option_in("нет", ["yes", "no"], {}) == "no"
    assert option_in("да", options, labels) is None


VALUE = Asked("value", "studio", "rooms.r.walls.w2.length", "mm", assumption=1783.0)


def test_a_value_answer_goes_into_the_target() -> None:
    found = form_answer(VALUE, "1,8 м")
    assert found is not None and found.raw == 1800.0
    assert "rooms.r.walls.w2.length" in found.change and "1800 mm" in found.change
    assert "без ИИ" in found.reason


def test_a_yes_keeps_the_assumption_and_a_no_goes_to_the_ai() -> None:
    found = form_answer(VALUE, "Да, верно")
    assert found is not None and found.raw == {"accept": True}
    assert "1783" in found.reason and "1783" in found.change
    # «нет» says the assumption is wrong, not what is right: the AI writes the follow-up
    assert form_answer(VALUE, "нет") is None
    assert form_answer(VALUE, "ні") is None
    # Without an assumption a yes answers nothing
    assert form_answer(Asked("value", "studio", "a.b", "mm"), "да") is None
    # A text question with a target and an assumption: a yes keeps it too
    text = Asked("text", "studio", "sheet.scale", assumption="1:50")
    accepted = form_answer(text, "ok")
    assert accepted is not None and accepted.raw == {"accept": True} and "1:50" in accepted.reason
    assert form_answer(text, "1:100") is None


def test_a_choice_answer_by_its_option() -> None:
    asked = Asked("choice", "studio", "rooms.r.kind", None, ["gas", "electric"], {"gas": "Газ"})
    found = form_answer(asked, "газ")
    assert found is not None and found.raw == "gas" and "«Газ»" in found.reason
    assert form_answer(asked, "газ, но потом поменяем") is None


def test_only_a_studio_question_with_a_target() -> None:
    """A client or installer answer only clarifies: never put into the model by itself; panel
    groups are answered by the form; free text goes to the AI."""
    assert form_answer(Asked("value", "client", None, "mm"), "1800") is None
    assert form_answer(Asked("value", "studio", None, "mm"), "1800") is None
    assert form_answer(Asked("groups", "studio", "panel.reserve", None, ["QF1"]), "QF1") is None
    assert form_answer(VALUE, "как на кухне, где-то 1800") is None
