from __future__ import annotations

import json
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

import pytest
import yaml

from floorplan_engine.service.analysis import llm_analyzer, llm_backends
from floorplan_engine.service.analysis.llm_analyzer import FIX_ATTEMPTS, USAGE_FILE, LlmAnalyzer
from floorplan_engine.service.analysis.llm_backends import AnalyzerError, Reply, Usage
from floorplan_engine.validation.validate import validate_project

ROOM: dict[str, Any] = {
    "name": "Тест",
    "default_wall_thickness": 120,
    "default_wall_material": "brick",  # in the source: no material question by code (defaults)
    "source": "photo",
    "rooms": [
        {
            "id": "r",
            "name": "Комната",
            "walls": [{"id": f"w{k}", "length": n} for k, n in enumerate([3000, 4000] * 2, 1)],
        }
    ],
}
BROKEN = {**ROOM, "rooms": [{**ROOM["rooms"][0], "walls": ROOM["rooms"][0]["walls"][:3]}]}
INTAKE = {"sources": [{"file": "source/plan.pdf"}], "questions": []}


def _envelope(
    room: dict[str, Any] | None,
    resolved: list[str] | None = None,
    intake: dict[str, Any] | None = None,
) -> dict[str, Any]:
    text = yaml.safe_dump(intake or INTAKE, allow_unicode=True)
    files = [{"name": "intake.yaml", "content": text}]
    if room is not None:
        files.append({"name": "room.yaml", "content": yaml.safe_dump(room, allow_unicode=True)})
    return {"files": files, "resolved": resolved or [], "summary": "готово"}


@dataclass
class FakeBackend:
    replies: list[dict[str, Any]]
    name: str = "fake"
    prompts: list[str] = field(default_factory=list)

    def _next(self, prompt: str) -> Reply:
        self.prompts.append(prompt)
        usage = Usage("claude-opus-5-5", input_tokens=1_000_000, output_tokens=100_000).priced()
        return Reply(self.replies.pop(0), usage)

    def start(self, project: Path, prompt: str) -> Reply:
        return self._next(prompt)

    def follow_up(self, project: Path, prompt: str) -> Reply:
        return self._next(prompt)


def _project(tmp_path: Path) -> Path:
    (tmp_path / "source").mkdir()
    (tmp_path / "source" / "plan.pdf").write_bytes(b"%PDF-1.4")
    return tmp_path


def test_valid_model_in_one_call(tmp_path: Path) -> None:
    project = _project(tmp_path)
    backend = FakeBackend([_envelope(ROOM)])
    result = LlmAnalyzer(lambda: backend).analyze(project, 1)
    assert result.done and result.calls == 1
    assert result.cost_usd == pytest.approx(4.0 + 2.0)  # 1M input × $4 + 0.1M output × $20
    assert (project / "room.yaml").exists() and (project / "intake.yaml").exists()
    assert "Модели ещё нет" in backend.prompts[0]
    (record,) = [json.loads(line) for line in (project / USAGE_FILE).read_text().splitlines()]
    assert record["round"] == 1 and record["model"] == "claude-opus-5-5"


def test_validation_errors_go_back_to_model(tmp_path: Path) -> None:
    project = _project(tmp_path)
    backend = FakeBackend([_envelope(BROKEN), _envelope(ROOM)])
    result = LlmAnalyzer(lambda: backend).analyze(project, 1)
    assert result.calls == 2
    assert "не замыкается" in backend.prompts[1] or "turn" in backend.prompts[1]


def test_fix_attempts_are_limited(tmp_path: Path) -> None:
    project = _project(tmp_path)
    backend = FakeBackend([_envelope(BROKEN)] * (FIX_ATTEMPTS + 1))
    result = LlmAnalyzer(lambda: backend).analyze(project, 1)
    assert result.calls == FIX_ATTEMPTS + 1 and not backend.replies


