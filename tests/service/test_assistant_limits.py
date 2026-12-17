"""Spend limits of the chat assistant (service/db/assistant_limits.py): over a limit the model is
not called, the message waits for the studio and the assistant says so once; only the assistant's
own calls of this day and month count; the admin's sums and switch; what the studio and the client
see of it."""

from __future__ import annotations

import uuid
from datetime import timedelta
from pathlib import Path
from typing import Any

import pytest
from sqlalchemy import Engine, select

from floorplan_engine.service import assistant_chat as ac
from floorplan_engine.service.analysis import assistant as asst
from floorplan_engine.service.api.auth import Auth, AuthConfig
from floorplan_engine.service.db import assistant_limits as al
from floorplan_engine.service.db.models import Project, QuestionThread, ThreadMessage, Usage
from floorplan_engine.service.db.session import make_sessions
from tests.service.test_assistant_chat import ADD, World
from tests.service.test_viewer_threads import SECRET


@pytest.fixture
def world(pg: Engine, tmp_path: Path) -> World:
    return World(Auth(AuthConfig(SECRET, "http://t"), make_sessions(pg)), tmp_path)


def _spend(world: World, usd: float, **fields: Any) -> None:
    with world.auth.db() as db:
        row: dict[str, Any] = {"kind": al.KIND, "backend": "api", "round": 1, **fields}
        db.add(Usage(project_id=uuid.UUID(world.pid), cost_usd=usd, **row))


def _set(world: World, **fields: Any) -> None:
    with world.auth.db() as db:
        project = db.get_one(Project, uuid.UUID(world.pid))
        for name, value in fields.items():
            if name == "studio_usd":
                project.studio.assistant_usd = value
            else:
                setattr(project, name, value)


def _limit(world: World) -> tuple[str, str]:
    """The limit the client's next message meets and what the assistant says."""
    tid = world.say("client", "Две розетки у окна")["id"]
    assert world.backend.prompts == []  # no call
    messages = world.messages(tid)
    assert not ac.thinking(messages)
    return messages[-1].meta[ac.LIMIT], messages[-1].text


def test_project_month(world: World) -> None:
    _spend(world, al.PROJECT_MONTH_USD)
    assert _limit(world) == ("project", asst.FORWARDED)


def test_studio_month(world: World) -> None:
    _set(world, assistant_usd=100)
    _spend(world, al.STUDIO_MONTH_USD)
    assert _limit(world) == ("studio", asst.FORWARDED)


def test_platform_day(world: World) -> None:
    _set(world, assistant_usd=100, studio_usd=100)
    _spend(world, al.PLATFORM_DAY_USD)
    assert _limit(world) == ("platform", ac.OVER_TODAY)


def test_small_calls_add_up(world: World) -> None:
    """A call costs less than a hundredth of a cent: it must not be rounded to nothing."""
    _set(world, assistant_usd=0.0001)
    for _ in range(4):
        _spend(world, 0.00003)
    assert _limit(world)[0] == "project"


def test_only_this_month_and_only_the_assistant(world: World) -> None:
    _spend(world, 50, created_at=al.month_start() - timedelta(seconds=1))
    _spend(world, 50, kind="check")  # the edit after «Принять» is the studio's work
    world.answers.append(ADD)
    tid = world.say("client", "Две розетки у окна")["id"]
    assert ac.REQUEST in world.messages(tid)[-1].meta


def test_person_day(world: World, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(al, "PERSON_DAY", 2)
    world.answers += [ADD, ADD]
    for text in ("раз", "два", "три", "четыре"):
        tid = world.say("client", text)["id"]
    messages = world.messages(tid)
    assert len(world.backend.prompts) == 2
    # Said once: the fourth message waits for the studio in silence
    assert [m.author for m in messages] == ["user", "analyzer"] * 3 + ["user"]
    assert messages[5].text == ac.OVER_TODAY and messages[5].meta[ac.LIMIT] == "person"
    assert messages[3].meta[ac.REQUEST]["status"] == "superseded"  # «три» came after it
    assert not ac.thinking(messages)
    with world.auth.db() as db:  # yesterday's answers do not count
        thread = db.get_one(QuestionThread, uuid.UUID(tid))
        assert al.answers_today(db, thread) == 2
        for m in db.scalars(select(ThreadMessage).where(ThreadMessage.author == "analyzer")):
            m.created_at = al.day_start() - timedelta(hours=1)
        db.flush()
        assert al.answers_today(db, thread) == 0


def test_said_again_on_another_day(world: World) -> None:
    _set(world, assistant_usd=100, studio_usd=100)
    _spend(world, al.PLATFORM_DAY_USD)
    tid = world.say("client", "раз")["id"]
    with world.auth.db() as db:
        for m in db.scalars(select(ThreadMessage)):
            m.created_at -= timedelta(days=1)
    world.say("client", "два")
    assert [m.author for m in world.messages(tid)] == ["user", "analyzer"] * 2


def test_switched_off(world: World) -> None:
    world.answers.append(ADD)
    tid = world.say("client", "раз")["id"]
    _set(world, assistant_on=False)
    body = world.say("client", "два")
    assert body["assistant"] == {"thinking": False}
    messages = world.messages(tid)
    assert [m.author for m in messages] == ["user", "analyzer", "user"]
    assert messages[1].meta[ac.REQUEST]["status"] == "superseded"
    # Switched off while a message was waiting in the queue: silent too
    with world.auth.db() as db:
        ac.mark_pending(db.get_one(ThreadMessage, messages[-1].id))
    world.assistant.recover()
    after = world.messages(tid)
    assert len(after) == 3 and not ac.thinking(after)


def test_the_studio_sees_the_spend_the_client_does_not(world: World) -> None:
    _spend(world, 0.25)
    url = world.url("?kind=general")
    assert world.act("a").get(url).json()["assistant"] == {
        "on": True,
        "limit_usd": None,
        "default_usd": al.PROJECT_MONTH_USD,
        "month_usd": 0.25,
        "over": None,
    }
    _set(world, studio_usd=0.2)
    assert world.act("a").get(url).json()["assistant"]["over"] == "studio"
    # The client — only whether the assistant answers: the heading of the chat
    assert world.act("client").get(url).json()["assistant"] == {"on": True}
    assert "assistant" not in world.act("client").get(world.url("?kind=note")).json()
    assert "assistant" not in world.act("installer").get(url).json()
    _set(world, assistant_on=False)
    assert world.act("client").get(url).json()["assistant"] == {"on": False}
    assert "assistant" not in world.act("a").get(world.url()).json()  # question threads
