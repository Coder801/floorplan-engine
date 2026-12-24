"""The chat assistant in the database (service/assistant_chat.py) through the viewer API: a
client's message in their general thread gets the assistant's answer with a change request, the
client confirms it, a new message supersedes it, a failure forwards the message to the studio;
the studio's and the installer's messages are not the assistant's; a plain question about a
selected object is answered by the code (quick_replies), a free one by the model; a thread the
assistant is answering cannot be accepted; the edit by the AI sees the confirmed request. A fake
backend runs inside the request (workers=0)."""

from __future__ import annotations

import copy
import uuid
from pathlib import Path
from typing import Any

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import Engine, select

from floorplan_engine.service import assistant_chat as ac
from floorplan_engine.service.analysis import assistant as asst
from floorplan_engine.service.analysis.check_answer import note_prompt
from floorplan_engine.service.analysis.llm_backends import AnalyzerError
from floorplan_engine.service.answer_check import gather_note
from floorplan_engine.service.api.auth import Auth, AuthConfig
from floorplan_engine.service.api.notify import Notifier
from floorplan_engine.service.api.viewer import create_viewer
from floorplan_engine.service.db import access as acc
from floorplan_engine.service.db import assistant_limits as al
from floorplan_engine.service.db import threads as th
from floorplan_engine.service.db.models import Project, QuestionThread, ThreadMessage, Usage
from floorplan_engine.service.db.session import make_sessions
from tests.service.test_assistant import FakeBackend
from tests.service.test_viewer_threads import SECRET, Setup

ADD: dict[str, Any] = {
    "kind": "modification",
    "summary": "К: ещё 2 розетки у окна.",
    "changes": [
        {
            "action": "add",
            "element": "socket",
            "room": "r",
            "quantity": 2,
            "location": "у окна",
            "target": None,
            "appliance": None,
            "height_mm": None,
            "detail": "",
        }
    ],
    "clarify": [],
    "reply": "Понял так: в комнате ещё две розетки у окна. Верно?",
}


def _moved() -> dict[str, Any]:
    raw = copy.deepcopy(ADD)
    raw["changes"][0].update(action="move", target="s1", quantity=None, location="выше")
    raw.update(summary="К: розетку s1 выше.", reply="Понял так: розетку поднять выше. Верно?")
    return raw


class World(Setup):
    """Setup of the thread tests with the assistant's queue on a fake backend; answers — the
    envelopes the fake gives in order (an exception — a failed call)."""

    def __init__(self, auth: Auth, tmp_path: Path) -> None:
        super().__init__(auth, tmp_path)
        self.answers: list[Any] = []
        self.told: list[Any] = []
        self.backend = FakeBackend(self.answers, model="claude-haiku-5-5")
        self.second: list[Any] = []  # the second call of an answer (Sonnet)
        self.reasoner = FakeBackend(self.second, model="claude-sonnet-5-5")
        self.assistant = ac.AssistantReplies(
            auth.sessions,
            lambda: self.backend,
            workers=0,
            cards=ac.BuildCards(self.store),
            make_answer=lambda: self.reasoner,
            notifier=auth.notifier,
        )
        app = create_viewer(
            tmp_path / "market",
            auth,
            self.store,
            lambda p, t: self.checked.append((p, t)),
            assistant=self.assistant,
        )
        self.client = TestClient(app)
        with auth.db() as db:  # on by default
            assert db.get_one(Project, uuid.UUID(self.pid)).assistant_on is True

    def say(self, who: str, text: str, about: str | None = None) -> dict[str, Any]:
        sent = self.act(who).post(self.url(), json={"text": text, "about": about})
        assert sent.status_code in (200, 201), sent.text
        body: dict[str, Any] = sent.json()
        return body

    def messages(self, tid: str) -> list[ThreadMessage]:
        with self.auth.db() as db:
            thread = db.get(QuestionThread, uuid.UUID(tid))
            assert thread is not None
            found = th.messages(db, thread)
            db.expunge_all()
            return found


@pytest.fixture
def world(pg: Engine, tmp_path: Path) -> World:
    return World(Auth(AuthConfig(SECRET, "http://t"), make_sessions(pg)), tmp_path)


