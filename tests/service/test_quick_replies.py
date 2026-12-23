"""Plain chat questions about a selected object answered by the code (service/analysis/
quick_replies.py): what the question asks and in which language, the answer from the build's
cards in ru, uk and en; anything else — None, the AI answers. Synthetic cards in the shape of
epd/electrical_cards.py."""

from __future__ import annotations

import json
import zipfile
from io import BytesIO
from typing import Any

import pytest

from floorplan_engine.service.analysis.quick_replies import (
    Asked,
    Cards,
    epd_cards,
    object_key,
    parse_question,
    reply_by_code,
)

SOCKET: dict[str, Any] = {
    "title": "Розетка із заземленням · № 21",
    "rows": [
        ["Приміщення", "Кухня"],
        ["Стіна", "2.B"],
        ["Від початку стіни", "1320 мм"],
        ["Висота", "300 мм"],
        ["Автомат (група)", "QF4"],
        ["Живлення", "коробка К1, Кухня"],
        ["Довжина", "3,9 м"],
    ],
}
LAMP: dict[str, Any] = {
    "title": "Світильник точковий · № 5",
    "rows": [
        ["Приміщення", "Кухня"],
        ["Висота", "на стелі"],
        ["Автомат (група)", "групи немає — до розрахунку проводки не входить"],
    ],
}
WIRE: dict[str, Any] = {
    "title": "QF4: К1 → Розетка із заземленням, Кухня",
    "rows": [
        ["Автомат (група)", "QF4"],
        ["Кабель", "3x2.5"],
        ["Звідки", "коробка К1, Кухня"],
        ["Куди", "Розетка із заземленням, Кухня"],
        ["Траса", "по стелі"],
        ["Довжина", "3,9 м: по плану 2,0, вертикаль 1,5, випуски 0,4"],
        ["З запасом 15 %", "4,5 м"],
    ],
}
BOX: dict[str, Any] = {
    "title": "Коробка К1",
    "rows": [
        ["Автомат (група)", "QF4"],
        ["Приміщення", "Кухня"],
        ["Висота", "на стелі, ближче до центру приміщення"],
    ],
    "box": {
        "label": "К1",
        "out": [{"key": "wire:wire_2", "to_key": "point:k_sock", "mark": "3x2.5", "group": "QF4"}],
    },
}
DEVICE: dict[str, Any] = {
    "title": "QF4: Розетки — Кухня",
    "rows": [["Апарат", "C16"], ["Кабель", "3x2.5"]],
}
ROOM: dict[str, Any] = {
    "title": "Кухня",
    "rows": [["Площа", "12,5 м²"], ["Висота стелі", "2700 мм"]],
}
WALL: dict[str, Any] = {
    "title": "Стіна 2.B",
    "rows": [["Приміщення", "Кухня"], ["Довжина", "3200 мм"]],
}
CARDS = Cards(
    {
        "point:k_sock": SOCKET,
        "point:k_lamp": LAMP,
        "point:k_alone": {"title": "Розетка · № 22", "rows": [["Автомат (група)", "QF4"]]},
        "wire:wire_2": WIRE,
        "box:box_1": BOX,
        "device:QF4": DEVICE,
        "room:kitchen": ROOM,
        "wall:kitchen.w2": WALL,
    }
)


@pytest.mark.parametrize(
    ("text", "asked"),
    [
        ("Что это?", Asked("what", "ru")),
        ("Що це таке?", Asked("what", "uk")),
        ("What is this?", Asked("what", "en")),
        ("что это за кабель", Asked("what", "ru")),
        ("Какая высота?", Asked("height", "ru")),
        ("На какой высоте розетка?", Asked("height", "ru")),
        ("Яка висота цієї розетки?", Asked("height", "uk")),
        ("How high is it?", Asked("height", "en")),
        ("Какой автомат?", Asked("group", "ru")),
        ("Яка група?", Asked("group", "uk")),
        ("Which breaker?", Asked("group", "en")),
        ("Какой кабель идёт к розетке?", Asked("cable", "ru")),
        ("Яке сечение?", Asked("cable", "uk")),
        ("Який переріз кабелю?", Asked("cable", "uk")),
        ("Which cable?", Asked("cable", "en")),
        ("Какая длина кабеля?", Asked("length", "ru")),
        ("Скільки метрів?", Asked("length", "uk")),
        ("How long is this line?", Asked("length", "en")),
        ("Какая высота потолка?", Asked("height", "ru")),
    ],
)
def test_what_a_plain_question_asks(text: str, asked: Asked) -> None:
    assert parse_question(text) == asked


