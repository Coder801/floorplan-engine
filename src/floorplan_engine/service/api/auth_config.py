"""Login settings from the environment (`AuthConfig.from_env`, the variables are listed in
api/auth.py), the session cookie name, who a superuser or the owner is (`identity`) and the
access code guessing limit (`CodeLimiter`)."""

from __future__ import annotations

import os
import time
from dataclasses import dataclass
from typing import Literal

from fastapi import Request

from floorplan_engine.service.db import telegram_login as tg

COOKIE = "shtroba_session"
WEBHOOK_PATH = "/api/auth/telegram/webhook"
# Who registers (SHTROBA_SIGNUP, decision 1 of docs/my-renovation-launch.md): personal — only
# «Мой ремонт», a new account becomes a client with a personal space on first login and firm
# registration is closed; any — the person chooses «Мой ремонт» or a firm, as before
Signup = Literal["personal", "any"]
SIGNUPS: tuple[Signup, ...] = ("personal", "any")
# Access code guessing: at most CODE_TRIES wrong codes per address in CODE_WINDOW seconds
CODE_TRIES = 20
CODE_WINDOW = 600


class ConfigError(RuntimeError):
    """The login environment is misconfigured: the service does not start."""


@dataclass(frozen=True)
class AuthConfig:
    secret: str
    public_url: str
    google_id: str | None = None
    google_secret: str | None = None
    superusers: tuple[str, ...] = ()
    visitor: bool = False
    dev_login: bool = False  # "Log in for development" as the first superuser
    owner: str | None = None  # SHTROBA_OWNER: whose project folders have no database row
    feedback_to: str | None = None  # FEEDBACK_NOTIFY_EMAIL: notice of new product feedback
    # The operator of «Мой ремонт» (api/notify.py): Telegram chats (OPERATOR_TELEGRAM_CHAT_ID,
    # comma-separated) and an e-mail (OPERATOR_NOTIFY_EMAIL) for new uploads and answers
    operator_chats: tuple[int, ...] = ()
    operator_email: str | None = None
    # The environment's default is personal (from_env); a config made in code (tests, tools)
    # keeps the old choice unless it says otherwise
    signup: Signup = "any"

    @property
    def google(self) -> bool:
        return bool(self.google_id and self.google_secret)

    @property
    def secure(self) -> bool:
        return self.public_url.startswith("https://")

    @classmethod
    def from_env(cls, env: dict[str, str] | None = None) -> AuthConfig | None:
        """Settings from the environment; None if login is off."""
        env = dict(os.environ) if env is None else env
        if env.get("SHTROBA_AUTH", "").lower() not in {"on", "1", "true"}:
            return None
        secret = env.get("SHTROBA_SECRET", "")
        if len(secret) < 32:
            raise ConfigError("SHTROBA_SECRET — не короче 32 символов")
        public = env.get("SHTROBA_PUBLIC_URL", "").rstrip("/")
        if not public.startswith(("http://", "https://")):
            raise ConfigError("SHTROBA_PUBLIC_URL — адрес страницы, http(s)://…")
        visitor = env.get("SHTROBA_VISITOR", "").lower() in {"1", "on", "true"}
        if visitor and env.get("RAILWAY_ENVIRONMENT_NAME", "").lower() == "production":
            raise ConfigError(
                "SHTROBA_VISITOR в production запрещён: гость видит проекты клиентов — "
                "включайте его в отдельном окружении (staging)"
            )
        superusers = tuple(
            identity(e) for e in env.get("SHTROBA_SUPERUSERS", "").split(",") if e.strip()
        )
        dev = env.get("SHTROBA_DEV_LOGIN", "").lower() in {"1", "on", "true"}
        if dev and (
            public.startswith("https://")
            or env.get("RAILWAY_ENVIRONMENT_NAME", "").lower() == "production"
        ):
            raise ConfigError(
                "SHTROBA_DEV_LOGIN — только для локальной разработки (http): на сервере любой "
                "вошёл бы суперпользователем"
            )
        if dev and not superusers:
            raise ConfigError(
                "SHTROBA_DEV_LOGIN — нужен SHTROBA_SUPERUSERS: вход под первым адресом"
            )
        signup = env.get("SHTROBA_SIGNUP", "").strip().lower() or "personal"
        if signup not in SIGNUPS:
            raise ConfigError(f"SHTROBA_SIGNUP: {signup!r} — personal или any")
        return cls(
            secret=secret,
            public_url=public,
            google_id=env.get("GOOGLE_CLIENT_ID") or None,
            google_secret=env.get("GOOGLE_CLIENT_SECRET") or None,
            superusers=superusers,
            visitor=visitor,
            dev_login=dev,
            owner=identity(env["SHTROBA_OWNER"]) if env.get("SHTROBA_OWNER", "").strip() else None,
            feedback_to=env.get("FEEDBACK_NOTIFY_EMAIL", "").strip() or None,
            operator_chats=operator_chats(env),
            operator_email=env.get("OPERATOR_NOTIFY_EMAIL", "").strip() or None,
            signup="any" if signup == "any" else "personal",
        )


def operator_chats(env: dict[str, str]) -> tuple[int, ...]:
    """OPERATOR_TELEGRAM_CHAT_ID: chat ids, comma-separated (a group id is negative); a value that
    is not a number stops the start instead of silently losing the notices."""
    chats = []
    for raw in env.get("OPERATOR_TELEGRAM_CHAT_ID", "").split(","):
        if not raw.strip():
            continue
        try:
            chats.append(int(raw.strip()))
        except ValueError as exc:
            raise ConfigError(
                f"OPERATOR_TELEGRAM_CHAT_ID: {raw.strip()!r} — не номер чата"
            ) from exc
    return tuple(chats)


class CodeLimiter:
    """Wrong access codes per client address, in process memory: CODE_TRIES per CODE_WINDOW
    seconds, then 429. A code is 40 bits, so brute force is out of reach anyway, but extra
    attempts are not welcome."""

    def __init__(self, tries: int = CODE_TRIES, window: float = CODE_WINDOW) -> None:
        self.tries, self.window = tries, window
        self._fails: dict[str, list[float]] = {}

    def blocked(self, key: str, t: float | None = None) -> bool:
        t = time.monotonic() if t is None else t
        recent = [f for f in self._fails.get(key, ()) if f > t - self.window]
        if recent:
            self._fails[key] = recent
        else:
            self._fails.pop(key, None)
        return len(recent) >= self.tries

    def fail(self, key: str, t: float | None = None) -> None:
        t = time.monotonic() if t is None else t
        self._fails.setdefault(key, []).append(t)


def client_ip(request: Request) -> str:
    """Client address: behind a proxy (Railway, Caddy) the first one from X-Forwarded-For."""
    forwarded = request.headers.get("x-forwarded-for", "")
    if forwarded:
        return forwarded.split(",")[0].strip()
    return request.client.host if request.client else "?"


def identity(value: str) -> str:
    """Who this is from the environment: a phone as "+380…", an e-mail in lower case (as stored
    for the user)."""
    value = value.strip()
    return tg.normalize_phone(value) if tg.is_phone(value) else value.lower()