def test_a_client_message_gets_a_request(world: World) -> None:
    world.answers.append(ADD)
    body = world.say("client", "Хочу ещё две розетки у окна")
    tid = body["id"]
    # The answer came after the response: the thread as read now
    thread = world.act("client").get(world.url(f"/{tid}")).json()
    assert thread["assistant"] == {"thinking": False}
    said, answer = thread["messages"]
    assert said["meta"][ac.META] == ac.DONE
    assert answer["author"] == "analyzer" and answer["text"].startswith("Понял так")
    request = answer["meta"][ac.REQUEST]
    assert request["status"] == "proposed" and request["kind"] == "modification"
    assert request["changes"][0]["room"] == "r" and request["changes"][0]["quantity"] == 2
    assert request["changes"][0]["room_name"] == "К" and not request["changes"][0]["target_note"]
    assert answer["meta"][ac.REPLY_TO] == said["id"]
    assert thread["waiting_for"] == "client" and thread["waiting_for_you"]  # «Верно?»
    # The model saw the brief of the project and the message
    prompt = world.backend.prompts[0]
    assert "- r — К" in prompt and "s1: socket (QF2)" in prompt
    assert "Хочу ещё две розетки у окна" in prompt
    with world.auth.db() as db:
        usage = db.scalars(select(Usage).where(Usage.kind == al.KIND)).all()
        assert len(usage) == 1 and str(usage[0].project_id) == world.pid
        assert str(usage[0].thread_id) == tid and usage[0].backend == "fake"
        thread_row = db.get_one(QuestionThread, uuid.UUID(tid))
        assert usage[0].user_id == thread_row.author_user_id is not None


def test_the_client_confirms(world: World) -> None:
    world.answers.append(ADD)
    tid = world.say("client", "Две розетки у окна")["id"]
    answer = world.messages(tid)[-1]
    confirm = world.url(f"/{tid}/request/confirm")
    # The studio does not see the talk: the thread is not there for it yet
    assert world.act("a").post(confirm, json={"message_id": str(answer.id)}).status_code == 404
    assert world.act("client").post(confirm, json={}).status_code == 422
    done = world.act("client").post(confirm, json={"message_id": str(answer.id)})
    assert done.status_code == 200, done.text
    last = done.json()["messages"][-1]
    assert (last["text"], last["meta"][ac.META], last["mine"]) == (
        ac.CONFIRMED_TEXT,
        ac.CONFIRM,
        True,
    )
    request = done.json()["messages"][-2]["meta"][ac.REQUEST]
    assert request["status"] == "confirmed" and request["confirmed_at"]
    assert done.json()["assistant"] == {"thinking": False}  # «Да» is not for the assistant
    assert done.json()["waiting_for"] == "studio"
    again = world.act("client").post(confirm, json={"message_id": str(answer.id)})
    assert again.status_code == 409 and "confirmed" in again.json()["detail"]
    assert world.backend.answers == []  # no second call
    # The studio sees the request and the «Да», not the client's message before them
    seen = world.act("a").get(world.url(f"/{tid}")).json()
    assert [m["id"] for m in seen["messages"]] == [str(answer.id), last["id"]]
    assert seen["waiting_for"] == "studio" and seen["waiting_for_you"]
    assert all(m["studio_visible"] for m in seen["messages"])


def test_a_new_message_supersedes_the_request(world: World) -> None:
    world.answers += [ADD, _moved()]
    tid = world.say("client", "Две розетки у окна")["id"]
    first = world.messages(tid)[-1]
    world.say("client", "Нет, лучше розетку s1 поднять")
    messages = world.messages(tid)
    statuses = [m.meta[ac.REQUEST]["status"] for m in messages if ac.request_of(m)]
    assert statuses == ["superseded", "proposed"]
    # The model saw the earlier request it had to redo
    assert "Прежняя заявка" in world.backend.prompts[1]
    stale = world.act("client").post(
        world.url(f"/{tid}/request/confirm"), json={"message_id": str(first.id)}
    )
    assert stale.status_code == 409 and "последнюю" in stale.json()["detail"]
    target = messages[-1].meta[ac.REQUEST]["changes"][0]
    assert (target["action"], target["target"], target["room"]) == ("move", "s1", "r")


def test_a_failure_forwards_to_the_studio(world: World) -> None:
    world.answers.append(AnalyzerError("нет ключа"))
    tid = world.say("client", "Когда будет готово?")["id"]
    said, answer = world.messages(tid)
    assert answer.text == asst.FORWARDED and answer.meta[ac.META] == ac.FORWARDED
    assert ac.REQUEST not in answer.meta
    # No model to answer: the studio sees the message and the template, as without the assistant
    assert said.studio_visible and answer.studio_visible
    thread = world.act("a").get(world.url(f"/{tid}")).json()
    assert thread["waiting_for"] == "studio" and len(thread["messages"]) == 2


