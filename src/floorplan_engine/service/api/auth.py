"""Viewer login: Google (OAuth, Authlib) and an e-mail code, cookie sessions, invites, a debug
guest.

Turned on by the environment (SHTROBA_AUTH=on); without it the viewer is open, as before
(locally). Access rules live in db/access/; this is the web part: routes /api/auth/*,
/api/invites/* and the middleware that checks access to /api/projects/{name}/… (decisions
2026-10-28, docs/database.md, "Login").

Environment:
  SHTROBA_AUTH=on              turn login on
  SHTROBA_SECRET               signing key for the OAuth state cookie (a long random string)
  SHTROBA_PUBLIC_URL           page address: https://… (with /api there) or http://127.0.0.1:5173
  GOOGLE_CLIENT_ID, GOOGLE_CLIENT_SECRET   Google OAuth client; without it there is no Google button
                               (/api/auth/me `google: false`). Left unset on the server at the
                               «Мой ремонт» launch (decision 3): login by e-mail code and Telegram
  SMTP_HOST, SMTP_PORT, SMTP_USER, SMTP_PASSWORD, MAIL_FROM   login code e-mails (mail.py);
                               without SMTP over http (locally) the code goes to the server log,
                               over https there is no code login
  TELEGRAM_BOT_TOKEN           bot for login by phone number (api/telegram.py); without it there
                               is no "Log in with Telegram" button. Over https the bot uses the
                               webhook <SHTROBA_PUBLIC_URL>/api/auth/telegram/webhook, over http
                               (locally) the server polls the Bot API itself
  A project access code (db/access_codes.py) needs no setup: it is issued in the admin or by the
  command `floorplan-engine access code projects/<name>`, login is /api/auth/code.
  SHTROBA_SUPERUSERS           e-mails or phones ("+380…") of platform owners, comma-separated
  SHTROBA_OWNER                e-mail or phone of the owner of folder projects: when they log in
                               and choose "Firm", folders without a database row move into their
                               studio (access.adopt_folders)
  SHTROBA_DEV_LOGIN=1          "Log in for development": login without Google or e-mail as the
                               first SHTROBA_SUPERUSERS address; http only (locally), not production
  SHTROBA_VISITOR=1            "Log in as guest" without an account, for debugging only: sees all
                               projects, read only; forbidden in the Railway "production"
                               environment
  FEEDBACK_NOTIFY_EMAIL        where a notice of new product feedback goes (api/feedback.py), by
                               the login mailer; without it there is no notice
  OPERATOR_TELEGRAM_CHAT_ID    «Мой ремонт» operator chats, comma-separated: new uploads, added
                               files, answers in threads (api/notify.py), by the login bot
  OPERATOR_NOTIFY_EMAIL        the operator's e-mail for the same notices, by the login mailer
  SHTROBA_SIGNUP               personal (default) — only «Мой ремонт»: a new account becomes a
                               client with a personal space on first login, POST /api/auth/firm
                               is 403; any — the person chooses, as before. A superuser and
                               SHTROBA_OWNER are never made clients and may register a firm
  DATABASE_URL                 database (db/session.py)
"""

from __future__ import annotations

import logging
import uuid
from collections.abc import Awaitable, Callable, Collection, Iterator
from contextlib import contextmanager
from dataclasses import dataclass, field
from typing import Any

from authlib.integrations.starlette_client import OAuth
from fastapi import FastAPI, Request
from fastapi.responses import JSONResponse, Response
from sqlalchemy.orm import Session, sessionmaker
from starlette.concurrency import run_in_threadpool
from starlette.middleware.sessions import SessionMiddleware

