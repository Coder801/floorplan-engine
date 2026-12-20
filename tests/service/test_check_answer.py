"""The answer check step (service/analysis/check_answer.py): the prompt holds the question, the
thread, the chain and the stage's model; the envelope is parsed strictly where a mistake would
write the model and leniently where a default exists; the backends are the analyzer's, with the
check's schema and without the sources. No tokens: the CLI is faked."""

from __future__ import annotations

import json
import subprocess
from pathlib import Path
from typing import Any

import pytest

from floorplan_engine.service.analysis import check_answer as ca
from floorplan_engine.service.analysis.llm_backends import PROMPT, ApiBackend, Reply, Usage


def _input(**over: Any) -> ca.CheckInput:
    data: dict[str, Any] = {
        "qid": "q7",
        "stage": "plan",
        "audience": "client",
        "text": "Ширина проёма в кухню?",
        "target": None,
        "assumption": None,
        "messages": [
            ca.Said("user", "client_code", "код: Иван", "как на кухне", accepted=True),
            ca.Said("analyzer", "", "", "уточните"),
        ],
        "accepted": "как на кухне",
        "files": {"room.yaml": "name: Кв\n"},
    }
    return ca.CheckInput(**{**data, **over})


def test_prompt_holds_the_question_thread_and_model() -> None:
    earlier = [ca.Earlier("Где кухня?", "справа")]
    errors = ["[error] room.yaml: rooms: пусто"]
    prompt = ca.check_prompt(_input(earlier=earlier, errors=errors, target="a.b", assumption=900))
    assert prompt.startswith("Проверка ответа.")
    assert "адресат: client" in prompt and "target: a.b" in prompt and "assumption: 900" in prompt
    assert "- [код: Иван, client_code] (принято студией): как на кухне" in prompt
    assert "- [ИИ]: уточните" in prompt
    assert "принятый ответ: справа" in prompt
    assert "Файлы, которые можно менять: room.yaml." in prompt
    assert "--- room.yaml\nname: Кв\n" in prompt and "rooms: пусто" in prompt
    bare = ca.check_prompt(_input(files={}, messages=[], stage=None))
    assert "Файлов этапа в модели нет." in bare and "- нет" in bare
    assert "electrical.yaml" in bare  # no stage: every model file may change
    assert "новые ошибки" in ca.retry_prompt(["x"])


def test_stage_files() -> None:
    assert ca.stage_files("plan") == ("room.yaml",)
    assert ca.stage_files("wiring") == ("room.yaml", "electrical.yaml")
    assert ca.stage_files("plumbing") == ("room.yaml", "plumbing.yaml")
    assert ca.stage_files(None) == ca.CHECK_FILES
    assert _input(stage="furniture").writable == ("room.yaml", "furniture.yaml")


def test_satisfied_envelope() -> None:
    v = ca.parse_verdict(
        json.dumps(
            {
                "verdict": "satisfied",
                "reason": " даёт ширину ",
                "changes": ["room.yaml: w2 4000 → 4100", " "],
                "files": [{"name": "room.yaml", "content": "x: 1\n"}],
                "followup": {"text": "лишнее"},
            }
        )
    )
    assert v == ca.Verdict(
        True, "даёт ширину", ["room.yaml: w2 4000 → 4100"], {"room.yaml": "x: 1\n"}
    )


def test_unsatisfied_envelope() -> None:
    v = ca.parse_verdict(
        {
            "verdict": "unsatisfied",
            "reason": "нет размера",
            "changes": ["игнорируется"],
            "files": [{"name": "room.yaml", "content": "x"}],
            "followup": {"text": " Ширина, мм? ", "audience": "boss", "severity": "major"},
        }
    )
    # Nothing is written by an unsatisfied verdict; an unknown audience falls back to the old one
    assert (v.satisfied, v.changes, v.files) == (False, [], {})
    assert v.followup == ca.Followup("Ширина, мм?", None, "major", None)


@pytest.mark.parametrize(
    ("raw", "message"),
    [
        ("не json", "не JSON"),
        ([], "не объект"),
        ({"verdict": "maybe"}, "verdict"),
        ({"verdict": "satisfied", "files": [{"name": "room.yaml"}]}, "name и content"),
        (
            {"verdict": "satisfied", "files": [{"name": "intake.yaml", "content": ""}]},
            "не пишется",
        ),
        ({"verdict": "unsatisfied", "followup": None}, "followup"),
        ({"verdict": "unsatisfied", "followup": {"text": "  "}}, "followup"),
    ],
)
def test_unusable_envelopes(raw: Any, message: str) -> None:
    with pytest.raises(ca.CheckError, match=message):
        ca.parse_verdict(raw)