def test_on_by_default_without_the_assistant_on_the_server(pg: Engine, tmp_path: Path) -> None:
    """No SHTROBA_ASSISTANT on the server (no queue): a project on by default changes nothing — the
    client's message waits for the studio, the chat heading says nobody answers by itself."""
    plain = Setup(Auth(AuthConfig(SECRET, "http://t"), make_sessions(pg)), tmp_path)
    with plain.auth.db() as db:
        assert db.get_one(Project, uuid.UUID(plain.pid)).assistant_on is True
    sent = plain.act("client").post(plain.url(), json={"text": "Когда будет готово?"})
    assert sent.status_code == 201, sent.text
    tid = sent.json()["id"]
    assert plain.act("client").get(plain.url("?kind=general")).json()["assistant"] == {"on": False}
    thread = plain.act("a").get(plain.url(f"/{tid}")).json()
    assert [m["author"] for m in thread["messages"]] == ["user"]
    assert thread["waiting_for"] == "studio"


def test_a_plain_question_about_a_selected_point_is_answered_by_the_code(world: World) -> None:
    """«Какая высота?» with the socket s1 selected: the answer from the build's card, no call, no
    usage row, not counted in the person's answers of the day (docs/automation-plan.md, step 7)."""
    tid = world.say("client", "Какая высота?", about="point:s1")["id"]
    said, answer = world.messages(tid)
    assert said.meta[ac.ABOUT] == "point:s1" and said.meta[ac.META] == ac.DONE
    assert answer.author == "analyzer" and "высота — 300 мм от пола" in answer.text
    assert answer.meta == {
        ac.REPLY_TO: str(said.id),
        ac.META: ac.ANSWERED,
        ac.ABOUT: "point:s1",
        "by": "code",
    }
    assert world.backend.prompts == []  # the model was not asked
    with world.auth.db() as db:
        assert db.scalars(select(Usage).where(Usage.kind == al.KIND)).all() == []
        assert al.answers_today(db, db.get_one(QuestionThread, uuid.UUID(tid))) == 0
    # Which breaker: the rating and the purpose from the panel card, without the id QF2
    world.say("client", "Какой автомат?", about="point:s1")
    group = world.messages(tid)[-1]
    assert group.meta["by"] == "code" and "автомат C16" in group.text and "QF" not in group.text
    assert world.backend.prompts == []


def test_a_free_question_about_a_selected_point_goes_to_the_model(world: World) -> None:
    world.answers.append({**ADD, "kind": "other", "summary": "", "changes": [], "reply": "Ок"})
    tid = world.say("client", "Почему розетка так низко?", about="point:s1")["id"]
    assert len(world.backend.prompts) == 1
    answer = world.messages(tid)[-1]
    assert answer.text == "Ок" and "by" not in answer.meta
    # A plain question without a selected object — to the model as well
    world.answers.append({**ADD, "kind": "other", "summary": "", "changes": [], "reply": "Ок"})
    world.say("client", "Какая высота?")
    assert len(world.backend.prompts) == 2


def test_about_is_a_key_of_a_general_thread(world: World) -> None:
    bad = world.act("client").post(world.url(), json={"text": "Что это?", "about": 5})
    assert bad.status_code == 422 and "about" in bad.json()["detail"]
    q1 = world.threads("client")["q1"]["id"]
    wrong = world.act("client").post(
        world.url(f"/{q1}/messages"), json={"text": "Что это?", "about": "point:s1"}
    )
    assert wrong.status_code == 422 and "общем треде" in wrong.json()["detail"]


def test_only_the_client_side_is_heard(world: World) -> None:
    fitter = world.say("installer", "Стена из гипса")
    assert fitter["assistant"] is None and len(fitter["messages"]) == 1
    world.answers.append(ADD)
    tid = world.say("client", "Две розетки у окна")["id"]
    answer = world.messages(tid)[-1]
    confirm = world.url(f"/{tid}/request/confirm")
    world.act("client").post(confirm, json={"message_id": str(answer.id)})
    reply = world.act("a").post(world.url(f"/{tid}/messages"), json={"text": "Сделаем"})
    assert reply.status_code == 201
    assert [m.author for m in world.messages(tid)] == ["user", "analyzer", "user", "user"]
    assert world.backend.answers == [] and len(world.backend.prompts) == 1


