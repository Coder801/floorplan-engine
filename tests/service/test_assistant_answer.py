"""Answers of the chat assistant to questions about the drawing and the mounting
(service/analysis/assistant_answer.py): the prompts of both calls, the data under an answer
(cards, chains, the wiring variant), what the code checks (refs, internal names, «уточню у
студии») and the second call — on a fake backend and synthetic cards, no model calls."""

from __future__ import annotations

from pathlib import Path
from typing import Any

import pytest

from floorplan_engine.service.analysis import assistant_answer as aa
from floorplan_engine.service.analysis.llm_backends import AnalyzerError, Usage
from floorplan_engine.service.analysis.quick_replies import Cards
from tests.service.test_assistant import FakeBackend

SOCKET: dict[str, Any] = {
    "title": "Розетка із заземленням · № 21",
    "rows": [["Приміщення", "Кухня"], ["Висота", "300 мм"], ["Автомат (група)", "QF4"]],
    "block": {"posts": 2},  # not for the model: only the title and the rows go
}
WIRE: dict[str, Any] = {
    "title": "QF4: К3 → Розетка із заземленням, Кухня",
    "rows": [["Автомат (група)", "QF4"], ["Кабель", "3x2.5"], ["Траса", "по стелі"]],
}
BOX: dict[str, Any] = {"title": "Коробка К3", "rows": [["Приміщення", "Коридор"]]}
FEED: dict[str, Any] = {"title": "QF4: ЩР → К3", "rows": [["Траса", "по стелі"]]}
DEVICE: dict[str, Any] = {"title": "QF4: Розетки кухні", "rows": [["Апарат", "C16"]]}
CARDS = Cards(
    objects={
        "point:s1": SOCKET,
        "wire:wire_12": WIRE,
        "box:box_3": BOX,
        "wire:wire_2": FEED,
        "device:QF4": DEVICE,
        "room:kitchen": {"title": "Кухня", "rows": [["Площа", "9 м²"]]},
    },
    chains={"point:s1": ["wire:wire_12", "box:box_3", "wire:wire_2", "point:s1"]},
)
WHY = "Линия к этой розетке идёт по потолку через коробку К3 в коридоре."


def _question(**fields: Any) -> aa.Question:
    base: dict[str, Any] = {
        "topic": "drawing",
        "refs": ("point:s1",),
        "needs_reasoning": False,
        "draft": "Это розетка на кухне, высота 300 мм.",
        "about": "point:s1",
        "cards": CARDS,
        "thread": "- [Иван, client]: Почему так?",
        "brief": "- kitchen — Кухня",
        "ids": frozenset({"kitchen", "s1", "k_sock_5", "QF4"}),
        "variant": aa.variant_text(None, None),
    }
    return aa.Question(**{**base, **fields})


def _second(answers: list[Any]) -> tuple[FakeBackend, Any]:
    backend = FakeBackend(answers)
    return backend, lambda: backend


# --- The prompts ----------------------------------------------------------------------------


def test_the_first_call_does_not_get_the_second_calls_rules() -> None:
    first = aa.first_prompt()
    assert "## Вопросы (`kind = answer`)" in first and "## Правила" in first
    assert "## Разговор" in first and "Передал студии" not in first
    assert aa.ANSWER_SECTION not in first
    assert first.startswith("# Ассистент в чате заказчика")


def test_the_second_call_gets_its_rules_and_the_knowledge() -> None:
    system = aa.answer_system()
    assert f"## {aa.ANSWER_SECTION}" in system and "## Правила" in system
    assert "## Разговор" in system  # the tone and the forward: both calls talk to the client
    assert "## Изменения (`changes`)" not in system  # the request's fields are not its job
    assert system.endswith(aa.KNOWLEDGE)
    assert "Коробки ванной и санузла — снаружи" in aa.KNOWLEDGE


def test_the_knowledge_file_keeps_internal_sizes_out() -> None:
    """Cable sections and sizes are internal, norms with point numbers live in
    a checked file of their own: none of them in the client-facing knowledge."""
    text = aa.KNOWLEDGE
    for internal in ("3×1,5", "3x2.5", "мм²", "Ø", "п. ", "ПУЭ п", "ДБН В."):
        assert internal not in text, internal
    assert "ЧЕРНОВИК" in text


