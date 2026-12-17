"""Notices of «Мой ремонт» (decision 2026-12-05, docs/my-renovation-launch.md, steps 3–5).

- The operator: a new project, files added, a person's message in a question thread or the chat — a
  message of the login bot (api/telegram.py) to OPERATOR_TELEGRAM_CHAT_ID (comma-separated) and
  an e-mail to OPERATOR_NOTIFY_EMAIL (as FEEDBACK_NOTIFY_EMAIL of api/feedback.py), in Russian.
- The person: «Проект принят» on upload, «Проект готов» on publish, «Нужны данные» with the
  reason — by e-mail if they have one, otherwise by the bot to their Telegram chat (known after a
  Telegram login), in their language (app_user.lang: ru, uk, en).

Best effort: every channel is tried on its own, a failure is a line in the log and never fails the
request; a project that the operator was not told of is still in the admin queue. The texts are
made while the request reads the database (Notice), sending happens after the answer
(BackgroundTasks) or after the command's commit (the CLI).
"""

from __future__ import annotations

import logging
import os
from dataclasses import dataclass, field

from sqlalchemy import select
from sqlalchemy.orm import Session

from floorplan_engine.service.api import telegram
from floorplan_engine.service.api.auth_config import ConfigError, operator_chats
from floorplan_engine.service.api.mail import Mailer, mailer_from_env
from floorplan_engine.service.db import guest_upload
from floorplan_engine.service.db import intake_queue as iq
from floorplan_engine.service.db import telegram_login as tg
from floorplan_engine.service.db.models import AppUser, OAuthAccount, Project

log = logging.getLogger(__name__)

# The person's notices: subject and body by language; {name} — the project, {url} — the site,
# {reason} — what is missing, {where} — where the next notice goes
USER_TEXTS: dict[str, dict[str, tuple[str, str]]] = {
    "accepted": {
        "ru": (
            "Shtroba: проект «{name}» принят",
            "Мы получили ваш дизайн-проект «{name}». Разберём его в течение одного рабочего дня "
            "и сообщим, когда чертежи будут готовы.\n\n{url}",
        ),
        "uk": (
            "Shtroba: проєкт «{name}» прийнято",
            "Ми отримали ваш дизайн-проєкт «{name}». Розберемо його протягом одного робочого дня "
            "і повідомимо, коли креслення будуть готові.\n\n{url}",
        ),
        "en": (
            "Shtroba: project “{name}” received",
            "We have received your design project “{name}”. We will process it within one working "
            "day and let you know when the drawings are ready.\n\n{url}",
        ),
    },
    "ready": {
        "ru": (
            "Shtroba: проект «{name}» готов",
            "Чертежи по проекту «{name}» готовы. Откройте сайт и войдите той же почтой или через "
            "Telegram: {url}",
        ),
        "uk": (
            "Shtroba: проєкт «{name}» готовий",
            "Креслення за проєктом «{name}» готові. Відкрийте сайт і увійдіть тією ж поштою або "
            "через Telegram: {url}",
        ),
        "en": (
            "Shtroba: project “{name}” is ready",
            "The drawings for “{name}” are ready. Open the site and sign in with the same email "
            "or Telegram: {url}",
        ),
    },
    "needs_input": {
        "ru": (
            "Shtroba: по проекту «{name}» нужны данные",
            "Чтобы разобрать проект «{name}», нам не хватает данных:\n\n{reason}\n\nДобавьте "
            "файлы на сайте — проект вернётся в очередь: {url}",
        ),
        "uk": (
            "Shtroba: для проєкту «{name}» потрібні дані",
            "Щоб розібрати проєкт «{name}», нам бракує даних:\n\n{reason}\n\nДодайте файли на "
            "сайті — проєкт повернеться в чергу: {url}",
        ),
        "en": (
            "Shtroba: project “{name}” needs more information",
            "To process “{name}” we need more information:\n\n{reason}\n\nAdd files on the site "
            "and the project goes back to the queue: {url}",
        ),
    },
}