def test_electrical_is_a_separate_step(tmp_path: Path) -> None:
    project = _project(tmp_path)
    electrical = {
        "points": [
            {
                "id": "r_socket_1",
                "room": "r",
                "wall": "w2",
                "offset": 500,
                "type": "socket",
                "height": 300,
            }
        ]
    }
    plan_reply = _envelope(ROOM)
    plan_reply["files"].append({"name": "electrical.yaml", "content": "мусор: ["})
    elec_reply = _envelope(None)
    elec_reply["files"].append({"name": "room.yaml", "content": "мусор: ["})
    elec_reply["files"].append({"name": "electrical.yaml", "content": yaml.safe_dump(electrical)})
    elec_reply["files"].append({"name": "plumbing.yaml", "content": "risers: []\n"})
    plan, elec = FakeBackend([plan_reply]), FakeBackend([elec_reply])
    result = LlmAnalyzer(lambda: plan, lambda: elec).analyze(project, 1)
    assert result.calls == 2
    assert "только план" in plan.prompts[0] and "Этот шаг — электрика." in elec.prompts[0]
    assert "--- room.yaml" in elec.prompts[0]  # electrical sees the finished plan
    # Each step writes only its own files; plumbing is switched off (model/plumbing.py)
    assert yaml.safe_load((project / "room.yaml").read_text("utf-8")) == ROOM
    assert "r_socket_1" in (project / "electrical.yaml").read_text("utf-8")
    assert "Сантехника пока выключена" in elec.prompts[0]
    assert not (project / "plumbing.yaml").exists()


def test_no_plan_no_electrical_step(tmp_path: Path) -> None:
    project = _project(tmp_path)
    plan, elec = FakeBackend([_envelope(None)]), FakeBackend([])
    result = LlmAnalyzer(lambda: plan, lambda: elec).analyze(project, 1)
    assert result.calls == 1 and not elec.prompts


def test_text_answers_are_offered_and_resolved(tmp_path: Path) -> None:
    project = _project(tmp_path)
    (project / "room.yaml").write_text(yaml.safe_dump(ROOM, allow_unicode=True), "utf-8")
    intake = {"questions": [{"id": "q1", "stage": "plan", "text": "?", "severity": "minor"}]}
    (project / "intake.yaml").write_text(yaml.safe_dump(intake, allow_unicode=True), "utf-8")
    (project / "answers.yaml").write_text("answers:\n  q1: { text: обмера нет }\n", "utf-8")
    backend = FakeBackend([_envelope(ROOM, resolved=["q1"], intake=intake)])
    LlmAnalyzer(lambda: backend).analyze(project, 2)
    assert "q1: обмера нет" in backend.prompts[0] and "Текущая модель" in backend.prompts[0]
    answers = yaml.safe_load((project / "answers.yaml").read_text("utf-8"))
    assert answers["answers"]["q1"] == {"text": "обмера нет", "resolved": True}


def test_service_accumulates_llm_cost(tmp_path: Path) -> None:
    from fastapi.testclient import TestClient

    from floorplan_engine.service.api.app import create_app

    backend = FakeBackend([_envelope(ROOM)])
    client = TestClient(create_app(tmp_path / "data", LlmAnalyzer(lambda: backend), workers=0))
    pid = client.post(
        "/projects",
        data={"name": "x"},
        files=[("files", ("notes.md", "Кімната 3000 × 4000".encode(), "text/markdown"))],
    ).json()["id"]
    client.post(f"/projects/{pid}/analyze")
    info = client.get(f"/projects/{pid}").json()
    assert info["state"] == "ready", info
    assert info["llm_calls"] == 1 and info["llm_cost_usd"] == pytest.approx(6.0)


def test_unusable_sources_rejected_before_llm(tmp_path: Path) -> None:
    """The "failed" gate: nothing can be built from the source, so the model is not called."""
    from fastapi.testclient import TestClient

    from floorplan_engine.service.api.app import create_app

    backend = FakeBackend([_envelope(ROOM)])
    client = TestClient(create_app(tmp_path / "data", LlmAnalyzer(lambda: backend), workers=0))
    pid = client.post(
        "/projects",
        data={"name": "x"},
        files=[("files", ("plan.pdf", b"%PDF", "application/pdf"))],  # broken PDF
    ).json()["id"]
    client.post(f"/projects/{pid}/analyze")
    info = client.get(f"/projects/{pid}").json()
    assert info["state"] == "rejected" and info["llm_calls"] == 0
    assert "plan.pdf — не открывается" in info["message"] and "300 dpi" in info["message"]


