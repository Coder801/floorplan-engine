"""Notices of «Мой ремонт» (service/api/notify.py): the operator's channels, the person's e-mail or
bot chat in their language, best effort, and the settings from the environment."""

from __future__ import annotations

import pytest
from sqlalchemy.orm import Session

from floorplan_engine.service.api import notify
from floorplan_engine.service.api.auth_config import AuthConfig, ConfigError, operator_chats
from floorplan_engine.service.db import access as acc
from floorplan_engine.service.db.models import Project
from tests.service.test_feedback import Mailbox
from tests.service.test_telegram_login import FakeBot


class BrokenBot(FakeBot):
    def send_message(self, chat_id: int, body: str, contact_button: str | None = None) -> None:
        raise RuntimeError("Telegram down")


def _project() -> Project:
    return Project(name="Кв", slug="mr-1")


def test_operator_gets_every_channel_and_failures_only_log() -> None:
    mail, bot = Mailbox(), FakeBot()
    n = notify.Notifier(mail, bot, (1, -2), "op@example.com", "https://s.app")
    notice = n.new_project(_project(), 3, "ann@example.com")
    sent = n.operator(notice)
    assert all(sent.channels.values()) and len(sent.channels) == 3
    assert [c for c, _, _ in bot.sent] == [1, -2]
    assert "project pull mr-1" in mail.sent[0][2] and "https://s.app/admin/" in mail.sent[0][2]
    broken = notify.Notifier(Mailbox(fail=True), BrokenBot(), (1,), "op@example.com")
    assert not any(broken.operator(notice).channels.values())
    assert notify.Notifier().operator(notice).describe() == "некуда отправить"


def test_person_by_email_else_by_bot_in_their_language() -> None:
    mail, bot = Mailbox(), FakeBot()
    n = notify.Notifier(mail, bot, public_url="https://s.app")
    ready = n.for_user("ready", _project(), "en")
    assert ready.subject == "Shtroba: project “Кв” is ready" and "https://s.app/" in ready.text
    asked = n.for_user("needs_input", _project(), "xx", "Пришлите PDF")
    assert "нужны данные" in asked.subject and "Пришлите PDF" in asked.text
    n.user(notify.Recipient("a@example.com", 5, "ru"), ready)
    assert mail.sent and not bot.sent  # e-mail first
    n.user(notify.Recipient(None, 5, "ru"), ready)
    assert bot.sent[0][0] == 5 and bot.sent[0][1].startswith(ready.subject)
    assert n.user(None, ready).channels == {}
    assert notify.Notifier(None, None).user(notify.Recipient("a@x", 5), ready).channels == {}


def test_recipient_and_status_notice(db: Session) -> None:
    user = acc.oauth_login(db, "telegram", "4242", None, False, "T", phone="+380501112233")
    acc.set_account_type(db, user, "client")
    user.lang = "uk"
    to = notify.recipient(db, user)
    assert to == notify.Recipient(None, 4242, "uk")
    assert notify.recipient(db, None) is None
    studio = acc.own_studio(db, user)
    assert studio is not None
    project = Project(studio_id=studio.id, name="Кв", slug="mr-2", intake_status="queued")
    db.add(project)
    db.flush()
    n = notify.Notifier()
    assert notify.status_notice(db, n, project) is None
    project.intake_status, project.intake_reason = "needs_input", "Нужен PDF"
    told = notify.status_notice(db, n, project)
    assert told is not None and told[0] == to and "Нужен PDF" in told[1].text
    assert "потрібні дані" in told[1].subject


def test_settings_from_the_environment() -> None:
    assert operator_chats({"OPERATOR_TELEGRAM_CHAT_ID": " 12, -100500 ,"}) == (12, -100500)
    with pytest.raises(ConfigError, match="не номер чата"):
        operator_chats({"OPERATOR_TELEGRAM_CHAT_ID": "@ops"})
    env = {
        "SHTROBA_AUTH": "on",
        "SHTROBA_SECRET": "x" * 40,
        "SHTROBA_PUBLIC_URL": "https://s.app/",
        "OPERATOR_TELEGRAM_CHAT_ID": "7",
        "OPERATOR_NOTIFY_EMAIL": " op@example.com ",
    }
    config = AuthConfig.from_env(env)
    assert config is not None
    assert config.operator_chats == (7,) and config.operator_email == "op@example.com"
    n = notify.from_env({**env, "OPERATOR_TELEGRAM_CHAT_ID": "bad"})
    assert n.operator_chats == () and n.mailer is None and n.bot is None
    assert n.public_url == "https://s.app" and n.operator_email == "op@example.com"
