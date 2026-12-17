"""OAuth users, account type and workspace (a firm or "Мой ремонт"), who opens the studio
price list, login sessions."""

from __future__ import annotations

import re
from collections.abc import Collection
from datetime import timedelta

from sqlalchemy import delete, func, select
from sqlalchemy.orm import Session

from floorplan_engine.service.db.access.audit import audit
from floorplan_engine.service.db.access.core import (
    PRICE_ROLES,
    SESSION_DAYS,
    AccessError,
    AccountType,
    aware,
    new_token,
    now,
    token_hash,
)
from floorplan_engine.service.db.models import (
    AppUser,
    Membership,
    OAuthAccount,
    Project,
    ProjectMember,
    Studio,
    UserSession,
)


def oauth_login(
    session: Session,
    provider: str,
    provider_user_id: str,
    email: str | None,
    email_verified: bool,
    name: str = "",
    superusers: Collection[str] = (),
    phone: str | None = None,
) -> AppUser:
    """User by provider account; a new account gets a new user or, if the provider confirmed an
    e-mail or phone (phone, "+380…", Telegram login) that already exists, the same user.
    superusers are e-mails and phones of the platform owners (from the environment)."""
    email = email.strip().lower() if email else None
    account = session.scalar(
        select(OAuthAccount).where(
            OAuthAccount.provider == provider, OAuthAccount.provider_user_id == provider_user_id
        )
    )
    user = session.get(AppUser, account.user_id) if account is not None else None
    if user is None and email and email_verified:
        user = session.scalar(select(AppUser).where(func.lower(AppUser.email) == email))
    if user is None and phone:
        user = session.scalar(select(AppUser).where(AppUser.phone == phone))
    if user is None:
        free = email if email and email_verified else None
        user = AppUser(email=free, phone=phone, name=name)
        session.add(user)
        session.flush()
    if phone and not user.phone:
        user.phone = phone
    if account is None:
        session.add(
            OAuthAccount(
                user_id=user.id, provider=provider, provider_user_id=provider_user_id, email=email
            )
        )
    if not user.name and name:
        user.name = name
    owners = {s.strip().lower() for s in superusers}
    if (user.email and user.email.lower() in owners) or (user.phone and user.phone in owners):
        user.is_superuser = True
    user.last_login_at = now()
    session.flush()
    audit(session, "login", user=user, payload={"provider": provider})
    return user


def set_account_type(session: Session, user: AppUser, kind: AccountType) -> Studio:
    """Workspace on first login: client is personal ("Мой ремонт", one project), pro is a firm
    (registration with name and kind, register_firm); the user is the owner. The workspace type is
    studio.kind; the user's account_type is a hint for the start screen; the chosen type never
    changes."""
    if user.account_type is not None:
        raise AccessError("тип учётной записи уже выбран")
    user.account_type = kind
    name = user.name or user.email or ("Студия" if kind == "pro" else "Мой проект")
    studio = Studio(name=name, kind="studio" if kind == "pro" else "personal")
    session.add(studio)
    session.flush()
    session.add(Membership(studio_id=studio.id, user_id=user.id, role="owner"))
    session.flush()
    return studio


# Firm kind at registration: design or project, electrical installation, renovation and
# construction, private tradesperson
FIRM_KINDS = ("design", "electric", "construction", "master")
PHONE_RE = re.compile(r"^\+?[\d\s()\-]{5,40}$")


def register_firm(
    session: Session, user: AppUser, name: str, business: str, city: str = "", phone: str = ""
) -> Studio:
    """Firm registration on first login (type pro): name, kind, city and phone; the user is the
    owner. One workspace per person (several firms later)."""
    name, city, phone = name.strip(), city.strip(), phone.strip()
    if not name:
        raise AccessError("Укажите название фирмы")
    if len(name) > 200:
        raise AccessError("Название фирмы — не длиннее 200 символов")
    if business not in FIRM_KINDS:
        raise AccessError("Выберите, чем занимается фирма")
    if len(city) > 100:
        raise AccessError("Город — не длиннее 100 символов")
    if phone and not PHONE_RE.match(phone):
        raise AccessError("Телефон — цифры, пробелы, скобки и «+»")
    space = user_space(session, user)
    if space is not None:
        raise AccessError(f"Вы уже в «{space.name}»")
    studio = set_account_type(session, user, "pro")
    studio.name, studio.business, studio.city, studio.phone = name, business, city, phone
    session.flush()
    audit(session, "firm_register", user=user, payload={"business": business})
    return studio


