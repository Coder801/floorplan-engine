"""The chat assistant, agent 1 (service/analysis/assistant.py): the prompt, the envelope and its
check against the project, one run with a retry, a question answered by the first call or
escalated to the second — on a fake backend, no model calls."""

from __future__ import annotations

import copy
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

import pytest

from floorplan_engine.service.analysis import assistant as a
from floorplan_engine.service.analysis import assistant_answer as aa
from floorplan_engine.service.analysis.assistant_brief import ProjectBrief
from floorplan_engine.service.analysis.check_answer import Said
from floorplan_engine.service.analysis.llm_backends import AnalyzerError, Reply, Usage
from floorplan_engine.service.analysis.quick_replies import Cards

ROOM_YAML = """
units: mm
rooms:
  - id: kitchen
    name: Кухня-вітальня
    zones:
      - { name: Кухня, walls: [w1] }
      - { name: Вітальня, walls: [w3] }
    walls: []
  - id: bedroom
    name: Спальня
    walls: []
"""
ELECTRICAL_YAML = """
groups:
  QF3: { name: Розетки кухні }
  QF4: {}
points:
  - { id: k_sock_1, room: kitchen, type: socket, wall: w1, offset: 300, height: 1100 }
  - { id: k_sock_5, room: kitchen, type: socket, note: холодильник, group: QF3,
      wall: w1, offset: 2600, height: 300 }
  - { id: b_sw_1, room: bedroom, type: switch, wall: w1, offset: 150, height: 900 }
"""
FILES = {"room.yaml": ROOM_YAML, "electrical.yaml": ELECTRICAL_YAML}
KITCHEN: dict[str, Any] = {
    "kind": "modification",
    "summary": "Кухня: 2 розетки у рабочей поверхности; холодильник — отдельной линией.",
    "changes": [
        {
            "action": "add",
            "element": "socket",
            "room": "kitchen",
            "quantity": 2,
            "location": "у рабочей поверхности",
            "target": None,
            "appliance": None,
            "height_mm": None,
            "detail": "",
        },
        {
            "action": "separate_circuit",
            "element": "socket",
            "room": None,
            "quantity": 1,
            "location": "у холодильника",
            "target": "k_sock_5",
            "appliance": "холодильник",
            "height_mm": None,
            "detail": "",
        },
    ],
    "clarify": [],
    "reply": "Понял так: на кухне ещё две розетки у рабочей поверхности, холодильник — "
    "отдельной линией. Верно?",
}
SAID = Said(
    author="user",
    role="client",
    label="Иван",
    text="На кухне хочу добавить ещё две розетки возле рабочей поверхности, а возле "
    "холодильника сделать отдельную линию",
)


@pytest.fixture
def brief() -> ProjectBrief:
    return ProjectBrief.from_files(FILES)


@dataclass
class FakeBackend:
    """Answers with the queued envelopes in order; an exception in the queue is raised."""

    answers: list[Any]
    name: str = "fake"
    prompts: list[str] = field(default_factory=list)
    model: str = "fake"  # of the usage: a priced one gets a price

    def _next(self, prompt: str) -> Reply:
        self.prompts.append(prompt)
        answer = self.answers.pop(0)
        if isinstance(answer, Exception):
            raise answer
        return Reply(answer, Usage(model=self.model, input_tokens=100, output_tokens=50))

    def start(self, project: Path, prompt: str) -> Reply:
        return self._next(prompt)

    def follow_up(self, project: Path, prompt: str) -> Reply:
        return self._next(prompt)


def test_prompt_has_brief_thread_and_pending(brief: ProjectBrief) -> None:
    long = Said(author="user", role="client", label="", text="а" * (a.MAX_TEXT + 10))
    inp = a.AssistantInput(brief, [SAID, long], pending={"summary": "было", "status": "proposed"})
    prompt = a.assistant_prompt(inp)
    assert prompt.startswith(f"{a.TASK}.")
    assert "[Иван, client]: На кухне хочу" in prompt
    assert "[…обрезано]" in prompt
    assert "Прежняя заявка" in prompt and '"summary": "было"' in prompt
    assert '"status"' not in prompt  # only what the model needs


def test_prompt_keeps_last_messages(brief: ProjectBrief) -> None:
    many = [Said("user", "client", "", f"сообщение {n}") for n in range(a.MAX_MESSAGES + 5)]
    prompt = a.assistant_prompt(a.AssistantInput(brief, many))
    assert "сообщение 4\n" not in prompt and "сообщение 5" in prompt