# The same for a project uploaded without an account (decision 2026-12-17, db/guest_upload.py): the
# way in is the code. «accepted» goes to an address nobody has verified, so it carries no text of
# the uploader's (the project name): the open page must not send other people's words to strangers
GUEST_TEXTS: dict[str, dict[str, tuple[str, str]]] = {
    "accepted": {
        "ru": (
            "Shtroba: ваш код проекта {code}",
            "Мы получили ваш дизайн-проект. Разберём его в течение одного рабочего дня и напишем, "
            "когда чертежи будут готовы.\n\nКод проекта: {code}\nСохраните его: по нему вы "
            "откроете проект на сайте {url}\n\nЕсли вы ничего не загружали, просто удалите это "
            "письмо.",
        ),
        "uk": (
            "Shtroba: ваш код проєкту {code}",
            "Ми отримали ваш дизайн-проєкт. Розберемо його протягом одного робочого дня і "
            "напишемо, коли креслення будуть готові.\n\nКод проєкту: {code}\nЗбережіть його: за "
            "ним ви відкриєте проєкт на сайті {url}\n\nЯкщо ви нічого не завантажували, просто "
            "видаліть цей лист.",
        ),
        "en": (
            "Shtroba: your project code {code}",
            "We have received your design project. We will process it within one working day and "
            "write to you when the drawings are ready.\n\nProject code: {code}\nKeep it: it opens "
            "your project at {url}\n\nIf you did not upload anything, just delete this email.",
        ),
    },
    "ready": {
        "ru": (
            "Shtroba: проект «{name}» готов",
            "Чертежи по проекту «{name}» готовы.\n\nОткройте {url} и введите код проекта: {code}",
        ),
        "uk": (
            "Shtroba: проєкт «{name}» готовий",
            "Креслення за проєктом «{name}» готові.\n\nВідкрийте {url} і введіть код проєкту: "
            "{code}",
        ),
        "en": (
            "Shtroba: project “{name}” is ready",
            "The drawings for “{name}” are ready.\n\nOpen {url} and enter the project code: {code}",
        ),
    },
    "needs_input": {
        "ru": (
            "Shtroba: по проекту «{name}» нужны данные",
            "Чтобы разобрать проект «{name}», нам не хватает данных:\n\n{reason}\n\nОткройте "
            "{url}, введите код проекта {code} и добавьте файлы — проект вернётся в очередь.",
        ),
        "uk": (
            "Shtroba: для проєкту «{name}» потрібні дані",
            "Щоб розібрати проєкт «{name}», нам бракує даних:\n\n{reason}\n\nВідкрийте {url}, "
            "введіть код проєкту {code} і додайте файли — проєкт повернеться в чергу.",
        ),
        "en": (
            "Shtroba: project “{name}” needs more information",
            "To process “{name}” we need more information:\n\n{reason}\n\nOpen {url}, enter the "
            "project code {code} and add files: the project goes back to the queue.",
        ),
    },
}


@dataclass(frozen=True)
class Notice:
    """A message ready to send: the subject (for e-mail) and the text."""

    subject: str
    text: str


@dataclass(frozen=True)
class Recipient:
    """Where the person's notices go: the e-mail first, else the Telegram chat."""

    email: str | None
    chat_id: int | None
    lang: str = "ru"


@dataclass(frozen=True)
class Sent:
    """What was sent, for the CLI and the tests: channel → delivered."""

    channels: dict[str, bool] = field(default_factory=dict)

    def describe(self) -> str:
        if not self.channels:
            return "некуда отправить"
        return ", ".join(f"{c}: {'ушло' if ok else 'не ушло'}" for c, ok in self.channels.items())


