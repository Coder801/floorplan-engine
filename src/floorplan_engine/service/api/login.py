"""Login routes of the viewer: /api/auth/* (who is logged in, Google, an e-mail code, Telegram,
an access code, development logins, logout, account type and firm registration, deleting one's
own account) and /api/invites/*. The rules are db/access; the session, the cookie and the access
check are api/auth.Auth (`login_router` is installed by Auth.install)."""

from __future__ import annotations

from typing import TYPE_CHECKING, Any, Literal
from urllib.parse import quote

from authlib.integrations.starlette_client import OAuthError
from fastapi import APIRouter, Body, HTTPException, Request
from fastapi.responses import JSONResponse, RedirectResponse, Response
from sqlalchemy.orm import Session
from starlette.concurrency import run_in_threadpool

from floorplan_engine.service import erasure
from floorplan_engine.service.api.auth_config import COOKIE, WEBHOOK_PATH, client_ip
from floorplan_engine.service.api.mail import MailError, send_code
from floorplan_engine.service.db import access as acc
from floorplan_engine.service.db import access_codes, plans, studio_access
from floorplan_engine.service.db import email_codes as codes
from floorplan_engine.service.db import telegram_login as tg
from floorplan_engine.service.db.models import AppUser, Project

if TYPE_CHECKING:
    from floorplan_engine.service.api.auth import Auth


def user_json(db: Session, user: AppUser) -> dict[str, Any]:
    """The user and their workspace: a firm (kind studio, type and city) or personal."""
    space = acc.user_space(db, user)
    return {
        "id": str(user.id),
        "name": user.name,
        "email": user.email,
        "phone": user.phone,
        "account_type": user.account_type,
        "superuser": user.is_superuser,
        # The studio price page is open (acc.can_open_prices): the front hides it otherwise
        "prices": acc.can_open_prices(db, user),
        # The "Команда и доступ" screen is open (studio_access.manager): owner or designer of a firm
        "access": studio_access.can_manage(db, user),
        "space": None
        if space is None
        else {
            "kind": space.kind,
            "name": space.name,
            "business": space.business,
            "city": space.city,
            "plan": plans.plan_of(space),
        },
    }


def _own_plan(db: Session, user: AppUser | None) -> str | None:
    """free | pro of the user's workspace; None — not logged in or no workspace yet."""
    space = acc.user_space(db, user) if user is not None else None
    return plans.plan_of(space) if space is not None else None


def code_json(db: Session, who: acc.Principal | None) -> dict[str, Any] | None:
    """Logged in by code: the code's project (folder and name) for the header and opening the
    project.
    """
    if who is None or not who.by_code:
        return None
    project = db.get(Project, who.code_project)
    if project is None:
        return None
    # The letters of an upload without an account go here: told to the client only, not to a viewer
    email = project.contact_email if who.code_role == "client_code" else None
    return {"project": project.slug, "name": project.name, "email": email}


def login_router(auth: Auth) -> APIRouter:
    r = APIRouter()
    _session_routes(auth, r)
    _email_routes(auth, r)
    _telegram_routes(auth, r)
    _code_routes(auth, r)
    _account_routes(auth, r)
    _invite_routes(auth, r)
    _delete_route(auth, r)
    return r