from floorplan_engine.service.api import notify, telegram
from floorplan_engine.service.api.admin import PREFIX as ADMIN_PREFIX
from floorplan_engine.service.api.admin import admin_router
from floorplan_engine.service.api.auth_config import (
    COOKIE,
    WEBHOOK_PATH,
    AuthConfig,
    CodeLimiter,
    ConfigError,
    identity,
)
from floorplan_engine.service.api.login import login_router
from floorplan_engine.service.api.mail import Mailer
from floorplan_engine.service.api.studio_access import PREFIX as STUDIO_PREFIX
from floorplan_engine.service.api.studio_access import studio_router
from floorplan_engine.service.db import access as acc
from floorplan_engine.service.db import access_codes, plans, studio_access
from floorplan_engine.service.db import intake_queue as iq
from floorplan_engine.service.db.models import AppUser, Project
from floorplan_engine.service.objects import ObjectStore

log = logging.getLogger(__name__)
GOOGLE_METADATA = "https://accounts.google.com/.well-known/openid-configuration"
# No login needed: the login itself, invites (to see what you are invited to), API docs
OPEN_PREFIXES = ("/api/auth/", "/api/invites/")
OPEN_PATHS = ("/api/intake",)  # the upload without an account (api/uploads.py)
PRICES_PATH = "/api/prices"  # studio price page (viewer.py): studio accounts only
# Studio product catalog (api/purchase.py, decision 2026-12-21): the same people as the price page
CATALOG_PATH = "/api/catalog"

# Re-exported: callers and tests import the settings from here
__all__ = [
    "COOKIE",
    "Auth",
    "AuthConfig",
    "CodeLimiter",
    "ConfigError",
    "denied",
    "identity",
    "project_access",
]


def denied(status: int, detail: str) -> JSONResponse:
    return JSONResponse({"detail": detail}, status_code=status)


def project_access(
    db: Session,
    who: acc.Principal,
    request: Request,
    key: str,
    project: Project | None,
    action: acc.Action,
) -> Response | None:
    """Access to a project, the same in the viewer (Auth.check) and the service API
    (project_guard): a project the caller cannot see gives 404 (other people's projects are not
    revealed), no permission gives 403, support access goes to the journal. None means let it
    through, with the role in request.state.role and the rights the project's workspace
    withholds from it (acc.withheld: `review` in «Мой ремонт», `invite` on free) in
    request.state.withheld — the card's `can` reads both (viewer_common.permitted)."""
    role = acc.project_role(db, who, project)
    if not acc.can(role, "view"):
        return denied(404, f"проекта {key} нет")
    if not acc.allowed(role, action, project):
        return denied(403, "нет права на это действие")
    if role == "support" and project is not None:
        payload = {"path": request.url.path}
        acc.audit(db, "support_access", user=who.user, project=project, payload=payload)
    request.state.role = role
    request.state.withheld = acc.withheld(role, project)
    return None


async def plan_required(_: Request, exc: Exception) -> Response:
    """What the free plan closes (plans.PlanRequired): 403 with the code the front reads."""
    return JSONResponse({"detail": str(exc), "code": plans.PLAN_REQUIRED}, status_code=403)