def test_claude_code_backend_for_the_check(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    (tmp_path / "source").mkdir()
    (tmp_path / "source" / "plan.pdf").write_bytes(b"%PDF-1")
    calls: list[list[str]] = []

    def fake_run(cmd: list[str], **kwargs: Any) -> subprocess.CompletedProcess[str]:
        calls.append(cmd)
        out = {"structured_output": {"verdict": "satisfied"}, "session_id": "s", "usage": {}}
        return subprocess.CompletedProcess(cmd, 0, json.dumps(out), "")

    monkeypatch.setattr("shutil.which", lambda _: "/bin/claude")
    monkeypatch.setattr("subprocess.run", fake_run)
    backend = ca.make_check_backend("claude-code")()
    backend.start(tmp_path, "Проверка ответа.")
    cmd = calls[0]
    assert cmd[2] == "Проверка ответа."  # no sources listed
    schema = json.loads(cmd[cmd.index("--json-schema") + 1])
    assert schema["required"] == ["verdict", "reason", "changes", "files", "followup"]
    with pytest.raises(ValueError, match="а не manual"):
        ca.make_check_backend("manual")


def test_api_backend_for_the_check(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    (tmp_path / "source").mkdir()
    (tmp_path / "source" / "plan.pdf").write_bytes(b"%PDF-1")
    backend = ca.make_check_backend("api")()
    assert isinstance(backend, ApiBackend) and backend.schema is ca.CHECK_SCHEMA
    sent: list[Any] = []

    def call(self: ApiBackend) -> Reply:
        sent.append(list(self._messages))
        return Reply({}, Usage("m"))

    monkeypatch.setattr(ApiBackend, "_call", call)
    backend.start(tmp_path, "Проверка ответа.")
    assert sent[0][0]["content"] == [{"type": "text", "text": "Проверка ответа."}]


ROOM = """\
rooms:
  - id: kitchen
    walls:
      - { id: w1, length: 3000 }
      - { id: w2, length: 4000 }
"""
ELECTRICAL = """\
points:
  - { id: kitchen_socket_1, room: kitchen, wall: w2, offset: 500, type: socket, height: 300 }
  - { id: kitchen_light_1, room: kitchen, ceiling: [1000, 1500], type: light }
led_strips:
  - { id: kitchen_led_1, room: kitchen, wall: w2, start: 0, end: 1400 }
"""


def _note(**over: Any) -> ca.NoteInput:
    data: dict[str, Any] = {
        "number": 3,
        "author": "client",
        "anchor_key": "point:kitchen_socket_1",
        "anchor_sheet": "electrical",
        "anchor_at": {"plan": [1200.4, 50]},
        "messages": [ca.Said("user", "client", "Ольга", "поднять на 1100", accepted=True)],
        "accepted": "поднять на 1100",
        "files": {"room.yaml": ROOM, "electrical.yaml": ELECTRICAL},
    }
    return ca.NoteInput(**{**data, **over})


def test_note_element_is_the_point_or_the_wall_with_its_points() -> None:
    files = _note().files
    point = ca.note_element(files, "point:kitchen_socket_1")
    assert "kitchen_socket_1" in point and "kitchen_light_1" not in point
    wall = ca.note_element(files, "wall:kitchen.w2")
    assert "length: 4000" in wall and "kitchen_socket_1" in wall and "kitchen_led_1" in wall
    assert "kitchen_light_1" not in wall
    assert ca.note_element(files, "wall:kitchen.w1").count("kitchen_socket_1") == 0
    assert ca.note_element(files, "point:gone") == ""
    assert ca.note_element(files, "wall:hall.w1") == ""
    assert ca.note_element({"electrical.yaml": ": : :"}, "point:x") == ""  # broken YAML


def test_note_prompt_holds_the_note_anchor_and_model() -> None:
    prompt = ca.note_prompt(_note(errors=["[error] electrical.yaml: points[0]: нет высоты"]))
    assert prompt.startswith("Правка по заметке.")
    assert "номер: 3" in prompt and "автор: client" in prompt
    assert "якорь: point:kitchen_socket_1" in prompt and "лист: electrical" in prompt
    assert "место нажатия: на плане x = 1200.4, y = 50 мм модели" in prompt
    assert "Элемент в модели:\npoints:" in prompt
    assert "- [Ольга, client] (принято студией): поднять на 1100" in prompt
    assert "Файлы, которые можно менять: electrical.yaml." in prompt
    assert "--- room.yaml" in prompt and "нет высоты" in prompt
    wall = ca.note_prompt(
        _note(anchor_key="point:gone", anchor_at={"wall": "kitchen.w2", "x": 1200, "y": 900})
    )
    assert "на стене kitchen.w2: 1200 мм от левого угла, 900 мм от пола" in wall
    assert "Элемента в модели нет" in wall
    assert _note().writable == ("electrical.yaml",)


def test_a_general_thread_has_no_anchor_in_the_prompt() -> None:
    """A message to the studio without a place on the drawing: no number, sheet, click or element;
    the anchor line names the rule of analyzer_prompt.md for it."""
    inp = _note(number=0, anchor_key="", anchor_sheet="", anchor_at={})
    assert not inp.anchored and _note().anchored
    prompt = ca.note_prompt(inp)
    assert prompt.startswith("Правка по заметке.")
    assert f"якорь: {ca.NO_ANCHOR}" in prompt and "автор: client" in prompt
    for absent in ("номер:", "лист:", "место нажатия", "Элемент в модели", "Элемента в модели нет"):
        assert absent not in prompt
    assert "поднять на 1100" in prompt and "--- electrical.yaml" in prompt
    assert f"якорь: {ca.NO_ANCHOR}" in PROMPT  # the rules know the line


def test_note_envelopes() -> None:
    done = ca.parse_note_verdict(
        {
            "verdict": "satisfied",
            "reason": "поднял",
            "changes": ["electrical.yaml: kitchen_socket_1.height 300 → 1100"],
            "files": [{"name": "electrical.yaml", "content": "points: []\n"}],
            "question": "лишнее",
        }
    )
    assert (done.satisfied, done.files, done.question) == (
        True,
        {"electrical.yaml": "points: []\n"},
        None,
    )
    asked = ca.parse_note_verdict(
        {"verdict": "unsatisfied", "reason": "нет высоты", "files": [], "question": " На какой? "}
    )
    assert (asked.satisfied, asked.question, asked.files) == (False, "На какой?", {})
    for raw, message in (
        ({"verdict": "unsatisfied", "question": " "}, "question"),
        ({"verdict": "satisfied", "files": [{"name": "room.yaml", "content": ""}]}, "не пишется"),
        ({"verdict": "?"}, "verdict"),
    ):
        with pytest.raises(ca.CheckError, match=message):
            ca.parse_note_verdict(raw)
    backend = ca.make_check_backend("api", schema=ca.NOTE_SCHEMA)()
    assert isinstance(backend, ApiBackend) and backend.schema is ca.NOTE_SCHEMA
    assert ca.NOTE_SCHEMA["required"] == ["verdict", "reason", "changes", "files", "question"]


def test_each_task_has_its_section_of_the_rules() -> None:
    """The first words of a task name its section of analyzer_prompt.md."""
    for task in (ca.TASK, ca.NOTE_TASK):
        assert f"\n# {task}\n" in PROMPT
        assert f"Задание начинается словами «{task}»" in PROMPT


def test_each_task_gets_only_its_sections_of_the_rules() -> None:
    """A plan question sees the plan's rules and the question rules, not electrical; a note sees
    electrical and its own section, not the check's (prompt_sections)."""
    check = ca.check_system(_input())
    assert f"\n# {ca.TASK}\n" in check and f"\n# {ca.NOTE_TASK}\n" not in check
    assert "\n# room.yaml — план\n" in check and "\n# intake.yaml" in check
    assert "\n# electrical.yaml" not in check and len(check) < len(PROMPT)
    assert "\n# electrical.yaml" in ca.check_system(_input(stage="lighting"))
    note = ca.note_system()
    assert f"\n# {ca.NOTE_TASK}\n" in note and f"\n# {ca.TASK}\n" not in note
    assert "\n# electrical.yaml" in note and "\n# intake.yaml" not in note
    assert f"якорь: {ca.NO_ANCHOR}" in note