def _session_routes(auth: Auth, r: APIRouter) -> None:
    """Who is logged in."""
    cfg = auth.config

    @r.get("/api/auth/me")
    def me(request: Request) -> dict[str, Any]:
        with auth.db() as db:
            who = auth.principal(db, request)
            user = who.user if who is not None else None
            # Logged in by a code the studio has since revoked: say so once on the login
            # screen and forget the code
            revoked = who is None and auth._revoked_code(db, request)
            if revoked:
                request.session.pop("code", None)
            return {
                "auth": True,
                "user": user_json(db, user) if user is not None else None,
                # The plan of the caller's own workspace (db/plans.py): the "free version" badge
                "plan": _own_plan(db, user),
                "visitor": who is not None and who.visitor,
                "code": code_json(db, who),
                "code_revoked": revoked,
                "google": cfg.google,
                # Who registers (SHTROBA_SIGNUP): personal — no type choice and no firm
                # registration on the first login screen; any — as before
                "signup": cfg.signup,
                "email": auth.mailer is not None,
                "telegram": auth.telegram is not None,
                "dev": cfg.dev_login,
                "visitor_allowed": cfg.visitor,
                "feedback": auth.feedback,
                # The page /upload takes a project without an account (api/uploads.py)
                "upload": auth.uploads,
            }

    @r.get("/api/auth/google/login")
    async def google_login(request: Request, invite: str | None = None) -> Response:
        if not cfg.google:
            raise HTTPException(503, "вход через Google не настроен (GOOGLE_CLIENT_ID)")
        if invite:
            request.session["invite"] = invite
        redirect = f"{cfg.public_url}/api/auth/google/callback"
        client = auth.oauth.create_client("google")
        response: Response = await client.authorize_redirect(request, redirect)
        return response

    @r.get("/api/auth/google/callback")
    async def google_callback(request: Request) -> Response:
        client = auth.oauth.create_client("google")
        try:
            token = await client.authorize_access_token(request)
        except OAuthError as exc:
            return RedirectResponse(f"{cfg.public_url}/?auth_error={quote(str(exc.error))}")
        info = token.get("userinfo") or {}
        invite = request.session.pop("invite", None)
        session_token, error = await run_in_threadpool(
            auth._finish_login, info, invite, request.headers.get("user-agent", "")
        )
        target = f"{cfg.public_url}/" + (f"?auth_error={quote(error)}" if error else "")
        response = RedirectResponse(target)
        auth._set_cookie(response, session_token)
        return response


def _email_routes(auth: Auth, r: APIRouter) -> None:
    """Login with a code by e-mail."""

    @r.post("/api/auth/email/start")
    def email_start(
        email: str = Body(..., embed=True), lang: str = Body("ru", embed=True)
    ) -> dict[str, Any]:
        """Code by e-mail. Does not reveal whether the user exists: the account appears on
        login.
        """
        if auth.mailer is None:
            raise HTTPException(503, "вход по коду не настроен (SMTP_HOST)")
        with auth.db() as db:
            try:
                code = codes.issue_code(db, email)
            except codes.TooSoonError as exc:
                raise HTTPException(
                    429, str(exc), headers={"Retry-After": str(exc.seconds)}
                ) from exc
            except acc.AccessError as exc:
                raise HTTPException(400, str(exc)) from exc
            to = codes.normalize_email(email)
            try:
                send_code(auth.mailer, to, code, lang)
            except MailError as exc:
                raise HTTPException(503, "письмо не ушло — попробуйте позже") from exc
        return {"sent": True, "resend_in": codes.CODE_RESEND_SECONDS}

    @r.post("/api/auth/email/verify")
    def email_verify(
        request: Request,
        email: str = Body(..., embed=True),
        code: str = Body(..., embed=True),
        invite: str | None = Body(None, embed=True),
    ) -> Response:
        """Login by code: the user (the same as with Google if the e-mail matches), invite,
        cookie session."""
        if auth.mailer is None:
            raise HTTPException(503, "вход по коду не настроен (SMTP_HOST)")
        with auth.db() as db:
            try:
                address = codes.check_code(db, email, code)
            except acc.AccessError as exc:
                raise HTTPException(400, str(exc)) from exc
        info = {"sub": address, "email": address, "email_verified": True, "name": ""}
        token, error = auth._finish_login(
            info, invite, request.headers.get("user-agent", ""), codes.PROVIDER
        )
        response = JSONResponse({"ok": True, "invite_error": error})
        auth._set_cookie(response, token)
        return response