def test_kitchen_example(brief: ProjectBrief) -> None:
    request, problems = a.check_request(a.parse_request(KITCHEN), brief)
    assert problems == []
    assert request.proposes
    add, line = request.changes
    assert (add.action, add.element, add.quantity, add.room) == ("add", "socket", 2, "kitchen")
    assert line.room == "kitchen"  # taken from the point
    meta = request.to_meta()
    assert meta["version"] == a.REQUEST_VERSION and meta["status"] == "proposed"
    assert meta["changes"][1]["target"] == "k_sock_5"


def test_parse_from_json_text() -> None:
    import json

    assert a.parse_request(json.dumps(KITCHEN)).kind == "modification"


@pytest.mark.parametrize(
    ("patch", "message"),
    [
        ({"kind": "rewrite"}, "kind"),
        ({"changes": "много"}, "списки"),
        ({"changes": [{"action": "paint", "element": "socket"}]}, "action"),
        ({"changes": [{"action": "add", "element": "toaster"}]}, "element"),
        ({"summary": 5}, "summary"),
    ],
)
def test_parse_rejects_wrong_shape(patch: dict[str, Any], message: str) -> None:
    raw = {**KITCHEN, **patch}
    with pytest.raises(a.AssistantError, match=message):
        a.parse_request(raw)


def test_parse_rejects_not_json() -> None:
    with pytest.raises(a.AssistantError, match="не JSON"):
        a.parse_request("{")
    with pytest.raises(a.AssistantError, match="не объект"):
        a.parse_request([1])


def _with_change(**fields: Any) -> dict[str, Any]:
    raw = copy.deepcopy(KITCHEN)
    raw["changes"][0].update(fields)
    return raw


@pytest.mark.parametrize(
    ("fields", "problem"),
    [
        ({"room": "garage"}, "помещения garage нет"),
        ({"target": "nope", "action": "move"}, "точки nope нет"),
        ({"target": "b_sw_1", "action": "move"}, "точка b_sw_1 в помещении bedroom"),
        ({"room": None}, "не указано помещение"),
        ({"action": "remove", "location": ""}, "непонятно, о какой точке"),
        ({"quantity": 0}, "quantity"),
        ({"height_mm": 5000}, "height_mm"),
        ({"element": "group", "target": "QF9", "room": None}, "группы QF9 нет"),
    ],
)
def test_check_finds_wrong_references(
    brief: ProjectBrief, fields: dict[str, Any], problem: str
) -> None:
    _, problems = a.check_request(a.parse_request(_with_change(**fields)), brief)
    assert any(problem in p for p in problems), problems


def test_group_change_needs_no_room(brief: ProjectBrief) -> None:
    raw = _with_change(element="group", target="QF3", room=None, action="change")
    _, problems = a.check_request(a.parse_request(raw), brief)
    assert problems == []


@pytest.mark.parametrize(
    ("raw", "problem"),
    [
        ({**KITCHEN, "changes": []}, "changes пустой"),
        ({**KITCHEN, "summary": ""}, "summary пустой"),
        ({**KITCHEN, "kind": "clarification", "clarify": []}, "clarify пустой"),
        ({**KITCHEN, "kind": "chat"}, "kind = chat"),
        ({**KITCHEN, "forward": {"text": "Можно?"}}, "forward только у answer и chat"),
        ({**KITCHEN, "reply": " "}, "reply пустой"),
    ],
)
def test_check_kind_against_fields(brief: ProjectBrief, raw: dict[str, Any], problem: str) -> None:
    _, problems = a.check_request(a.parse_request(raw), brief)
    assert any(problem in p for p in problems), problems


def test_clarification_may_leave_room_open(brief: ProjectBrief) -> None:
    raw = _with_change(room=None)
    raw.update(kind="clarification", clarify=["В какой комнате?"], reply="В какой комнате?")
    request, problems = a.check_request(a.parse_request(raw), brief)
    assert problems == []
    assert not request.proposes and request.to_meta()["status"] == "noted"


CHAT: dict[str, Any] = {
    "kind": "chat",
    "summary": "",
    "changes": [],
    "clarify": [],
    "reply": "Здравствуйте! Спрашивайте про проект или про ремонт — расскажу.",
}