def test_sections_split_by_level_two_headings() -> None:
    intro, sections = aa._sections("# T\nвступление\n## A\nа\n### a1\n## B\nб\n")
    assert intro == "# T\nвступление\n"
    assert list(sections) == ["A", "B"] and "### a1" in sections["A"]


# --- The data -------------------------------------------------------------------------------


def test_object_context_has_the_way_to_the_panel_and_the_group() -> None:
    text = aa.object_context(CARDS, ["point:s1"])
    lines = text.splitlines()
    assert lines[0].startswith("- point:s1 «Розетка із заземленням · № 21»: Приміщення: Кухня")
    assert "путь до щита (point:s1): wire:wire_12 → box:box_3 → wire:wire_2" in text
    for key in ("wire:wire_12", "box:box_3", "wire:wire_2", "device:QF4"):
        assert f"- {key} «" in text
    assert "block" not in text and "posts" not in text
    assert aa.object_context(CARDS, ["point:s1"], chain=False).count("\n- ") == 1  # + the group
    assert aa.object_context(None, ["point:s1"]) == ""
    assert aa.object_context(CARDS, ["point:nope"]) == ""


def test_object_context_is_capped() -> None:
    many = Cards({f"point:p{n}": {"title": f"Т{n}", "rows": []} for n in range(40)})
    text = aa.object_context(many, list(many.objects))
    assert text.count("- point:") == aa.MAX_CARDS


def test_refs_are_only_objects_of_the_build() -> None:
    refs = ["point:s1", "point:nope", "lane:kitchen.w1.wire_12", "point:s1", " room:kitchen "]
    assert aa.filter_refs(refs, CARDS) == ("point:s1", "wire:wire_12", "room:kitchen")
    assert aa.filter_refs(refs, None) == ()


@pytest.mark.parametrize(
    ("text", "found"),
    [
        ("Автомат QF4 защищает линию.", ["QF4"]),
        ("Это линия wire_12.", ["wire_"]),
        ("Коробка box_3 в коридоре.", ["box_"]),
        ("Смотрите point:s1 на плане.", ["point:s"]),
        ("Это поле в YAML.", ["YAML"]),
        ("Розетка k_sock_5 у холодильника.", ["k_sock_5"]),
        ("Линия идёт через коробку К3 в коридоре, автомат C16.", []),
        ("Кухня (kitchen) — тут.", []),  # an id without an underscore is a plain word
    ],
)
def test_internal_names(text: str, found: list[str]) -> None:
    assert aa.internals(text, {"k_sock_5", "kitchen"}) == found


def test_the_variant_in_words() -> None:
    plain = aa.variant_text(None, None)
    assert "раскладка: стандарт" in plain and "трасса: по потолку" in plain
    assert "по осям помещения" in plain  # the path of the standard mode
    assert "гофра: без гофры" in plain
    chosen = aa.variant_text(
        "mode: economy\nroute: floor\n", "mode: proper\nconduit: walls\nlight_wiring: chain\n"
    )
    assert "премиум" in chosen and "по полу" in chosen  # variant.yaml over electrical.yaml
    assert "гофра на потолке и в стенах" in chosen and "цепочкой" in chosen
    assert aa.variant_text("mode: [", "- 1") == plain  # broken YAML — as the defaults
    assert "гофра: гофра на потолке" in aa.variant_text("mode: proper\n", None)


def test_the_second_calls_message() -> None:
    prompt = aa.answer_prompt(
        thread="- [Иван, client]: Почему кабель через коридор?",
        brief="- kitchen — Кухня",
        topic="drawing",
        about="lane:kitchen.w1.wire_12",
        refs=["point:s1"],
        cards=CARDS,
        variant="- трасса: по потолку",
        draft="",
        personal_rule="Это личный проект",
    )
    assert "Выбранный на чертеже объект: wire:wire_12" in prompt
    assert "Почему кабель через коридор?" in prompt and "- трасса: по потолку" in prompt
    assert "- wire:wire_12 «QF4: К3 → Розетка" in prompt and "- point:s1 «" in prompt
    assert "Черновик" not in prompt and prompt.endswith("Это личный проект")


