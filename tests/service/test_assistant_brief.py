"""The brief of the project for the chat assistant (service/analysis/assistant_brief.py): rooms,
zones, points with notes and the panel groups from the YAML texts, tolerant of broken files."""

from __future__ import annotations

import pytest

from floorplan_engine.service.analysis.assistant_brief import ProjectBrief
from tests.service.test_assistant import FILES, ROOM_YAML


@pytest.fixture
def brief() -> ProjectBrief:
    return ProjectBrief.from_files(FILES)


def test_brief_from_files(brief: ProjectBrief) -> None:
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
    brief = ProjectBrief.from_files({"room.yaml": "rooms: [", "electrical.yaml": "- 1"})
    assert brief.rooms == ()
    assert brief.text() == "- помещений нет"


def test_brief_room_without_points() -> None:
    brief = ProjectBrief.from_files({"room.yaml": ROOM_YAML})
    assert "    - точек нет" in brief.text()


def test_ids_of_rooms_points_and_groups(brief: ProjectBrief) -> None:
    assert {"kitchen", "k_sock_5", "QF3", "QF4"} <= brief.ids