@pytest.mark.parametrize(
    "text",
    [
        "",
        "Почему кабель идёт через коридор?",  # «почему» — the AI explains
        "Сделайте высоту 500",  # a change, not a question
        "Можно поднять выше?",
        "Какая высота и какой автомат?",  # two intents
        "Какой автомат у этого кабеля?",  # a cable named next to another intent
        "Что это? И сколько стоит?",  # two sentences
        "Сколько стоит?",
        "Где щит?",
        "Привет",
        " ".join(["какая"] * 12 + ["высота"]),  # too long
    ],
)
def test_anything_else_is_not_plain(text: str) -> None:
    assert parse_question(text) is None


@pytest.mark.parametrize(
    ("text", "about", "reply"),
    [
        ("Что это?", "point:k_sock", "Это розетка із заземленням · № 21, помещение «Кухня»."),
        ("Що це?", "box:box_1", "Це коробка К1, приміщення «Кухня»."),
        (
            "What is this?",
            "wire:wire_2",
            "This is the cable line: К1 → Розетка із заземленням, Кухня.",
        ),
        (
            "Какая высота?",
            "point:k_sock",
            "Розетка із заземленням · № 21: высота — 300 мм от пола.",
        ),
        (
            "Яка висота?",
            "point:k_sock",
            "Розетка із заземленням · № 21: висота — 300 мм від підлоги.",
        ),
        (
            "What height?",
            "point:k_sock",
            "Розетка із заземленням · № 21: height 300 мм from the floor.",
        ),
        ("Яка висота?", "point:k_lamp", "Світильник точковий · № 5: висота — на стелі."),
        (
            "Какая высота?",
            "box:box_1",
            "Коробка К1: высота — на стелі, ближче до центру приміщення.",
        ),
        ("Какая высота потолка?", "room:kitchen", "Кухня: высота потолка — 2700 мм."),
        (
            "Какой автомат?",
            "point:k_sock",
            "Розетка із заземленням · № 21: автомат C16, группа «Розетки — Кухня».",
        ),
        (
            "Яка група?",
            "wire:wire_2",
            "К1 → Розетка із заземленням, Кухня: автомат C16, група «Розетки — Кухня».",
        ),
        (
            "Which breaker?",
            "box:box_1",
            "Коробка К1: breaker C16, circuit «Розетки — Кухня».",
        ),
        ("Какой автомат?", "device:QF4", "Розетки — Кухня: автомат C16."),
        (
            "Какая группа?",
            "point:k_lamp",
            "Світильник точковий · № 5: групи немає — до розрахунку проводки не входить.",
        ),
        ("Какой кабель?", "wire:wire_2", "К1 → Розетка із заземленням, Кухня: кабель 3x2.5."),
        (
            "Який кабель?",
            "point:k_sock",
            "Розетка із заземленням · № 21: до точки йде кабель 3x2.5.",
        ),
        ("Which cable?", "point:k_alone", "Розетка · № 22: the circuit's cable is 3x2.5."),
        (
            "Какая длина?",
            "wire:wire_2",
            "К1 → Розетка із заземленням, Кухня: длина — 3,9 м: по плану 2,0, вертикаль 1,5, "
            "випуски 0,4; з запасом 15 %: 4,5 м.",
        ),
        (
            "Яка довжина?",
            "point:k_sock",
            "Розетка із заземленням · № 21: довжина кабелю до точки — 3,9 м.",
        ),
        ("How long?", "wall:kitchen.w2", "Стіна 2.B: length 3200 мм."),
        # A line selected on a ceiling view is the wiring sheet's line
        (
            "Какой кабель?",
            "lane:kitchen.ceiling.wire_2",
            "К1 → Розетка із заземленням, Кухня: кабель 3x2.5.",
        ),
    ],
)
def test_the_reply_from_the_card(text: str, about: str, reply: str) -> None:
    assert reply_by_code(text, about, CARDS) == reply