def test_accept_waits_for_the_assistant(world: World) -> None:
    world.answers.append(ADD)
    tid = world.say("client", "Две розетки у окна")["id"]
    answer = world.messages(tid)[-1]
    confirm = world.url(f"/{tid}/request/confirm")
    world.act("client").post(confirm, json={"message_id": str(answer.id)})
    with world.auth.db() as db:  # a message the assistant has not answered yet
        thread = db.get(QuestionThread, uuid.UUID(tid))
        assert thread is not None
        said = th.add_message(db, thread, th.Writer("user", label="x", role="client"), "ещё")
        ac.mark_pending(said)
        mid = str(answer.id)
    busy = world.act("a").post(world.url(f"/{tid}/accept"), json={"message_id": mid})
    assert busy.status_code == 409 and "ассистент" in busy.json()["detail"]
    assert world.act("client").get(world.url(f"/{tid}")).json()["assistant"]["thinking"] is True


def test_recover_answers_what_was_left(world: World) -> None:
    world.answers += [ADD, ADD]
    tid = world.say("client", "Две розетки у окна")["id"]
    with world.auth.db() as db:
        thread = db.get(QuestionThread, uuid.UUID(tid))
        assert thread is not None
        ac.mark_pending(th.add_message(db, thread, th.Writer("user", role="client"), "и ещё"))
    assert world.assistant.recover() == [uuid.UUID(tid)]
    assert not ac.thinking(world.messages(tid))
    assert world.assistant.recover() == []


def test_the_edit_sees_the_confirmed_request(world: World, tmp_path: Path) -> None:
    world.answers.append(ADD)
    tid = world.say("client", "Две розетки у окна")["id"]
    answer = world.messages(tid)[-1]
    with world.auth.db() as db:
        thread = db.get(QuestionThread, uuid.UUID(tid))
        assert thread is not None
        assert gather_note(db, thread, tmp_path).requests == []  # proposed only
    world.act("client").post(
        world.url(f"/{tid}/request/confirm"), json={"message_id": str(answer.id)}
    )
    with world.auth.db() as db:
        thread = db.get(QuestionThread, uuid.UUID(tid))
        assert thread is not None
        inp = gather_note(db, thread, tmp_path)
    assert [r["summary"] for r in inp.requests] == [ADD["summary"]]
    assert "Заявок несколько" not in note_prompt(inp)


def test_the_edit_sees_every_confirmed_request(world: World, tmp_path: Path) -> None:
    """Two confirmed, the one between them replaced before its «Да»: both confirmed ones go to the
    edit in order, the replaced one does not."""
    dropped = {**ADD, "summary": "К: розетка у двери."}
    world.answers += [ADD, dropped, _moved()]
    tid = world.say("client", "Две розетки у окна")["id"]
    confirm = world.url(f"/{tid}/request/confirm")

    def yes() -> None:
        answer = world.messages(tid)[-1]
        sent = world.act("client").post(confirm, json={"message_id": str(answer.id)})
        assert sent.status_code < 300, sent.text

    yes()
    world.say("client", "И у двери")
    world.say("client", "Нет, лучше ту розетку выше")
    yes()
    with world.auth.db() as db:
        thread = db.get_one(QuestionThread, uuid.UUID(tid))
        inp = gather_note(db, thread, tmp_path)
    assert [r["summary"] for r in inp.requests] == [ADD["summary"], _moved()["summary"]]
    prompt = note_prompt(inp)
    assert "Заявок несколько" in prompt and dropped["summary"] not in prompt
    assert prompt.index(ADD["summary"]) < prompt.index(_moved()["summary"])


def test_whose_turn_after_the_assistant() -> None:
    def said(**request: str) -> ThreadMessage:
        return ThreadMessage(author="analyzer", text="x", meta={ac.REQUEST: request})

    assert ac.asks(said(status="proposed", kind="modification"))
    assert ac.asks(said(status="noted", kind="clarification"))
    assert not ac.asks(said(status="noted", kind="other"))
    assert not ac.asks(said(status="confirmed", kind="modification"))
    assert not ac.asks(ThreadMessage(author="analyzer", text="x", meta={ac.META: ac.FORWARDED}))