@dataclass
class Auth:
    """Login and access for one FastAPI app."""

    config: AuthConfig
    sessions: sessionmaker[Session]
    oauth: OAuth = field(default_factory=OAuth)
    mailer: Mailer | None = None  # login code e-mails; None means no code login
    telegram: telegram.TelegramApi | None = None  # bot for phone login; None means no button
    folders: Callable[[], Collection[str]] | None = None  # project folders (set by create_viewer)
    # File storage of database projects (set by create_viewer with store): deleting sources in
    # the admin and one's own account (service/erasure.py); None — projects in folders
    store: ObjectStore | None = None
    limiter: CodeLimiter = field(default_factory=CodeLimiter)  # access code guessing
    feedback: bool = False  # product feedback is on (api/feedback.py: projects in the database)
    uploads: bool = False  # «Мой ремонт» uploads are on (api/uploads.py: likewise)
    _bot_name: str | None = field(default=None, init=False, repr=False)

    def __post_init__(self) -> None:
        if self.config.google:
            self.oauth.register(
                "google",
                client_id=self.config.google_id,
                client_secret=self.config.google_secret,
                server_metadata_url=GOOGLE_METADATA,
                client_kwargs={"scope": "openid email profile"},
            )

    @property
    def notifier(self) -> notify.Notifier:
        """Notices of «Мой ремонт» by the login mailer and bot (api/notify.py)."""
        return notify.Notifier(
            mailer=self.mailer,
            bot=self.telegram,
            operator_chats=self.config.operator_chats,
            operator_email=self.config.operator_email,
            public_url=self.config.public_url,
        )

    @contextmanager
    def db(self) -> Iterator[Session]:
        with self.sessions() as s:
            yield s
            s.commit()

    def _exempt(self, user: AppUser) -> bool:
        """The platform's own people are not made «Мой ремонт» and may register a firm whatever
        SHTROBA_SIGNUP says: a superuser (the operator) and the owner of folder projects
        (SHTROBA_OWNER), who must choose a firm to adopt the folders."""
        owner = self.config.owner
        return user.is_superuser or (owner is not None and owner in (user.email, user.phone))

    def signs_up_personal(self, db: Session, user: AppUser) -> bool:
        """SHTROBA_SIGNUP=personal (decision 1 of docs/my-renovation-launch.md): a person who
        logs in with no account type and no workspace becomes a client with «Мой ремонт» (plan
        free) at once, without the choice. An invite accepted at login has given the type
        already; an invite accepted later drops the still empty space (acc.accept_invite)."""
        return (
            self.config.signup == "personal"
            and user.account_type is None
            and not self._exempt(user)
            and acc.user_space(db, user) is None
        )

    def may_register_firm(self, user: AppUser) -> bool:
        """Firm registration is open: SHTROBA_SIGNUP=any, or one of the platform's own."""
        return self.config.signup == "any" or self._exempt(user)

    def _adopt(self, db: Session, user: AppUser) -> None:
        """The folder owner (SHTROBA_OWNER) logged in or chose an account type: folders without a
        database row go to their studio. Not the owner, no folders or no type chosen yet:
        nothing."""
        owner = self.config.owner
        if owner and self.folders is not None and owner in (user.email, user.phone):
            acc.adopt_folders(db, owner, self.folders())

    # --- Telegram ------------------------------------------------------------------------

    def bot_name(self) -> str:
        """Bot name for the t.me/<name> link, fetched once from the Bot API."""
        assert self.telegram is not None
        if self._bot_name is None:
            self._bot_name = self.telegram.get_me()
        return self._bot_name

    def webhook_secret(self) -> str:
        return acc.token_hash(f"telegram:{self.config.secret}")

    def handle_update(self, update: dict[str, Any]) -> None:
        """Bot update (webhook or polling) goes to the login rules, in its own transaction."""
        assert self.telegram is not None
        with self.db() as db:
            telegram.handle_update(db, self.telegram, update)

    def start_telegram(self) -> None:
        """On server start: a webhook over https, background Bot API polling over http."""
        if self.telegram is None:
            return
        if self.config.secure:
            try:
                self.telegram.set_webhook(
                    self.config.public_url + WEBHOOK_PATH, self.webhook_secret()
                )
            except Exception as exc:  # network: login without Telegram, everything else works
                log.warning("Telegram setWebhook: %s", exc)
        else:
            telegram.start_polling(self.telegram, self.handle_update)

    # --- who is calling ----------------------------------------------------------------

    def principal(self, db: Session, request: Request) -> acc.Principal | None:
        token = request.cookies.get(COOKIE)
        if token:
            user = acc.session_user(db, token)
            if user is not None:
                return acc.Principal(user)
        code_id = request.session.get("code")
        if code_id:
            code = access_codes.active_code(db, uuid.UUID(code_id))
            if code is not None:
                return acc.Principal(
                    None,
                    code_project=code.project_id,
                    code_role=access_codes.code_role(code),
                    code_label=code.label,
                    code_id=code.id,
                )
        if self.config.visitor and request.session.get("visitor"):
            return acc.VISITOR
        return None

    def _revoked_code(self, db: Session, request: Request) -> bool:
        """The session holds an access code that the studio has revoked."""
        code_id = request.session.get("code")
        return bool(code_id) and access_codes.is_revoked(db, uuid.UUID(code_id))

    def check(self, request: Request) -> Response | None:
        """API request check; None means let it through. Not logged in gives 401, no access to the
        project gives 404 (other people's projects are not revealed), no permission gives 403."""
        path = request.url.path
        if not path.startswith("/api/") or path.startswith(OPEN_PREFIXES):
            return None
        if path.rstrip("/") in OPEN_PATHS:
            return None
        with self.db() as db:
            who = self.principal(db, request)
            if who is None:
                if self._revoked_code(db, request):
                    return denied(401, access_codes.REVOKED_CODE)
                return denied(401, "нужен вход")
            if path.startswith(ADMIN_PREFIX):  # platform admin (api/admin.py): superuser only
                if who.user is None or not who.user.is_superuser or not who.user.is_active:
                    return denied(403, "только для владельца платформы")
                request.state.admin = who.user.id
                return None
            if path == STUDIO_PREFIX or path.startswith(STUDIO_PREFIX + "/"):
                # Team and access of the caller's own firm (api/studio_access.py)
                if who.user is None or not studio_access.can_manage(db, who.user):
                    return denied(403, "доступом управляют владелец и дизайнер студии")
                request.state.studio_user = who.user.id
                return None
            parts = path.split("/")  # ["", "api", "projects", name, …]
            if path in (PRICES_PATH, CATALOG_PATH):  # the caller's own studio list
                return self._prices(db, who, request)
            if len(parts) < 4 or parts[2] != "projects" or not parts[3]:
                return None
            project = acc.project_by_key(db, parts[3], who)
            action: acc.Action = "view"
            if request.method == "POST" and parts[-1] == "variant":
                action = "choose_variant"
            elif request.method == "POST" and parts[4:] == ["wizard", "reset"]:
                action = "choose_variant"  # and `answer`: viewer_common.reset_right
            elif request.method == "POST" and parts[-1] == "answers":
                action = "answer"
            elif request.method == "POST" and parts[-2:] == ["answers", "review"]:
                action = "review"
            elif request.method == "POST" and parts[4:5] == ["threads"]:
                # Question threads and notes (api/viewer_threads.py): accepting a message or
                # closing the thread — `review`; a message needs `answer` in a question thread and
                # `note` in a note, checked there by the thread; whose threads — by the side there;
                # POST /threads itself, a message to the studio (a general thread) — `note`
                if len(parts) == 5:
                    action = "note"
                else:
                    action = "review" if parts[-1] in ("accept", "close") else "view"
            elif request.method == "POST" and parts[4:5] == ["notes"]:
                # Notes on sheets (api/viewer_notes.py): a pin needs `note`, the redraw `review`
                action = "review" if parts[-1] == "redraw" else "note"
            elif request.method == "POST" and parts[4:5] == ["revisions"]:
                # Revisions (api/viewer_revisions.py): fixing, a label, a rebuild — the studio
                action = "review"
            elif request.method == "POST" and parts[4:] == ["sources"]:
                # More files to a «Мой ремонт» project waiting for data (api/uploads.py):
                # its owner, or the client's code of an upload without an account
                action = "answer" if who.by_code else "manage"
            # POST /wizard writes both: viewer_common.wizard_body checks each part by the body
            refused = project_access(db, who, request, parts[3], project, action)
            if refused is not None:
                return refused
            # The card itself and the person's own files stay open while the project waits
            if project is not None and len(parts) > 4 and parts[4] not in ("sources", "source"):
                pending = self._intake_pending(project, request)
                if pending is not None:
                    return pending
            # Where the project folder is: its studio folder; a folder without a row — the root
            request.state.folder = (
                acc.studio_folder(project.studio) if project is not None else acc.ROOT_FOLDER
            )
        return None

    def _intake_pending(self, project: Project, request: Request) -> Response | None:
        """A «Мой ремонт» project still in the operator's queue (db/intake_queue.py): its person
        sees the card, not the sheets, the model or the threads — 409 `intake_pending`. The
        operator (a superuser) and support see everything to check it."""
        if not iq.pending(project) or request.state.role in ("superuser", "support"):
            return None
        detail = "проект ещё разбирается — листы появятся после разбора"
        return JSONResponse({"detail": detail, "code": iq.PENDING_CODE}, status_code=409)

    def _prices(self, db: Session, who: acc.Principal, request: Request) -> Response | None:
        """Studio price list: the owner or designer of a studio account edits the list of its own
        studio (acc.PRICE_ROLES; an installer gets 403); a superuser outside a studio and the
        debug guest — the root list (the guest only reads)."""
        user = who.user
        space = acc.user_space(db, user) if user is not None else None
        if user is not None and acc.can_open_prices(db, user):
            edit = True
        elif who.visitor and request.method == "GET":
            edit = False
        elif user is not None and space is not None and user.account_type == "pro":
            return denied(403, "прайс — только для владельца и дизайнера студии")
        else:
            return denied(403, "прайс — только для студии")
        request.state.edit_prices = edit
        request.state.folder = acc.studio_folder(space) if space is not None else acc.ROOT_FOLDER
        request.state.studio_id = space.id if space is not None else None  # viewer_db
        return None

    def project_folders(self, request: Request, root_names: Collection[str]) -> dict[str, str]:
        """Projects the caller sees: folder name → studio folder relative to the root. Database
        projects by their studio; folders in the root without a row (root_names) — for the guest
        and a superuser."""
        with self.db() as db:
            who = self.principal(db, request)
            if who is None:
                return {}
            shown = {
                p.slug: acc.studio_folder(p.studio)
                for p in db.scalars(acc.visible_projects(db, who))
                if p.slug is not None
            }
            for name in acc.visible_slugs(db, who, root_names):
                shown.setdefault(name, acc.ROOT_FOLDER)
            return shown

    # --- wiring into the app -----------------------------------------------------------

    def install(self, app: FastAPI) -> None:
        auth = self

        @app.middleware("http")
        async def guard(
            request: Request, call_next: Callable[[Request], Awaitable[Response]]
        ) -> Response:
            denied = await run_in_threadpool(auth.check, request)
            return denied if denied is not None else await call_next(request)

        # Outside the guard: the guard reads request.session (debug guest, invite)
        app.add_middleware(
            SessionMiddleware,
            secret_key=self.config.secret,
            session_cookie="shtroba_oauth",
            same_site="lax",
            https_only=self.config.secure,
        )
        app.add_exception_handler(plans.PlanRequired, plan_required)
        app.include_router(login_router(self))
        app.include_router(admin_router(self))
        app.include_router(studio_router(self))
        if self.telegram is not None:
            app.router.on_startup.append(self.start_telegram)

    def _set_cookie(self, response: Response, token: str) -> None:
        response.set_cookie(
            COOKIE,
            token,
            max_age=acc.SESSION_DAYS * 24 * 3600,
            httponly=True,
            secure=self.config.secure,
            samesite="lax",
            path="/",
        )

    def _finish_login(
        self, info: dict[str, Any], invite: str | None, user_agent: str, provider: str = "google"
    ) -> tuple[str, str | None]:
        """User from the provider answer (Google or e-mail code), invite acceptance, a new session;
        returns the session token and the invite error (if any)."""
        error: str | None = None
        with self.db() as db:
            user = acc.oauth_login(
                db,
                provider,
                str(info["sub"]),
                info.get("email"),
                bool(info.get("email_verified")),
                str(info.get("name") or ""),
                superusers=self.config.superusers,
                phone=info.get("phone"),
            )
            if invite:
                try:
                    acc.accept_invite(db, user, invite)
                except acc.AccessError as exc:
                    error = str(exc)
            if self.signs_up_personal(db, user):
                acc.set_account_type(db, user, "client")
            self._adopt(db, user)
            return acc.create_session(db, user, user_agent), error