def test_targeted_analysis_writes_only_furniture_and_the_heating_section(
    tmp_path: Path,
) -> None:
    project = _project(tmp_path)
    (project / "room.yaml").write_text(yaml.safe_dump(ROOM, allow_unicode=True), "utf-8")
    elec_text = (
        "mode: standard  # режим\n"
        "points:\n"
        "  - { id: t1, room: r, type: thermostat, wall: w2, offset: 500, height: 900 }  # А-29\n"
        "floor_heating: []\n"
    )
    (project / "electrical.yaml").write_text(elec_text, "utf-8")
    intake = yaml.safe_dump(INTAKE, allow_unicode=True)
    (project / "intake.yaml").write_text(intake, "utf-8")
    furniture = {
        "items": [{"id": "k", "room": "r", "kind": "kitchen", "at": [0, 0], "size": [600, 3000]}]
    }
    bad_zone = "floor_heating:\n  - { id: fh, room: nope, thermostat: t1 }\n"
    good_zone = "floor_heating:  # S=9,5\n  - { id: fh, room: r, thermostat: t1, area: 9.5 }\n"

    def reply(zone: str) -> dict[str, Any]:
        files = [
            {"name": "furniture.yaml", "content": yaml.safe_dump(furniture)},
            {"name": "floor_heating.yaml", "content": zone},
            {"name": "room.yaml", "content": "мусор: ["},  # not this step's file
            {"name": "intake.yaml", "content": "мусор: ["},
        ]
        return {"files": files, "resolved": [], "summary": "мебель и тёплый пол"}

    backend = FakeBackend([reply(bad_zone), reply(good_zone)])
    analyzer = LlmAnalyzer(lambda: backend, stages=("furniture", "floor_heating"))
    result = analyzer.analyze(project, 2)
    assert result.calls == 2 and "Точечный разбор" in backend.prompts[0]
    assert "floor_heating[0].room" in backend.prompts[1]  # the error went back to the model
    assert yaml.safe_load((project / "room.yaml").read_text("utf-8")) == ROOM
    assert (project / "intake.yaml").read_text("utf-8") == intake
    assert yaml.safe_load((project / "furniture.yaml").read_text("utf-8")) == furniture
    text = (project / "electrical.yaml").read_text("utf-8")
    assert text.startswith(elec_text.split("floor_heating")[0])  # the rest and its comments
    assert "# S=9,5" in text and yaml.safe_load(text)["floor_heating"][0]["area"] == 9.5


def test_targeted_analysis_needs_a_model_and_known_stages(tmp_path: Path) -> None:
    project = _project(tmp_path)
    with pytest.raises(AnalyzerError, match=r"room\.yaml"):
        LlmAnalyzer(lambda: FakeBackend([]), stages=("furniture",)).analyze(project, 1)
    with pytest.raises(ValueError, match="furniture, floor_heating"):
        llm_analyzer.make_analyzer("api", stages=("plan",))
    with pytest.raises(ValueError, match="LLM"):
        llm_analyzer.make_analyzer("manual", stages=("furniture",))
    made = llm_analyzer.make_analyzer("api", stages=("floor_heating", "floor_heating"))
    assert isinstance(made, LlmAnalyzer) and made.stages == ("floor_heating",)
    (step,) = made.steps()
    assert step.files == ("floor_heating.yaml",) and not step.needs_intake


def _targeted_project(tmp_path: Path, elec_text: str) -> Path:
    project = _project(tmp_path)
    (project / "room.yaml").write_text(yaml.safe_dump(ROOM, allow_unicode=True), "utf-8")
    (project / "electrical.yaml").write_text(elec_text, "utf-8")
    (project / "intake.yaml").write_text(yaml.safe_dump(INTAKE, allow_unicode=True), "utf-8")
    return project


REG_LINE = "  - { id: t1, room: r, type: thermostat, wall: w2, offset: 500, height: 900 }\n"
GOOD_ZONE = "floor_heating:\n  - { id: fh, room: r, thermostat: t1 }\n"


def test_targeted_step_leaves_text_answers_alone(tmp_path: Path) -> None:
    project = _targeted_project(tmp_path, f"points:\n{REG_LINE}floor_heating: []\n")
    answers = "answers:\n  q1: { text: розетку у окна перенести }\n"
    (project / "answers.yaml").write_text(answers, "utf-8")
    reply = {
        "files": [{"name": "floor_heating.yaml", "content": GOOD_ZONE}],
        "resolved": ["q1"],  # the step must not take it: its electrical.yaml edits are dropped
        "summary": "тёплый пол",
    }
    backend = FakeBackend([reply])
    LlmAnalyzer(lambda: backend, stages=("floor_heating",)).analyze(project, 2)
    assert "розетку у окна" not in backend.prompts[0]
    assert (project / "answers.yaml").read_text("utf-8") == answers