def test_confirm_rules() -> None:
    assert ac.latest_request([]) is None and ac.confirmed_requests([]) == []
    plain = ThreadMessage(author="analyzer", text="x", meta={})
    assert ac.request_of(plain) is None
    user = ThreadMessage(author="user", text="x", meta={ac.REQUEST: {"status": "confirmed"}})
    assert ac.request_of(user) is None  # only the assistant's


# --- «Мой ремонт»: the owner is the client of the chat ---------------


@pytest.fixture
def home(world: World, monkeypatch: pytest.MonkeyPatch) -> World:
    """The project in a personal space: `a` owns it, `b` is the operator (a superuser); told —
    the notices to the operator."""
    with world.auth.db() as db:
        db.get_one(Project, uuid.UUID(world.pid)).studio.kind = "personal"
        boss = acc.session_user(db, world.tokens["b"])
        assert boss is not None
        boss.is_superuser = True
    world.told = []
    monkeypatch.setattr(Notifier, "operator", lambda _, notice: world.told.append(notice))
    return world


def test_the_owner_of_a_personal_project_talks_to_the_assistant(home: World) -> None:
    card = home.act("a").get(f"/api/projects/{home.pid}").json()
    assert card["side"] == "client" and card["personal"] is True
    assert home.act("b").get(f"/api/projects/{home.pid}").json()["side"] == "studio"
    home.answers.append(ADD)
    tid = home.say("a", "Две розетки у окна")["id"]
    thread = home.act("a").get(home.url(f"/{tid}")).json()
    assert thread["audience"] == "client" and thread["waiting_for_you"]  # «Верно?»
    assert "специалист" in home.backend.prompts[0]
    answer = thread["messages"][-1]["id"]
    confirm = home.url(f"/{tid}/request/confirm")
    done = home.act("a").post(confirm, json={"message_id": answer})
    assert done.status_code == 200, done.text
    assert done.json()["waiting_for"] == "studio" and not done.json()["waiting_for_you"]
    # The right to accept stays the operator's
    last = {"message_id": done.json()["messages"][-1]["id"]}
    assert home.act("a").post(home.url(f"/{tid}/accept"), json=last).status_code == 403
    assert home.act("b").post(home.url(f"/{tid}/accept"), json=last).status_code == 202
    # The operator hears of the confirmed request, not of the talk; no question id in the words
    [notice] = home.told
    assert "сообщение в чате" in notice.subject and ADD["summary"] in notice.text


def test_the_owner_of_a_personal_project_sees_no_spend(home: World) -> None:
    url = home.url("?kind=general")
    assert home.act("a").get(url).json()["assistant"] == {"on": True}
    assert "month_usd" in home.act("b").get(url).json()["assistant"]


def test_a_forwarded_message_names_the_specialist(home: World) -> None:
    home.answers.append(RuntimeError("нет связи"))
    tid = home.say("a", "Две розетки у окна")["id"]
    assert home.messages(tid)[-1].text == asst.FORWARDED_PERSONAL
    # No model: the message went to the operator, who is told of it now
    [notice] = home.told
    assert "Две розетки у окна" in notice.text


def test_the_owner_is_asked_until_they_answer(home: World) -> None:
    """The owner still sees every question, the studio's too; each is asked once."""

    def asked(who: str) -> set[str]:
        found = home.act(who).get(home.url()).json()["threads"]
        return {t["question"]["id"] for t in found if t["waiting_for_you"]}

    threads = home.act("a").get(home.url()).json()["threads"]
    seen = {t["question"]["id"] for t in threads}
    assert seen >= {"q1", "q2", "q3", "q4", "panel_master"}
    assert asked("a") == {"q1", "q2", "q4"}  # q3 is the installer's, panel_… the wizard's
    for t in threads:
        if t["question"]["id"] in ("q1", "q2"):
            sent = home.act("a").post(home.url(f"/{t['id']}/messages"), json={"text": "да"})
            assert sent.status_code == 201, sent.text
    assert asked("a") == {"q4"}
    assert {"q1", "q2"} <= asked("b")  # with the operator now
    back = next(t["id"] for t in threads if t["question"]["id"] == "q1")
    home.act("b").post(home.url(f"/{back}/messages"), json={"text": "какой?"})
    assert asked("a") == {"q1", "q4"}