def test_a_talk_needs_its_own_reply(brief: ProjectBrief) -> None:
    request, problems = a.check_request(a.parse_request(CHAT), brief)
    assert problems == [] and request.kind == "chat" and not request.proposes
    _, empty = a.check_request(a.parse_request({**CHAT, "reply": ""}), brief)
    assert "reply пустой" in empty
    old = a.parse_request({**CHAT, "kind": "other"})  # the older name
    assert old.kind == "chat"


def test_a_forward_is_parsed(brief: ProjectBrief) -> None:
    raw = {**CHAT, "forward": {"text": " Можно ли перенести щит? "}}
    assert a.parse_request(raw).forward == "Можно ли перенести щит?"
    assert a.parse_request({**CHAT, "forward": None}).forward == ""
    with pytest.raises(a.AssistantError, match="forward"):
        a.parse_request({**CHAT, "forward": "перенести щит"})


def test_ask_talks(brief: ProjectBrief, tmp_path: Path) -> None:
    """A greeting, a question about the renovation: the model's own reply, no template."""
    offer = {**CHAT, "forward": {"text": "Когда начнутся работы?"}}
    outcome, backend = _run(brief, [offer], tmp_path)
    assert outcome.request is None and outcome.answer is not None
    assert outcome.reply == CHAT["reply"] and outcome.forward == "Когда начнутся работы?"
    assert outcome.answer.topic == "other" and outcome.answer.refs == ()
    assert len(backend.prompts) == 1


def test_a_forward_with_an_internal_name_is_sent_back_then_dropped(
    brief: ProjectBrief, tmp_path: Path
) -> None:
    leak = {**CHAT, "forward": {"text": "Можно ли перенести QF3?"}}
    fixed = {**CHAT, "forward": {"text": "Можно ли перенести автомат кухни?"}}
    outcome, backend = _run(brief, [leak, fixed], tmp_path)
    assert outcome.forward == "Можно ли перенести автомат кухни?"
    assert "forward.text" in backend.prompts[1] and "QF3" in backend.prompts[1]
    twice, _ = _run(brief, [leak, leak], tmp_path)
    assert twice.answer is not None and twice.reply == CHAT["reply"] and twice.forward == ""
    assert "forward.text" in twice.problem


def _run(brief: ProjectBrief, answers: list[Any], tmp_path: Path) -> tuple[a.Outcome, FakeBackend]:
    backend = FakeBackend(answers)
    return a.ask(lambda: backend, a.AssistantInput(brief, [SAID]), tmp_path), backend


def test_ask_first_answer_good(brief: ProjectBrief, tmp_path: Path) -> None:
    outcome, backend = _run(brief, [KITCHEN], tmp_path)
    assert outcome.request is not None and outcome.problem == ""
    assert outcome.reply.startswith("Понял так")
    assert len(outcome.usage) == 1 and len(backend.prompts) == 1


def test_ask_retries_once_with_problems(brief: ProjectBrief, tmp_path: Path) -> None:
    outcome, backend = _run(brief, [_with_change(room="garage"), KITCHEN], tmp_path)
    assert outcome.request is not None
    assert "помещения garage нет" in backend.prompts[1]
    assert len(outcome.usage) == 2


def test_ask_gives_up_after_second_bad(brief: ProjectBrief, tmp_path: Path) -> None:
    bad = _with_change(room="garage")
    outcome, _ = _run(brief, [bad, bad], tmp_path)
    assert outcome.request is None and "garage" in outcome.problem
    assert outcome.reply == a.FORWARDED


def test_ask_backend_down(brief: ProjectBrief, tmp_path: Path) -> None:
    outcome, _ = _run(brief, [AnalyzerError("нет ключа")], tmp_path)
    assert outcome.request is None and "ИИ недоступен" in outcome.problem
    assert outcome.usage == []


def test_ask_survives_any_error(brief: ProjectBrief, tmp_path: Path) -> None:
    """Not only AnalyzerError: the SDK raises its own errors, a backend may fail to start."""
    outcome, _ = _run(brief, [ConnectionError("сети нет")], tmp_path)
    assert outcome.request is None and "сети нет" in outcome.problem

    def broken() -> FakeBackend:
        raise RuntimeError("нет пакета")

    inp = a.AssistantInput(brief, [SAID])
    assert "нет пакета" in a.ask(broken, inp, tmp_path).problem