def test_targeted_step_sees_and_counts_only_its_own_errors(tmp_path: Path) -> None:
    # heating_rooms is not the step's: the error stays, but it is not sent and spends no attempt
    elec = f"points:\n{REG_LINE}floor_heating: []\nheating_rooms: {{ x: r }}\n"
    project = _targeted_project(tmp_path, elec)
    reply = {
        "files": [{"name": "floor_heating.yaml", "content": GOOD_ZONE}],
        "resolved": [],
        "summary": "тёплый пол",
    }
    backend = FakeBackend([reply])
    result = LlmAnalyzer(lambda: backend, stages=("floor_heating",)).analyze(project, 2)
    assert result.calls == 1
    assert "heating_rooms" not in backend.prompts[0].split("Текущая модель:")[0]
    assert "Ошибки проверки" not in backend.prompts[0]
    errors = validate_project(project).errors
    assert [e.path for e in errors] == ["heating_rooms.x"]
    assert llm_analyzer.step_errors(errors, ("floor_heating.yaml",)) == []
    assert llm_analyzer.step_errors(errors, ("electrical.yaml",)) == errors


def test_targeted_floor_heating_needs_electrical(tmp_path: Path) -> None:
    project = _project(tmp_path)
    (project / "room.yaml").write_text(yaml.safe_dump(ROOM, allow_unicode=True), "utf-8")
    backend = FakeBackend([])
    analyzer = LlmAnalyzer(lambda: backend, stages=("floor_heating",))
    with pytest.raises(AnalyzerError, match=r"electrical\.yaml нет"):
        analyzer.analyze(project, 2)
    assert not backend.prompts and not (project / "electrical.yaml").exists()


@dataclass
class PromptedFake(FakeBackend):
    """A fake with the system prompt and the model of the real backends (llm_backends.Prompted)."""

    system: str = ""
    model: str = "claude-opus-5-5"
    effort: str = "medium"


def test_each_step_gets_only_its_sections_of_the_rules(tmp_path: Path) -> None:
    project = _project(tmp_path)
    plan, elec = PromptedFake([_envelope(ROOM)]), PromptedFake([_envelope(None)])
    LlmAnalyzer(lambda: plan, lambda: elec, cache=False).analyze(project, 1)
    assert "# room.yaml — план" in plan.system and "# electrical.yaml" not in plan.system
    assert "# Черновой план по масштабу" in plan.system  # the source is a PDF
    assert "# electrical.yaml — электрика" in elec.system
    assert "# Проверка ответа" not in plan.system + elec.system
    # Plumbing switched off: its rules are not sent, the main rules say it is off
    assert "# plumbing.yaml" not in plan.system + elec.system
    assert "Сантехника пока выключена" in elec.system


def test_second_identical_run_makes_no_call(tmp_path: Path) -> None:
    project = _project(tmp_path)
    backend = FakeBackend([_envelope(ROOM)])
    LlmAnalyzer(lambda: backend).analyze(project, 1)
    assert (project / "analysis-cache.json").exists()
    again = LlmAnalyzer(lambda: backend).analyze(project, 2)  # another round, the same inputs
    assert again.done and again.calls == 0 and again.cost_usd == 0
    assert again.message == llm_analyzer.UNCHANGED and len(backend.prompts) == 1


def test_two_steps_are_cached_too(tmp_path: Path) -> None:
    project = _project(tmp_path)
    plan, elec = FakeBackend([_envelope(ROOM)]), FakeBackend([_envelope(None)])
    LlmAnalyzer(lambda: plan, lambda: elec).analyze(project, 1)
    result = LlmAnalyzer(lambda: plan, lambda: elec).analyze(project, 2)
    assert result.calls == 0 and len(plan.prompts) == len(elec.prompts) == 1


def test_the_same_inputs_again_take_the_stored_files(tmp_path: Path) -> None:
    """The project is back where the last run started (the service retries, a folder restored):
    the stored files of the step are written back, the answers too."""
    project = _project(tmp_path)
    (project / "room.yaml").write_text(yaml.safe_dump(ROOM, allow_unicode=True), "utf-8")
    intake = {"questions": [{"id": "q1", "stage": "plan", "text": "?", "severity": "minor"}]}
    (project / "intake.yaml").write_text(yaml.safe_dump(intake, allow_unicode=True), "utf-8")
    before = {p.name: p.read_bytes() for p in project.glob("*.yaml")}
    (project / "answers.yaml").write_text("answers:\n  q1: { text: обмера нет }\n", "utf-8")
    before["answers.yaml"] = (project / "answers.yaml").read_bytes()
    backend = FakeBackend([_envelope(ROOM, resolved=["q1"], intake=intake)])
    LlmAnalyzer(lambda: backend).analyze(project, 2)
    after = {p.name: p.read_bytes() for p in project.glob("*.yaml")}
    for name, data in before.items():
        (project / name).write_bytes(data)
    result = LlmAnalyzer(lambda: backend).analyze(project, 2)
    assert result.calls == 0 and result.message.startswith(llm_analyzer.FROM_CACHE)
    assert "готово" in result.message
    assert {p.name: p.read_bytes() for p in project.glob("*.yaml")} == after


