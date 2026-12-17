"""The chat assistant, agent 1 (service/analysis/assistant.py): the brief of the project, the
prompt, the envelope and its check against the project, one run with a retry — on a fake
backend, no model calls."""

from __future__ import annotations

import copy
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

import pytest

from floorplan_engine.service.analysis import assistant as a
from floorplan_engine.service.analysis.check_answer import Said
from floorplan_engine.service.analysis.llm_backends import AnalyzerError, Reply, Usage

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
def brief() -> a.ProjectBrief:
    return a.ProjectBrief.from_files(FILES)


@dataclass
class FakeBackend:
    """Answers with the queued envelopes in order; an exception in the queue is raised."""

    answers: list[Any]
    name: str = "fake"
    prompts: list[str] = field(default_factory=list)

    def _next(self, prompt: str) -> Reply:
        self.prompts.append(prompt)
        answer = self.answers.pop(0)
        if isinstance(answer, Exception):
            raise answer
        return Reply(answer, Usage(model="fake", input_tokens=100, output_tokens=50))

    def start(self, project: Path, prompt: str) -> Reply:
        return self._next(prompt)

    def follow_up(self, project: Path, prompt: str) -> Reply:
        return self._next(prompt)


def test_brief_from_files(brief: a.ProjectBrief) -> None:
    assert brief.room_ids == {"kitchen", "bedroom"}
    kitchen = brief.rooms[0]
    assert kitchen.zones == ("Кухня", "Вітальня")
    assert [p.id for p in kitchen.points] == ["k_sock_1", "k_sock_5"]
    assert brief.groups == {"QF3": "Розетки кухні", "QF4": ""}
    text = brief.text()
    assert "kitchen — Кухня-вітальня (зоны: Кухня, Вітальня)" in text
    assert "k_sock_5: socket (холодильник, QF3)" in text
    assert "- QF3 — Розетки кухні" in text


def test_brief_survives_broken_yaml() -> None:
    brief = a.ProjectBrief.from_files({"room.yaml": "rooms: [", "electrical.yaml": "- 1"})
    assert brief.rooms == ()
    assert brief.text() == "- помещений нет"


def test_brief_room_without_points() -> None:
    brief = a.ProjectBrief.from_files({"room.yaml": ROOM_YAML})
    assert "    - точек нет" in brief.text()


def test_prompt_has_brief_thread_and_pending(brief: a.ProjectBrief) -> None:
    long = Said(author="user", role="client", label="", text="а" * (a.MAX_TEXT + 10))
    inp = a.AssistantInput(brief, [SAID, long], pending={"summary": "было", "status": "proposed"})
    prompt = a.assistant_prompt(inp)
    assert prompt.startswith(f"{a.TASK}.")
    assert "[Иван, client]: На кухне хочу" in prompt
    assert "[…обрезано]" in prompt
    assert "Прежняя заявка" in prompt and '"summary": "было"' in prompt
    assert '"status"' not in prompt  # only what the model needs


def test_prompt_keeps_last_messages(brief: a.ProjectBrief) -> None:
    many = [Said("user", "client", "", f"сообщение {n}") for n in range(a.MAX_MESSAGES + 5)]
    prompt = a.assistant_prompt(a.AssistantInput(brief, many))
    assert "сообщение 4\n" not in prompt and "сообщение 5" in prompt


def test_kitchen_example(brief: a.ProjectBrief) -> None:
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
    brief: a.ProjectBrief, fields: dict[str, Any], problem: str
) -> None:
    _, problems = a.check_request(a.parse_request(_with_change(**fields)), brief)
    assert any(problem in p for p in problems), problems


def test_group_change_needs_no_room(brief: a.ProjectBrief) -> None:
    raw = _with_change(element="group", target="QF3", room=None, action="change")
    _, problems = a.check_request(a.parse_request(raw), brief)
    assert problems == []