@dataclass
class Notifier:
    mailer: Mailer | None = None
    bot: telegram.TelegramApi | None = None
    operator_chats: tuple[int, ...] = ()
    operator_email: str | None = None
    public_url: str = ""

    # --- sending -------------------------------------------------------------------------

    def _mail(self, to: str, notice: Notice) -> bool:
        if self.mailer is None:
            return False
        try:
            self.mailer.send(to, notice.subject, notice.text)
        except Exception as exc:  # best effort: the request has succeeded anyway
            log.warning("письмо на %s не ушло: %s", to, exc)
            return False
        return True

    def _chat(self, chat_id: int, notice: Notice) -> bool:
        if self.bot is None:
            return False
        try:
            self.bot.send_message(chat_id, notice.text)
        except Exception as exc:  # best effort
            log.warning("сообщение в Telegram %s не ушло: %s", chat_id, exc)
            return False
        return True

    def operator(self, notice: Notice) -> Sent:
        """To every operator chat and the operator e-mail."""
        sent: dict[str, bool] = {}
        for chat in self.operator_chats:
            sent[f"telegram {chat}"] = self._chat(chat, notice)
        if self.operator_email:
            sent[f"почта {self.operator_email}"] = self._mail(self.operator_email, notice)
        return Sent(sent)

    def user(self, to: Recipient | None, notice: Notice) -> Sent:
        """To the person: by e-mail, or by the bot if there is no e-mail."""
        if to is None:
            return Sent()
        if to.email and self.mailer is not None:
            return Sent({f"почта {to.email}": self._mail(to.email, notice)})
        if to.chat_id is not None and self.bot is not None:
            # A chat has no subject line: it heads the message
            titled = Notice(notice.subject, f"{notice.subject}\n\n{notice.text}")
            return Sent({"telegram": self._chat(to.chat_id, titled)})
        return Sent()

    # --- texts ---------------------------------------------------------------------------

    def admin_url(self, project: Project) -> str:
        return f"{self.public_url}/admin/#/projects/{project.id}"

    def new_project(self, project: Project, files: int, who: str) -> Notice:
        return Notice(
            f"Shtroba: новый проект на разбор — {project.name}",
            f"Новый проект на разбор: «{project.name}», файлов: {files}, {who}.\n\n"
            f"uv run floorplan-engine project pull {project.slug}\n\n"
            f"Админка: {self.admin_url(project)}",
        )

    def files_added(self, project: Project, files: int, who: str) -> Notice:
        return Notice(
            f"Shtroba: догрузили файлы — {project.name}",
            f"Догрузили файлы: «{project.name}», новых файлов: {files}, {who}. Проект снова в "
            f"очереди.\n\nuv run floorplan-engine project pull {project.slug}\n\n"
            f"Админка: {self.admin_url(project)}",
        )

    def thread_message(self, project: Project, question: str | None, who: str, text: str) -> Notice:
        """question — its id; None — a message of the chat, not an answer."""
        short = text if len(text) <= 300 else text[:300] + "…"
        what = "сообщение в чате" if question is None else "ответ на вопрос"
        told = what if question is None else f"{what} {question}"
        return Notice(
            f"Shtroba: {what} — {project.name}",
            f"«{project.name}»: {told} от {who} — принять в просмотре.\n\n"
            f"{short}\n\nАдминка: {self.admin_url(project)}",
        )

    def for_user(
        self, kind: str, project: Project, lang: str, reason: str = "", code: str | None = None
    ) -> Notice:
        """«accepted», «ready» or «needs_input» in the person's language; with code — for a person
        without an account (GUEST_TEXTS)."""
        texts = (USER_TEXTS if code is None else GUEST_TEXTS)[kind]
        subject, body = texts.get(lang, texts["ru"])
        url = f"{self.public_url}/" if self.public_url else ""
        values = {"name": project.name, "url": url, "reason": reason, "code": code or ""}
        return Notice(subject.format(**values), body.format(**values).rstrip())


def recipient(session: Session, user: AppUser | None) -> Recipient | None:
    """The person's e-mail, their Telegram chat (a private chat id is the Telegram user id of
    their login account) and language."""
    if user is None:
        return None
    account = session.scalar(
        select(OAuthAccount.provider_user_id)
        .where(OAuthAccount.user_id == user.id, OAuthAccount.provider == tg.PROVIDER)
        .order_by(OAuthAccount.created_at.desc())
        .limit(1)
    )
    chat = int(account) if account is not None and account.lstrip("-").isdigit() else None
    return Recipient(user.email, chat, iq.lang_of(user.lang))


def status_notice(
    session: Session, notifier: Notifier, project: Project
) -> tuple[Recipient | None, Notice] | None:
    """The person's notice of the project's intake status: «ready» or «needs_input» (with the
    reason) to the owner of its «Мой ремонт», or to the contact e-mail of an upload without an
    account, with its code (no live code — the operator issues a new one); other statuses tell
    nobody."""
    status = project.intake_status
    if status not in ("ready", "needs_input"):
        return None
    if project.contact_email:
        lang = iq.lang_of(project.contact_lang)
        code = guest_upload.live_code(session, project) or "—"
        notice = notifier.for_user(status, project, lang, project.intake_reason or "", code)
        return Recipient(project.contact_email, None, lang), notice
    owner = iq.owner_of(session, project)
    lang = iq.lang_of(owner.lang if owner is not None else None)
    notice = notifier.for_user(status, project, lang, project.intake_reason or "")
    return recipient(session, owner), notice


def from_env(env: dict[str, str] | None = None) -> Notifier:
    """The notifier of a command (`project publish`): the same variables as the server — SMTP_*,
    TELEGRAM_BOT_TOKEN, OPERATOR_*, SHTROBA_PUBLIC_URL. No SMTP — letters are not sent (not even to
    the log: the command runs against the real database)."""
    env = dict(os.environ) if env is None else env
    public = env.get("SHTROBA_PUBLIC_URL", "").rstrip("/")
    try:
        chats = operator_chats(env)
    except ConfigError as exc:
        log.warning("%s", exc)
        chats = ()
    return Notifier(
        mailer=mailer_from_env(env, local=False),
        bot=telegram.telegram_from_env(env),
        operator_chats=chats,
        operator_email=env.get("OPERATOR_NOTIFY_EMAIL", "").strip() or None,
        public_url=public,
    )