@pytest.mark.parametrize(
    ("raw", "message"),
    [
        ("{", "не JSON"),
        ([1], "не объект"),
        ({"known": "да", "reply": "", "refs": []}, "known"),
        ({"known": True, "reply": 5, "refs": []}, "reply"),
        ({"known": True, "reply": "", "refs": [1]}, "refs"),
        ({"known": True, "reply": "", "refs": [], "forward": "вопрос"}, "forward"),
    ],
)
def test_parse_answer_rejects_wrong_shape(raw: Any, message: str) -> None:
    with pytest.raises(aa.AnswerError, match=message):
        aa.parse_answer(raw)


def test_parse_answer_from_json_text() -> None:
    parsed = aa.parse_answer('{"known": true, "reply": " Да. ", "refs": ["point:s1"]}')
    assert parsed == aa.Reasoned(True, "Да.", ("point:s1",))


def test_the_second_call_needs_a_priced_model() -> None:
    with pytest.raises(ValueError, match="нет цены модели claude-new"):
        aa.make_answer_backend("api", model="claude-new")
    assert aa.DEFAULT_ANSWER_MODEL == "claude-sonnet-5-5"
    api = aa.make_answer_backend("api")()
    code = aa.make_answer_backend("claude-code", model="claude-new")()  # the subscription
    for backend in (api, code):
        assert backend.schema == aa.ANSWER_SCHEMA  # type: ignore[attr-defined]
        assert backend.system == aa.answer_system()  # type: ignore[attr-defined]
        assert backend.sources is False  # type: ignore[attr-defined]
    assert api.max_tokens == aa.ANSWER_MAX_TOKENS  # type: ignore[attr-defined]
    assert code.max_budget_usd == aa.ANSWER_BUDGET_USD  # type: ignore[attr-defined]
    assert api.model == "claude-sonnet-5-5"  # type: ignore[attr-defined]
    with pytest.raises(ValueError, match=r"claude-code \| api"):
        aa.make_answer_backend("local")


# --- One answer -----------------------------------------------------------------------------


def test_a_simple_question_about_the_drawing_is_the_first_calls(tmp_path: Path) -> None:
    backend, make = _second([])
    done = aa.respond(make, _question(), tmp_path)
    assert done.answer == aa.Answer(
        "drawing", ("point:s1",), "Это розетка на кухне, высота 300 мм."
    )
    assert backend.prompts == [] and done.usage == [] and not done.unsure


def test_refs_fall_back_to_the_selected_object(tmp_path: Path) -> None:
    done = aa.respond(None, _question(refs=("point:nope",)), tmp_path)
    assert done.answer is not None and done.answer.refs == ("point:s1",)


def test_no_object_under_a_drawing_answer_is_answered_by_the_brief(tmp_path: Path) -> None:
    done = aa.respond(None, _question(refs=("point:nope",), about=""), tmp_path)
    assert done.answer is not None and done.answer.refs == () and not done.unsure
    no_build = aa.respond(None, _question(cards=None), tmp_path)
    assert no_build.answer is not None and no_build.answer.reply == _question().draft


def test_a_why_without_an_object_gets_the_brief(tmp_path: Path) -> None:
    backend, make = _second([{"known": True, "reply": WHY, "refs": []}])
    q = _question(refs=(), about="", cards=None, needs_reasoning=True, draft="")
    done = aa.respond(make, q, tmp_path)
    assert done.answer == aa.Answer("drawing", (), WHY)
    assert "сборки нет или объект не найден" in backend.prompts[0]


@pytest.mark.parametrize("topic", ["estimate", "other"])
def test_the_estimate_and_the_rest_are_the_first_calls_words(topic: str, tmp_path: Path) -> None:
    backend, make = _second([])
    q = _question(topic=topic, needs_reasoning=True, forward="Сколько стоит?")
    done = aa.respond(make, q, tmp_path)
    assert done.answer == aa.Answer(topic, (), q.draft, "Сколько стоит?")
    assert backend.prompts == [] and not done.unsure
    empty = aa.respond(make, _question(topic=topic, draft=""), tmp_path)
    assert empty.answer is None and empty.unsure