def test_a_firm_owner_is_still_the_studio(world: World) -> None:
    card = world.act("a").get(f"/api/projects/{world.pid}").json()
    assert card["side"] == "studio" and card["personal"] is False
    assert world.say("a", "Проверьте щит")["audience"] == "studio"
    assert world.backend.prompts == []


# --- Questions about the drawing and the mounting (docs/assistant-answers.md, step 1) -------

QUESTION: dict[str, Any] = {
    "kind": "answer",
    "summary": "",
    "changes": [],
    "clarify": [],
    "topic": "drawing",
    "refs": ["point:s1", "point:gone"],
    "needs_reasoning": False,
    "reply": "Эта розетка в комнате К, у стены.",
}


def _usage(world: World) -> list[Usage]:
    with world.auth.db() as db:
        rows = list(db.scalars(select(Usage).where(Usage.kind == al.KIND)))
        db.expunge_all()
        return rows


def test_the_assistant_answers_a_question_about_the_drawing(world: World) -> None:
    """«Где эта розетка?» is not a plain question for the code: the model answers it; refs only
    of objects the build has; the answer counts in the person's day and in the spend."""
    world.answers.append(QUESTION)
    tid = world.say("client", "Где эта розетка?", about="point:s1")["id"]
    said, answer = world.messages(tid)
    assert answer.text == QUESTION["reply"]
    assert answer.meta == {
        ac.REPLY_TO: str(said.id),
        ac.META: ac.ANSWERED,
        ac.TOPIC: "drawing",
        ac.REFS: ["point:s1"],
        ac.ABOUT: "point:s1",
    }
    assert world.reasoner.prompts == []  # simple: no second call
    # The first call saw the selected object's card
    assert "Заказчик выбрал на чертеже объект point:s1" in world.backend.prompts[0]
    usage = _usage(world)
    assert [u.model for u in usage] == ["claude-haiku-5-5"] and usage[0].cost_usd > 0
    with world.auth.db() as db:
        assert al.answers_today(db, db.get_one(QuestionThread, uuid.UUID(tid))) == 1
    # The viewer reads the refs from the message (for «Показать на чертеже»)
    thread = world.act("client").get(world.url(f"/{tid}")).json()
    assert thread["messages"][-1]["meta"]["refs"] == ["point:s1"]
    assert thread["waiting_for"] is None and not thread["waiting_for_you"]  # nobody owes
    assert not thread["messages"][-1]["studio_visible"]
    assert world.act("a").get(world.url(f"/{tid}")).status_code == 404  # the talk is theirs


def test_a_why_goes_to_the_second_call(world: World) -> None:
    world.answers.append({**QUESTION, "needs_reasoning": True, "reply": ""})
    said = "Розетка подключена через коробку на потолке: так линия короче и её легко проверить."
    world.second.append({"known": True, "reply": said, "refs": ["point:s1"]})
    tid = world.say("client", "Почему розетка подключена так?", about="point:s1")["id"]
    answer = world.messages(tid)[-1]
    assert answer.text == said and answer.meta[ac.META] == ac.ANSWERED
    assert answer.meta[ac.REFS] == ["point:s1"]
    prompt = world.reasoner.prompts[0]
    assert "Выбранный на чертеже объект: point:s1" in prompt
    assert "Вариант проводки проекта:\n- раскладка:" in prompt
    # Both calls are the assistant's spend, each by its model
    usage = _usage(world)
    assert sorted(u.model for u in usage) == ["claude-haiku-5-5", "claude-sonnet-5-5"]
    assert all(str(u.thread_id) == tid for u in usage)
    with world.auth.db() as db:
        project = db.get_one(Project, uuid.UUID(world.pid))
        assert al.spent(db, al.month_start(), project=project) == pytest.approx(
            sum(float(u.cost_usd or 0) for u in usage)
        )