def _telegram_routes(auth: Auth, r: APIRouter) -> None:
    """Login with Telegram."""

    @r.post("/api/auth/telegram/start")
    def telegram_start(lang: str = Body("ru", embed=True)) -> dict[str, Any]:
        """Login ticket and the bot link; the page opens it and polls status."""
        if auth.telegram is None:
            raise HTTPException(503, "вход через Telegram не настроен (TELEGRAM_BOT_TOKEN)")
        try:
            bot = auth.bot_name()
        except Exception as exc:  # Bot API unavailable
            raise HTTPException(503, "бот Telegram сейчас недоступен") from exc
        with auth.db() as db:
            token = tg.issue_ticket(db, lang)
        return {
            "token": token,
            "url": f"https://t.me/{bot}?start={token}",
            "expires_in": tg.TICKET_MINUTES * 60,
        }

    @r.get("/api/auth/telegram/status")
    def telegram_status(request: Request, token: str, invite: str | None = None) -> Response:
        """Ticket poll: no number yet gives pending; once it arrives, login and a session
        cookie;
        an expired ticket gives 410."""
        if auth.telegram is None:
            raise HTTPException(503, "вход через Telegram не настроен (TELEGRAM_BOT_TOKEN)")
        with auth.db() as db:
            try:
                ticket = tg.claim_ticket(db, token)
            except acc.AccessError as exc:
                raise HTTPException(410, str(exc)) from exc
            if ticket is None:
                return JSONResponse({"status": "pending"})
            info = {"sub": ticket.telegram_user_id, "phone": ticket.phone, "name": ticket.name}
        session_token, error = auth._finish_login(
            info, invite, request.headers.get("user-agent", ""), tg.PROVIDER
        )
        response = JSONResponse({"status": "done", "invite_error": error})
        auth._set_cookie(response, session_token)
        return response

    @r.post(WEBHOOK_PATH)
    async def telegram_webhook(request: Request) -> dict[str, bool]:
        """Updates from the Bot API (https); the secret is in a header set by setWebhook."""
        given = request.headers.get("x-telegram-bot-api-secret-token", "")
        if auth.telegram is None or given != auth.webhook_secret():
            raise HTTPException(403, "не бот")
        update = await request.json()
        await run_in_threadpool(auth.handle_update, update)
        return {"ok": True}


def _code_routes(auth: Auth, r: APIRouter) -> None:
    """Login with an access code, development logins, logout."""
    cfg = auth.config

    @r.post("/api/auth/code")
    def code_login(request: Request, code: str = Body(..., embed=True)) -> dict[str, Any]:
        """Login by project access code: if the code is valid, its id goes into a signed cookie,
        and every
        later request checks that the code was not revoked. No account is created."""
        ip = client_ip(request)
        if auth.limiter.blocked(ip):
            raise HTTPException(429, "Слишком много неверных кодов — попробуйте позже")
        with auth.db() as db:
            try:
                row = access_codes.use_code(db, code)
            except acc.AccessError as exc:
                auth.limiter.fail(ip)
                raise HTTPException(400, str(exc)) from exc
            project = db.get(Project, row.project_id)
            request.session["code"] = str(row.id)
            return {"ok": True, "project": project.slug if project else None}

    @r.post("/api/auth/dev")
    def dev_login(request: Request) -> Response:
        """Development login: as the first superuser, without Google or e-mail."""
        if not cfg.dev_login:
            raise HTTPException(403, "вход для разработки выключен")
        email = cfg.superusers[0]
        info = {"sub": email, "email": email, "email_verified": True, "name": ""}
        token, _ = auth._finish_login(info, None, request.headers.get("user-agent", ""), "dev")
        response = JSONResponse({"ok": True})
        auth._set_cookie(response, token)
        return response

    @r.post("/api/auth/visitor")
    def visitor(request: Request) -> dict[str, bool]:
        if not cfg.visitor:
            raise HTTPException(403, "гостевой вход выключен")
        request.session["visitor"] = True
        return {"visitor": True}

    @r.post("/api/auth/logout")
    def logout(request: Request) -> Response:
        token = request.cookies.get(COOKIE)
        if token:
            with auth.db() as db:
                acc.end_session(db, token)
        request.session.clear()
        response = JSONResponse({"ok": True})
        response.delete_cookie(COOKIE, path="/")
        return response