def test_why_goes_to_the_second_call_with_the_data(tmp_path: Path) -> None:
    backend, make = _second([{"known": True, "reply": WHY, "refs": ["box:box_3", "x:y"]}])
    q = _question(needs_reasoning=True, draft="", variant="- трасса: по потолку")
    done = aa.respond(make, q, tmp_path)
    assert done.answer == aa.Answer("drawing", ("box:box_3",), WHY)
    assert len(done.usage) == 1 and done.problem == ""
    prompt = backend.prompts[0]
    assert "путь до щита (point:s1)" in prompt and "- device:QF4 «" in prompt
    assert "- трасса: по потолку" in prompt and "Почему так?" in prompt


def test_mounting_always_goes_to_the_second_call(tmp_path: Path) -> None:
    say = "Гофра защищает кабель и позволяет заменить его без вскрытия."
    backend, make = _second([{"known": True, "reply": say, "refs": []}])
    q = _question(topic="mounting", refs=(), about="", needs_reasoning=False, draft="")
    done = aa.respond(make, q, tmp_path)
    assert done.answer == aa.Answer("mounting", (), say) and len(backend.prompts) == 1
    assert aa.respond(None, q, tmp_path).unsure  # no second call — «уточню у студии»


def test_no_answer_in_the_data_is_said_in_own_words(tmp_path: Path) -> None:
    said = "В чертеже причина этого поворота не записана. Это решает студия. Отправить ей вопрос?"
    ask = "Почему линия розетки идёт через коридор?"
    _, make = _second(
        [{"known": False, "reply": said, "refs": ["point:s1"], "forward": {"text": ask}}]
    )
    done = aa.respond(make, _question(needs_reasoning=True), tmp_path)
    assert done.answer == aa.Answer("drawing", (), said, ask)
    assert not done.unsure and len(done.usage) == 1 and done.problem == "в данных нет ответа"
    # An empty reply is sent back, as any bad one; twice — the template
    _, make = _second([{"known": False, "reply": "", "refs": []}] * 2)
    twice = aa.respond(make, _question(needs_reasoning=True), tmp_path)
    assert twice.answer is None and len(twice.usage) == 2


def test_a_bad_forward_of_the_second_call_is_dropped(tmp_path: Path) -> None:
    leak = {"known": False, "reply": WHY, "refs": [], "forward": {"text": "Почему QF4?"}}
    backend, make = _second([leak, leak])
    done = aa.respond(make, _question(needs_reasoning=True), tmp_path)
    assert done.answer is not None and done.answer.reply == WHY and done.answer.forward == ""
    assert "forward.text" in backend.prompts[1] and "forward.text" in done.problem


def test_internal_names_are_sent_back_once(tmp_path: Path) -> None:
    bad = {"known": True, "reply": "Линия wire_12 от QF4.", "refs": []}
    good = {"known": True, "reply": WHY, "refs": []}
    backend, make = _second([bad, good])
    done = aa.respond(make, _question(needs_reasoning=True), tmp_path)
    assert done.answer is not None and done.answer.reply == WHY
    assert done.answer.refs == ("point:s1",)  # none named — the first call's
    assert "wire_" in backend.prompts[1] and "QF4" in backend.prompts[1]
    assert len(done.usage) == 2
    _, make = _second([bad, {**bad, "reply": "Точка k_sock_5."}])
    twice = aa.respond(make, _question(needs_reasoning=True), tmp_path)
    assert twice.answer is None and not twice.unsure and "k_sock_5" in twice.problem


@pytest.mark.parametrize(
    ("failure", "spent"),
    [
        (AnalyzerError("нет ключа"), 0),
        (AnalyzerError("max_tokens", Usage("claude-sonnet-5-5", output_tokens=3000)), 1),
        (ConnectionError("сети нет"), 0),
    ],
)
def test_a_failed_second_call_forwards(failure: Exception, spent: int, tmp_path: Path) -> None:
    _, make = _second([failure])
    done = aa.respond(make, _question(needs_reasoning=True), tmp_path)
    assert done.answer is None and not done.unsure and "ИИ недоступен" in done.problem
    assert len(done.usage) == spent


def test_a_broken_second_answer_forwards(tmp_path: Path) -> None:
    _, make = _second([{"known": "?"}])
    done = aa.respond(make, _question(needs_reasoning=True), tmp_path)
    assert done.answer is None and not done.unsure and "не разобран" in done.problem

    def broken() -> FakeBackend:
        raise RuntimeError("нет пакета")

    assert "нет пакета" in aa.respond(broken, _question(needs_reasoning=True), tmp_path).problem