def test_ask_counts_a_paid_refusal(brief: ProjectBrief, tmp_path: Path) -> None:
    spent = Usage(model="claude-haiku-5-5", input_tokens=1000)
    outcome, _ = _run(brief, [AnalyzerError("отказ", spent)], tmp_path)
    assert outcome.usage == [spent]


def test_a_key_needs_a_priced_model() -> None:
    """Limits count dollars: a model without a price would be free for them."""
    with pytest.raises(ValueError, match="нет цены модели claude-new"):
        a.make_assistant_backend("api", model="claude-new")
    a.make_assistant_backend("claude-code", model="claude-new")  # the subscription has no price


def test_ask_broken_envelope(brief: ProjectBrief, tmp_path: Path) -> None:
    outcome, _ = _run(brief, [{"kind": "rewrite"}], tmp_path)
    assert outcome.request is None and "не разобран" in outcome.problem


def test_backends_take_own_prompt_and_schema() -> None:
    api = a.make_assistant_backend("api")()
    code = a.make_assistant_backend("claude-code", model="claude-haiku-5-5")()
    for backend in (api, code):
        assert backend.system == a.PROMPT  # type: ignore[attr-defined]
        assert backend.schema == a.SCHEMA  # type: ignore[attr-defined]
        assert backend.sources is False  # type: ignore[attr-defined]
        assert backend.effort == "low"  # type: ignore[attr-defined]
    with pytest.raises(ValueError, match=r"claude-code \| api"):
        a.make_assistant_backend("local")


def test_schema_lists_every_point_type() -> None:
    from floorplan_engine.model.schema.electrical import PointType

    items = a.SCHEMA["properties"]["changes"]["items"]["properties"]
    assert set(items["element"]["enum"]) == {t.value for t in PointType} | {"group"}
    assert set(a.CHANGE_SCHEMA["required"]) == set(items)


# --- Questions: kind = answer (docs/assistant-answers.md, step 1) ---------------------------

QUESTION: dict[str, Any] = {
    "kind": "answer",
    "summary": "",
    "changes": [],
    "clarify": [],
    "topic": "drawing",
    "refs": ["point:k_sock_5"],
    "needs_reasoning": False,
    "reply": "Розетка у холодильника на кухне, на высоте 300 мм.",
}
CARDS = Cards(
    objects={
        "point:k_sock_5": {"title": "Розетка · № 5", "rows": [["Висота", "300 мм"]]},
        "wire:wire_3": {"title": "QF3: К1 → Розетка", "rows": [["Траса", "по стелі"]]},
    },
    chains={"point:k_sock_5": ["wire:wire_3", "point:k_sock_5"]},
)


def test_parse_a_question(brief: ProjectBrief) -> None:
    request, problems = a.check_request(a.parse_request(QUESTION), brief)
    assert problems == [] and not request.proposes
    assert (request.kind, request.topic, request.refs) == ("answer", "drawing", ("point:k_sock_5",))
    assert request.needs_reasoning is False
    old = a.parse_request(KITCHEN)  # an envelope without the new fields
    assert (old.topic, old.refs, old.needs_reasoning) == ("other", (), False)


@pytest.mark.parametrize(
    ("patch", "message"),
    [
        ({"topic": "weather"}, "topic"),
        ({"refs": "point:s1"}, "refs"),
        ({"needs_reasoning": "да"}, "needs_reasoning"),
    ],
)
def test_parse_rejects_a_wrong_question(patch: dict[str, Any], message: str) -> None:
    with pytest.raises(a.AssistantError, match=message):
        a.parse_request({**QUESTION, **patch})


@pytest.mark.parametrize(
    ("patch", "problem"),
    [
        ({"changes": KITCHEN["changes"]}, "kind = answer — changes и clarify"),
        ({"reply": ""}, "reply пустой"),
        ({"reply": "Это QF3."}, "внутренние обозначения (QF3)"),
        ({"reply": "Это k_sock_5."}, "внутренние обозначения (k_sock_5)"),
    ],
)
def test_check_a_question(brief: ProjectBrief, patch: dict[str, Any], problem: str) -> None:
    _, problems = a.check_request(a.parse_request({**QUESTION, **patch}), brief)
    assert any(problem in p for p in problems), problems