def user_space(session: Session, user: AppUser) -> Studio | None:
    """The user's one workspace (membership.user_id is unique): their firm or "Мой ремонт", or
    the firm where they are an employee."""
    return session.scalar(
        select(Studio)
        .join(Membership, Membership.studio_id == Studio.id)
        .where(Membership.user_id == user.id)
    )


def price_studio(session: Session, user: AppUser) -> Studio | None:
    """The workspace whose price list the user opens and edits (PRICE_ROLES): a studio account
    (account_type pro) that is the owner or designer there; None for the rest. A superuser
    without one still opens the price page (api/auth.py, Auth._prices)."""
    if user.account_type != "pro":
        return None
    row = session.execute(
        select(Studio, Membership.role)
        .join(Membership, Membership.studio_id == Studio.id)
        .where(Membership.user_id == user.id)
    ).first()
    if row is None or row[1] not in PRICE_ROLES:
        return None
    return row[0]


def can_open_prices(session: Session, user: AppUser) -> bool:
    """The price page is open to the user: a superuser, or the owner or designer of a studio
    account (price_studio)."""
    return user.is_superuser or price_studio(session, user) is not None


def own_studio(session: Session, user: AppUser) -> Studio | None:
    """The user's workspace if they are its owner: their firm or "Мой ремонт"."""
    return session.scalar(
        select(Studio)
        .join(Membership, Membership.studio_id == Studio.id)
        .where(Membership.user_id == user.id, Membership.role == "owner")
    )


def client_projects(session: Session, user: AppUser) -> int:
    """How many projects a client has: in the personal workspace and by invite. A client whose
    access term ran out still has the project (decision 2026-11-28): the one-project limit is
    freed only when the studio removes them from it."""
    personal = session.scalar(
        select(func.count(Project.id))
        .join(Studio, Studio.id == Project.studio_id)
        .join(Membership, Membership.studio_id == Studio.id)
        .where(Membership.user_id == user.id, Studio.kind == "personal")
    )
    invited = session.scalar(
        select(func.count()).where(ProjectMember.user_id == user.id, ProjectMember.role == "client")
    )
    return int(personal or 0) + int(invited or 0)


def drop_empty_personal(session: Session, user: AppUser) -> bool:
    """A client's «Мой ремонт» with no project goes away and the account type is unset: the
    person was made a client on first login (SHTROBA_SIGNUP=personal, api/auth.py) and then
    accepts an invite, which gives the type by its role. A space with a project stays. True if
    dropped."""
    if user.account_type != "client":
        return False
    studio = own_studio(session, user)
    if studio is None or studio.kind != "personal":
        return False
    if session.scalar(select(Project.id).where(Project.studio_id == studio.id).limit(1)):
        return False
    session.execute(delete(Studio).where(Studio.id == studio.id))  # membership: cascade
    user.account_type = None
    session.flush()
    return True


def create_session(session: Session, user: AppUser, user_agent: str = "") -> str:
    """New session; returns the token for the cookie (only its hash is stored)."""
    token = new_token()
    t = now()
    session.add(
        UserSession(
            user_id=user.id,
            token_hash=token_hash(token),
            user_agent=user_agent[:500],
            created_at=t,
            last_seen_at=t,
            expires_at=t + timedelta(days=SESSION_DAYS),
        )
    )
    session.flush()
    return token


def session_user(session: Session, token: str) -> AppUser | None:
    """User by session token; None for an expired session or a blocked user."""
    row = session.scalar(select(UserSession).where(UserSession.token_hash == token_hash(token)))
    if row is None or aware(row.expires_at) <= now():
        return None
    user = session.get(AppUser, row.user_id)
    if user is None or not user.is_active:
        return None
    row.last_seen_at = now()
    return user


def end_session(session: Session, token: str) -> None:
    row = session.scalar(select(UserSession).where(UserSession.token_hash == token_hash(token)))
    if row is not None:
        session.delete(row)
        session.flush()


def end_all_sessions(session: Session, user: AppUser) -> None:
    for row in session.scalars(select(UserSession).where(UserSession.user_id == user.id)):
        session.delete(row)
    session.flush()