@pytest.mark.parametrize(
    ("text", "about"),
    [
        ("Какая высота?", ""),  # nothing selected
        ("Какая высота?", "point:missing"),  # no card in the build
        ("Какая высота?", "wire:wire_2"),  # a line has no height
        ("Какая длина?", "box:box_1"),  # a box has no length
        ("Какой кабель?", "room:kitchen"),
        ("Какой кабель?", "point:k_lamp"),  # no line to it, no group
        ("Какой автомат?", "room:kitchen"),
        ("Почему здесь?", "point:k_sock"),
    ],
)
def test_no_data_goes_to_the_ai(text: str, about: str) -> None:
    assert reply_by_code(text, about, CARDS) is None


def test_an_id_is_never_shown() -> None:
    """A group without a panel card would be named only by its id: the AI answers."""
    cards = Cards({"point:p": {"title": "Розетка · № 1", "rows": [["Автомат (група)", "QF9"]]}})
    assert reply_by_code("Какой автомат?", "point:p", cards) is None
    wire = Cards({"wire:wire_1": {"title": "wire_1", "rows": [["Кабель", "3x1.5"]]}})
    assert reply_by_code("Какой кабель?", "wire:wire_1", wire) is None


@pytest.mark.parametrize(
    ("raw", "key"),
    [
        ("lane:bath.ceiling.wire_108", "wire:wire_108"),
        ("vbox:living.ceiling.box_1", "box:box_1"),
        ("elevation:bath.w1", "wall:bath.w1"),
        ("elevation:bath.ceiling", "elevation:bath.ceiling"),
        ("point:s1", "point:s1"),
    ],
)
def test_object_key(raw: str, key: str) -> None:
    assert object_key(raw) == key


def test_epd_cards_from_all_pages() -> None:
    buf = BytesIO()
    pages = {
        "pages/01.json": {"objects": {"point:s1": {"title": "А", "rows": []}}},
        "pages/02.json": {"objects": {"point:s1": {"title": "Б"}, "wire:wire_1": WIRE}},
        "pages/03.json": {"elevations": []},
    }
    manifest = {"pages": [{"file": f, "stage": "x"} for f in pages] + [{"stage": "broken"}]}
    with zipfile.ZipFile(buf, "w") as zf:
        zf.writestr("manifest.json", json.dumps(manifest))
        for name, page in pages.items():
            zf.writestr(name, json.dumps(page, ensure_ascii=False))
    cards = epd_cards(buf.getvalue())
    assert set(cards.objects) == {"point:s1", "wire:wire_1"}
    assert cards.objects["point:s1"]["title"] == "А"  # the first page's card


def test_epd_cards_keep_the_wiring_chains() -> None:
    """The way of an object up to the panel comes from the wiring sheet only: the lighting and
    plan sheets have chains of their own meaning."""
    buf = BytesIO()
    pages = {
        "pages/01.json": {"chains": {"point:s1": ["point:s1", "switch_link:x"]}},
        "pages/02.json": {"chains": {"point:s1": ["wire:wire_1", 5, "point:s1"], "x": "y"}},
    }
    manifest = {
        "pages": [
            {"file": "pages/01.json", "stage": "lighting"},
            {"file": "pages/02.json", "stage": "wiring"},
        ]
    }
    with zipfile.ZipFile(buf, "w") as zf:
        zf.writestr("manifest.json", json.dumps(manifest))
        for name, page in pages.items():
            zf.writestr(name, json.dumps(page))
    cards = epd_cards(buf.getvalue())
    assert cards.chains == {"point:s1": ["wire:wire_1", "point:s1"]}
    assert cards.objects == {}
