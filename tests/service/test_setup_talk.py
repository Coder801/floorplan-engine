"""The setup chat kept on the project (service/db/setup_talk.py): the lines are checked with the
field named, a save replaces the talk and stamps every line with one time. The API side —
tests/service/test_viewer_db.py (POST /wizard with talk)."""

from __future__ import annotations

from datetime import UTC, datetime
from typing import Any

import pytest
from sqlalchemy.orm import Session

from floorplan_engine.service.db.models import Project, Studio
from floorplan_engine.service.db.setup_talk import (
    MAX_LINES,
    MAX_TEXT,
    TalkError,
    TalkLine,
    parse_talk,
    set_setup_talk,
    setup_talk,
)


def test_parse_talk_keeps_who_and_text_only() -> None:
    raw = [{"who": "assistant", "text": "Потолок?", "at": "x"}, {"who": "client", "text": "Да"}]
    assert parse_talk(raw) == [
        {"who": "assistant", "text": "Потолок?"},
        {"who": "client", "text": "Да"},
    ]
    assert parse_talk([]) == []
    assert len(parse_talk([{"who": "client", "text": "a" * MAX_TEXT}] * MAX_LINES)) == MAX_LINES


@pytest.mark.parametrize(
    ("raw", "message"),
    [
        (None, "talk: нужен список"),
        ({"who": "client"}, "talk: нужен список"),
        ([{"who": "client", "text": "a"}] * (MAX_LINES + 1), "talk: не больше 300 реплик"),
        (["a"], "talk[0]: нужен объект"),
        ([{"who": "client", "text": "a"}, {"who": "studio", "text": "a"}], "talk[1].who"),
        ([{"who": "client"}], "talk[0].text: нужен непустой текст"),
        ([{"who": "client", "text": "  "}], "talk[0].text: нужен непустой текст"),
        ([{"who": "client", "text": 5}], "talk[0].text"),
        ([{"who": "client", "text": "a" * (MAX_TEXT + 1)}], "talk[0].text: не длиннее 2000"),
    ],
)
def test_parse_talk_names_the_field(raw: Any, message: str) -> None:
    with pytest.raises(TalkError) as caught:
        parse_talk(raw)
    assert message in str(caught.value)


def test_set_setup_talk_replaces_and_stamps(db: Session) -> None:
    studio = Studio(name="А", kind="firm")
    project = Project(studio=studio, name="Кв", slug="kv")
    db.add_all([studio, project])
    db.flush()
    assert setup_talk(project) is None
    at = datetime(2026, 12, 22, 10, 0, tzinfo=UTC)
    lines: list[TalkLine] = [
        {"who": "assistant", "text": "Сколько фаз?"},
        {"who": "client", "text": "Одна"},
    ]
    stored = set_setup_talk(db, project, lines, at)
    assert stored == [{**line, "at": at.isoformat()} for line in lines]
    db.commit()
    db.expire_all()
    assert setup_talk(db.get_one(Project, project.id)) == stored
    set_setup_talk(db, project, lines[1:])
    again = setup_talk(project)
    assert again is not None and [t["text"] for t in again] == ["Одна"]
    assert again[0]["at"] != at.isoformat()
    broken: Any = [{"who": "studio", "text": "x"}]
    with pytest.raises(TalkError, match="who"):
        set_setup_talk(db, project, broken)