@pytest.mark.parametrize(
    ("raw", "problem"),
    [
        ({**KITCHEN, "changes": []}, "changes пустой"),
        ({**KITCHEN, "summary": ""}, "summary пустой"),
        ({**KITCHEN, "kind": "clarification", "clarify": []}, "clarify пустой"),
        ({**KITCHEN, "kind": "other"}, "kind = other"),
        ({**KITCHEN, "reply": " "}, "reply пустой"),
    ],
)
def test_check_kind_against_fields(
    brief: a.ProjectBrief, raw: dict[str, Any], problem: str
) -> None:
    _, problems = a.check_request(a.parse_request(raw), brief)
    assert any(problem in p for p in problems), problems


def test_clarification_may_leave_room_open(brief: a.ProjectBrief) -> None:
    raw = _with_change(room=None)
    raw.update(kind="clarification", clarify=["В какой комнате?"], reply="В какой комнате?")
    request, problems = a.check_request(a.parse_request(raw), brief)
    assert problems == []
    assert not request.proposes and request.to_meta()["status"] == "noted"


def test_other_is_forwarded(brief: a.ProjectBrief) -> None:
    raw = {"kind": "other", "summary": "", "changes": [], "clarify": [], "reply": a.FORWARDED}
    request, problems = a.check_request(a.parse_request(raw), brief)
    assert problems == [] and request.reply == a.FORWARDED


def _run(
    brief: a.ProjectBrief, answers: list[Any], tmp_path: Path
) -> tuple[a.Outcome, FakeBackend]:
    backend = FakeBackend(answers)
    return a.ask(lambda: backend, a.AssistantInput(brief, [SAID]), tmp_path), backend


def test_ask_first_answer_good(brief: a.ProjectBrief, tmp_path: Path) -> None:
    outcome, backend = _run(brief, [KITCHEN], tmp_path)
    assert outcome.request is not None and outcome.problem == ""
    assert outcome.reply.startswith("Понял так")
    assert len(outcome.usage) == 1 and len(backend.prompts) == 1


def test_ask_retries_once_with_problems(brief: a.ProjectBrief, tmp_path: Path) -> None:
    outcome, backend = _run(brief, [_with_change(room="garage"), KITCHEN], tmp_path)
    assert outcome.request is not None
    assert "помещения garage нет" in backend.prompts[1]
    assert len(outcome.usage) == 2


def test_ask_gives_up_after_second_bad(brief: a.ProjectBrief, tmp_path: Path) -> None:
    bad = _with_change(room="garage")
    outcome, _ = _run(brief, [bad, bad], tmp_path)
    assert outcome.request is None and "garage" in outcome.problem
    assert outcome.reply == a.FORWARDED


def test_ask_backend_down(brief: a.ProjectBrief, tmp_path: Path) -> None:
    outcome, _ = _run(brief, [AnalyzerError("нет ключа")], tmp_path)
    assert outcome.request is None and "ИИ недоступен" in outcome.problem
    assert outcome.usage == []


def test_ask_survives_any_error(brief: a.ProjectBrief, tmp_path: Path) -> None:
    """Not only AnalyzerError: the SDK raises its own errors, a backend may fail to start."""
    outcome, _ = _run(brief, [ConnectionError("сети нет")], tmp_path)
    assert outcome.request is None and "сети нет" in outcome.problem

    def broken() -> FakeBackend:
        raise RuntimeError("нет пакета")

    inp = a.AssistantInput(brief, [SAID])
    assert "нет пакета" in a.ask(broken, inp, tmp_path).problem


def test_ask_counts_a_paid_refusal(brief: a.ProjectBrief, tmp_path: Path) -> None:
    spent = Usage(model="claude-haiku-5-5", input_tokens=1000)
    outcome, _ = _run(brief, [AnalyzerError("отказ", spent)], tmp_path)
    assert outcome.usage == [spent]


def test_a_key_needs_a_priced_model() -> None:
    """Limits count dollars: a model without a price would be free for them."""
    with pytest.raises(ValueError, match="нет цены модели claude-new"):
        a.make_assistant_backend("api", model="claude-new")
    a.make_assistant_backend("claude-code", model="claude-new")  # the subscription has no price


def test_ask_broken_envelope(brief: a.ProjectBrief, tmp_path: Path) -> None:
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