def _account_routes(auth: Auth, r: APIRouter) -> None:
    """Account type and firm registration."""

    @r.post("/api/auth/account-type")
    def account_type(
        request: Request, kind: Literal["client"] = Body(..., embed=True, alias="type")
    ) -> dict[str, Any]:
        """Choose "Мой ремонт", the personal workspace; a firm uses /api/auth/firm."""
        with auth.db() as db:
            who = auth.principal(db, request)
            if who is None or who.user is None:
                raise HTTPException(401, "нужен вход")
            try:
                acc.set_account_type(db, who.user, kind)
            except acc.AccessError as exc:
                raise HTTPException(409, str(exc)) from exc
            auth._adopt(db, who.user)
            return user_json(db, who.user)

    @r.post("/api/auth/firm")
    def register_firm(
        request: Request,
        name: str = Body(..., embed=True),
        business: str = Body(..., embed=True),
        city: str = Body("", embed=True),
        phone: str = Body("", embed=True),
    ) -> dict[str, Any]:
        """Firm registration on first login: name, kind, city, phone. Closed while
        SHTROBA_SIGNUP=personal (403), except for the platform's own (Auth.may_register_firm)."""
        with auth.db() as db:
            who = auth.principal(db, request)
            if who is None or who.user is None:
                raise HTTPException(401, "нужен вход")
            if not auth.may_register_firm(who.user):
                raise HTTPException(403, "регистрация студий пока закрыта — только «Мой ремонт»")
            try:
                acc.register_firm(db, who.user, name, business, city, phone)
            except acc.AccessError as exc:
                raise HTTPException(409, str(exc)) from exc
            auth._adopt(db, who.user)
            return user_json(db, who.user)


def _delete_route(auth: Auth, r: APIRouter) -> None:
    """Deleting one's own account (service/erasure.py, docs/my-renovation-launch.md, «Личные
    данные»)."""

    @r.delete("/api/auth/me", status_code=204)
    def delete_me(request: Request, confirm: str = Body("", embed=True)) -> Response:
        """{confirm: own e-mail or phone}: the account, its «Мой ремонт» with the projects and
        their files; a mismatch — 422, a firm with other people or projects — 409. Logs out."""
        if auth.store is None:
            raise HTTPException(503, "удаление аккаунта — только с проектами в базе")
        with auth.sessions() as db:
            who = auth.principal(db, request)
            if who is None or who.user is None:
                raise HTTPException(401, "нужен вход")
            try:
                erasure.delete_account(db, auth.store, who.user, confirm)
            except erasure.ErasureError as exc:
                db.rollback()
                raise HTTPException(exc.status, str(exc)) from exc
            db.commit()
        request.session.clear()
        response = Response(status_code=204)
        response.delete_cookie(COOKIE, path="/")
        return response


def _invite_routes(auth: Auth, r: APIRouter) -> None:
    """Invites."""

    @r.get("/api/invites/{token}")
    def invite_info(token: str) -> dict[str, Any]:
        with auth.db() as db:
            try:
                invite = acc.find_invite(db, token)
            except acc.AccessError as exc:
                raise HTTPException(404, str(exc)) from exc
            project = acc.project_of(db, invite)
            return {"role": invite.role, "project": project.name if project else None}

    @r.post("/api/invites/{token}/accept")
    def invite_accept(request: Request, token: str) -> dict[str, Any]:
        with auth.db() as db:
            who = auth.principal(db, request)
            if who is None or who.user is None:
                raise HTTPException(401, "нужен вход")
            try:
                invite = acc.accept_invite(db, who.user, token)
            except acc.AccessError as exc:
                raise HTTPException(409, str(exc)) from exc
            project = acc.project_of(db, invite)
            return {"role": invite.role, "project": project.slug if project else None}