def test_a_question_for_the_second_call_may_have_no_reply(brief: ProjectBrief) -> None:
    for patch in ({"needs_reasoning": True}, {"topic": "mounting"}):
        _, problems = a.check_request(a.parse_request({**QUESTION, **patch, "reply": ""}), brief)
        assert problems == [], patch
    # The estimate and the rest are the first call's own words
    for topic in ("estimate", "other"):
        raw = {**QUESTION, "topic": topic, "reply": ""}
        _, problems = a.check_request(a.parse_request(raw), brief)
        assert "reply пустой" in problems, topic


def test_a_request_reply_with_an_id_is_sent_back(brief: ProjectBrief, tmp_path: Path) -> None:
    bad = {**KITCHEN, "reply": "Понял так: на QF3 ещё две розетки. Верно?"}
    outcome, backend = _run(brief, [bad, KITCHEN], tmp_path)
    assert outcome.request is not None and "QF3" in backend.prompts[1]


def _ask(
    brief: ProjectBrief, first: list[Any], second: list[Any], tmp_path: Path, **inp: Any
) -> tuple[a.Outcome, FakeBackend, FakeBackend]:
    one, two = FakeBackend(first), FakeBackend(second)
    fields: dict[str, Any] = {"cards": CARDS, **inp}
    outcome = a.ask(lambda: one, a.AssistantInput(brief, [SAID], **fields), tmp_path, lambda: two)
    return outcome, one, two


def test_ask_answers_a_simple_question(brief: ProjectBrief, tmp_path: Path) -> None:
    outcome, one, two = _ask(brief, [QUESTION], [], tmp_path, about="point:k_sock_5")
    assert outcome.request is None and outcome.answer is not None
    assert outcome.reply == QUESTION["reply"] and outcome.answer.refs == ("point:k_sock_5",)
    assert len(outcome.usage) == 1 and two.prompts == []
    # The first call sees the selected object's card
    assert "Заказчик выбрал на чертеже объект point:k_sock_5" in one.prompts[0]
    assert "- point:k_sock_5 «Розетка · № 5»: Висота: 300 мм" in one.prompts[0]


def test_ask_escalates_a_why(brief: ProjectBrief, tmp_path: Path) -> None:
    why = {**QUESTION, "needs_reasoning": True, "reply": ""}
    said = "Линия идёт по потолку от коробки К1."
    second = [{"known": True, "reply": said, "refs": ["wire:wire_3"]}]
    outcome, _, two = _ask(brief, [why], second, tmp_path, variant="- трасса: по потолку")
    assert outcome.answer == aa.Answer("drawing", ("wire:wire_3",), said)
    assert outcome.reply == said and len(outcome.usage) == 2
    assert "путь до щита (point:k_sock_5): wire:wire_3" in two.prompts[0]
    assert "- трасса: по потолку" in two.prompts[0]


def test_ask_answers_by_the_brief_without_an_object(brief: ProjectBrief, tmp_path: Path) -> None:
    """No object of the build under a question about the drawing: the first call's reply by the
    brief, not «уточню у студии»."""
    outcome, _, two = _ask(brief, [{**QUESTION, "refs": ["point:gone"]}], [], tmp_path)
    assert outcome.answer is not None and not outcome.unsure
    assert outcome.reply == QUESTION["reply"] and outcome.answer.refs == () and two.prompts == []


def test_ask_answers_the_estimate_in_its_own_words(brief: ProjectBrief, tmp_path: Path) -> None:
    said = "Смета складывается из работ, материалов и щита; цены сейчас показывает студия."
    price = {**QUESTION, "topic": "estimate", "refs": [], "reply": said}
    price["forward"] = {"text": "Сколько стоит электрика по проекту?"}
    outcome, _, two = _ask(brief, [price], [], tmp_path, personal=True)
    assert outcome.answer is not None and outcome.reply == said and two.prompts == []
    assert outcome.forward == "Сколько стоит электрика по проекту?"
    assert outcome.answer.to_meta() == {
        "topic": "estimate",
        "refs": [],
        "forward": {"text": "Сколько стоит электрика по проекту?"},
    }


def test_ask_is_unsure_without_a_second_call(brief: ProjectBrief, tmp_path: Path) -> None:
    """The template is left only where there is no model: here — no second call."""
    one = FakeBackend([{**QUESTION, "needs_reasoning": True, "reply": ""}])
    inp = a.AssistantInput(brief, [SAID], cards=CARDS, personal=True)
    outcome = a.ask(lambda: one, inp, tmp_path, None)
    assert outcome.answer is None and outcome.unsure and outcome.topic == "drawing"
    assert outcome.reply == a.UNSURE_PERSONAL