def test_a_changed_source_answer_or_prompt_calls_the_model(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    project = _project(tmp_path)
    backend = FakeBackend([_envelope(ROOM)] * 4)
    LlmAnalyzer(lambda: backend).analyze(project, 1)

    (project / "source" / "plan.pdf").write_bytes(b"%PDF-1.5")  # one byte
    assert LlmAnalyzer(lambda: backend).analyze(project, 2).calls == 1

    (project / "answers.yaml").write_text("answers:\n  q9: 1800\n", "utf-8")
    assert LlmAnalyzer(lambda: backend).analyze(project, 3).calls == 1

    monkeypatch.setattr(llm_backends, "PROMPT", llm_backends.PROMPT + "Ещё правило.\n")
    assert LlmAnalyzer(lambda: backend).analyze(project, 4).calls == 1
    assert len(backend.prompts) == 4 and not backend.replies


def test_another_model_or_no_cache_calls_the_model(tmp_path: Path) -> None:
    project = _project(tmp_path)
    opus = PromptedFake([_envelope(ROOM)])
    LlmAnalyzer(lambda: opus).analyze(project, 1)
    sonnet = PromptedFake([_envelope(ROOM)], model="claude-sonnet-5-5")
    assert LlmAnalyzer(lambda: sonnet).analyze(project, 2).calls == 1
    forced = FakeBackend([_envelope(ROOM)])
    assert LlmAnalyzer(lambda: forced, cache=False).analyze(project, 3).calls == 1
    made = llm_analyzer.make_analyzer("api", cache=False)
    assert isinstance(made, LlmAnalyzer) and not made.cache


def test_a_step_left_with_errors_is_not_cached(tmp_path: Path) -> None:
    project = _project(tmp_path)
    backend = FakeBackend([_envelope(BROKEN)] * (FIX_ATTEMPTS + 1) * 2)
    LlmAnalyzer(lambda: backend).analyze(project, 1)
    assert json.loads((project / "analysis-cache.json").read_text("utf-8"))["steps"] == {}
    assert LlmAnalyzer(lambda: backend).analyze(project, 2).calls == FIX_ATTEMPTS + 1


def test_targeted_step_is_cached(tmp_path: Path) -> None:
    project = _targeted_project(tmp_path, f"points:\n{REG_LINE}floor_heating: []\n")
    reply = {
        "files": [{"name": "floor_heating.yaml", "content": GOOD_ZONE}],
        "resolved": [],
        "summary": "тёплый пол",
    }
    backend = FakeBackend([reply])
    LlmAnalyzer(lambda: backend, stages=("floor_heating",)).analyze(project, 2)
    result = LlmAnalyzer(lambda: backend, stages=("floor_heating",)).analyze(project, 3)
    assert result.calls == 0 and len(backend.prompts) == 1


def test_typical_heights_and_their_questions_are_added_by_code(tmp_path: Path) -> None:
    """The model leaves out the heights the source does not give (automation-plan step 9): the
    code puts the typical ones with `# допущение` and asks, before the core check."""
    project = _project(tmp_path)
    electrical = (
        "points:\n"
        "  - { id: r_socket_1, room: r, wall: w2, offset: 500, type: socket }  # лист 3\n"
        "  - { id: r_switch_1, room: r, wall: w1, offset: 300, type: switch }\n"
        "board: { room: r, wall: w4, offset: 200 }\n"
    )
    reply = _envelope(ROOM)
    reply["files"].append({"name": "electrical.yaml", "content": electrical})
    backend = FakeBackend([reply])
    result = LlmAnalyzer(lambda: backend).analyze(project, 1)
    assert result.calls == 1  # no validation round: the heights are there
    text = (project / "electrical.yaml").read_text("utf-8")
    assert "height: 300, type: socket }  # лист 3; допущение: типовая высота" in text
    assert "height: 900, type: switch }  # допущение: типовая высота" in text
    assert "height: 1700 }  # допущение: типовая высота" in text
    questions = {
        q["id"]: q
        for q in yaml.safe_load((project / "intake.yaml").read_text("utf-8"))["questions"]
    }
    assert questions["typical_socket_height"]["target"] == "points.r_socket_1.height"
    assert questions["typical_switch_height"]["assumption"] == 900
    assert questions["typical_board_height"]["target"] == "board.height"
    assert not validate_project(project).errors