def test_a_question_without_data_is_answered_in_own_words(world: World) -> None:
    """The estimate (prices hidden), a question with nothing of the build under it, a talk: the
    model's own reply, never a template; the estimate offers a question to the studio."""
    said = "Смета складывается из работ, материалов и щита; цены сейчас показывает студия."
    ask = "Сколько будет стоить электрика по проекту?"
    world.answers += [
        {**QUESTION, "topic": "estimate", "refs": [], "reply": said, "forward": {"text": ask}},
        {**QUESTION, "refs": ["point:gone"]},
        {**QUESTION, "kind": "chat", "topic": "other", "refs": [], "reply": "Пожалуйста!"},
    ]
    tid = world.say("client", "Сколько это стоит?")["id"]
    price = world.messages(tid)[-1]
    assert price.text == said and price.meta[ac.META] == ac.ANSWERED
    assert price.meta[ac.TOPIC] == "estimate" and price.meta[ac.FORWARD] == {"text": ask}
    world.say("client", "Сколько розеток в комнате?")
    brief = world.messages(tid)[-1]
    assert brief.text == QUESTION["reply"] and brief.meta[ac.REFS] == []
    world.say("client", "Спасибо!")
    thanks = world.messages(tid)[-1]
    assert thanks.text == "Пожалуйста!" and ac.FORWARD not in thanks.meta
    assert (thanks.meta[ac.META], thanks.meta[ac.TOPIC]) == (ac.ANSWERED, "other")
    assert world.reasoner.prompts == []
    assert not any(m.studio_visible for m in world.messages(tid))


def test_internal_names_never_reach_the_client(world: World) -> None:
    leak = {**QUESTION, "reply": "Розетка s1 на автомате QF2."}
    world.answers += [leak, leak]
    tid = world.say("client", "Где эта розетка?", about="point:s1")["id"]
    answer = world.messages(tid)[-1]
    assert answer.text == asst.FORWARDED and "QF2" in world.backend.prompts[1]
    assert len(_usage(world)) == 2  # both attempts are spent


def test_a_mounting_question_is_answered_by_the_knowledge(world: World) -> None:
    world.answers.append({**QUESTION, "topic": "mounting", "refs": [], "reply": ""})
    said = "Гофра защищает кабель и позволяет заменить его, не вскрывая стену."
    world.second.append({"known": True, "reply": said, "refs": []})
    tid = world.say("client", "Зачем нужна гофра?")["id"]
    answer = world.messages(tid)[-1]
    assert answer.text == said and answer.meta[ac.TOPIC] == "mounting"
    assert answer.meta[ac.REFS] == [] and ac.ABOUT not in answer.meta
    honest = "Номер пункта не подскажу, а правило такое: кабель в стене — только в гофре."
    world.second.append({"known": False, "reply": honest, "refs": []})
    world.answers.append({**QUESTION, "topic": "mounting", "refs": [], "reply": ""})
    world.say("client", "По какому пункту ДБН?")
    unsure = world.messages(tid)[-1]
    assert unsure.text == honest and unsure.meta[ac.TOPIC] == "mounting"


# --- A question to the studio: the client sends it or not ------------------------------------

OFFER: dict[str, Any] = {
    "kind": "chat",
    "summary": "",
    "changes": [],
    "clarify": [],
    "reply": "Перенести щит решает студия. Отправить ей вопрос?",
    "forward": {"text": "Можно ли перенести щит в кладовку?"},
}


def _offer(world: World, text: str = "Можно перенести щит?") -> tuple[str, ThreadMessage]:
    world.answers.append(OFFER)
    tid = world.say("client", text)["id"]
    return tid, world.messages(tid)[-1]


def test_the_studio_does_not_see_the_talk(world: World) -> None:
    tid, offer = _offer(world)
    assert offer.meta[ac.FORWARD] == {"text": "Можно ли перенести щит в кладовку?"}
    assert offer.meta[ac.META] == ac.ANSWERED and offer.meta[ac.TOPIC] == "other"
    mine = world.act("client").get(world.url(f"/{tid}")).json()
    assert [m["studio_visible"] for m in mine["messages"]] == [False, False]
    assert mine["waiting_for"] is None
    # Not in the studio's list, not its thread, not its counter; no message to accept
    listed = world.act("a").get(world.url("?kind=general")).json()
    assert tid not in {t["id"] for t in listed["threads"]} and listed["waiting_for_you"] == 0
    assert world.act("a").get(world.url(f"/{tid}")).status_code == 404
    accept = world.act("a").post(world.url(f"/{tid}/accept"), json={"message_id": str(offer.id)})
    assert accept.status_code == 404


def test_the_client_sends_the_question(home: World) -> None:
    tid, offer = _offer(home)
    assert home.told == []  # the talk is not the operator's
    url = home.url(f"/{tid}/messages/{offer.id}/forward")
    assert home.act("b").post(url, json={}).status_code == 403  # the operator is not the client
    sent = home.act("a").post(url, json={"text": "Можно ли перенести щит в коридор?"})
    assert sent.status_code == 200, sent.text
    body = sent.json()
    question = body["messages"][-1]
    assert question["text"] == "Можно ли перенести щит в коридор?" and question["mine"]
    assert question["meta"][ac.FORWARDED_FROM] == str(offer.id) and question["studio_visible"]
    forward = body["messages"][-2]["meta"][ac.FORWARD]
    assert forward["status"] == ac.SENT and forward["message_id"] == question["id"]
    assert body["waiting_for"] == "studio" and not body["waiting_for_you"]
    [notice] = home.told
    assert "перенести щит в коридор" in notice.text
    again = home.act("a").post(url, json={})
    assert again.status_code == 409 and "уже отправлен" in again.json()["detail"]
    assert not ac.thinking(home.messages(tid))  # the sent question is not for the assistant


def test_the_studio_sees_only_the_sent_question(world: World) -> None:
    tid, offer = _offer(world)
    url = world.url(f"/{tid}/messages/{offer.id}/forward")
    assert world.act("client").post(url).status_code == 200  # no body: the offer's text
    seen = world.act("a").get(world.url(f"/{tid}")).json()
    [question] = seen["messages"]
    assert question["text"] == OFFER["forward"]["text"] and seen["messages_count"] == 1
    assert seen["waiting_for"] == "studio" and seen["waiting_for_you"]
    listed = world.act("a").get(world.url("?kind=general")).json()
    assert listed["waiting_for_you"] == 1
    # The client goes on talking: the question still waits for the studio, the talk stays theirs
    world.answers.append({**OFFER, "forward": None, "reply": "Хорошо!"})
    world.say("client", "Спасибо")
    again = world.act("a").get(world.url(f"/{tid}")).json()
    assert [m["id"] for m in again["messages"]] == [question["id"]]
    assert again["waiting_for"] == "studio"
    # The studio answers; the client chats on — nobody owes anything
    world.act("a").post(world.url(f"/{tid}/messages"), json={"text": "Можно, это +1 день"})
    assert world.act("client").get(world.url(f"/{tid}")).json()["waiting_for"] == "client"
    world.answers.append({**OFFER, "forward": None, "reply": "Отлично."})
    world.say("client", "Понятно")
    assert world.act("client").get(world.url(f"/{tid}")).json()["waiting_for"] is None


def test_the_client_declines_the_question(world: World) -> None:
    tid, offer = _offer(world)
    url = world.url(f"/{tid}/messages/{offer.id}/forward/dismiss")
    done = world.act("client").post(url)
    assert done.status_code == 200, done.text
    assert done.json()["messages"][-1]["meta"][ac.FORWARD]["status"] == ac.DISMISSED
    assert len(done.json()["messages"]) == 2  # nothing sent
    assert world.act("a").get(world.url(f"/{tid}")).status_code == 404
    send = world.act("client").post(world.url(f"/{tid}/messages/{offer.id}/forward"))
    assert send.status_code == 409 and "уже отклонён" in send.json()["detail"]
    said = world.messages(tid)[0]
    plain = world.act("client").post(world.url(f"/{tid}/messages/{said.id}/forward"))
    assert plain.status_code == 409 and "нет вопроса" in plain.json()["detail"]
    wrong = world.act("client").post(world.url(f"/{tid}/messages/nope/forward"))
    assert wrong.status_code == 404


def test_the_platform_sees_the_talk_marked(home: World) -> None:
    """The operator of «Мой ремонт» (a superuser) sees the hidden talk, marked; a firm's studio
    does not (test_the_studio_does_not_see_the_talk)."""
    tid, _ = _offer(home)
    seen = home.act("b").get(home.url(f"/{tid}"))
    assert seen.status_code == 200
    assert [m["studio_visible"] for m in seen.json()["messages"]] == [False, False]
    assert seen.json()["waiting_for"] is None and not seen.json()["waiting_for_you"]


def test_over_a_limit_the_studio_sees_the_message(home: World) -> None:
    with home.auth.db() as db:
        db.get_one(Project, uuid.UUID(home.pid)).assistant_usd = 0
    tid = home.say("a", "Когда начнут?")["id"]
    said, over = home.messages(tid)
    assert over.meta[ac.LIMIT] == "project" and said.studio_visible and over.studio_visible
    [notice] = home.told
    assert "Когда начнут?" in notice.text
