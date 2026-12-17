"""Studios, users and login: accounts, sessions, login codes and tickets, memberships, the
studio profile and symbol samples (docs/database.md, «Доступ» and «Вход»)."""

from __future__ import annotations

import uuid
from datetime import datetime
from typing import TYPE_CHECKING, Any

from sqlalchemy import (
    BigInteger,
    Boolean,
    CheckConstraint,
    DateTime,
    ForeignKey,
    Index,
    Integer,
    Numeric,
    String,
    Text,
    UniqueConstraint,
    text,
)
from sqlalchemy.orm import Mapped, mapped_column, relationship

from floorplan_engine.service.db.models.base import Base, _created, _id

if TYPE_CHECKING:
    from floorplan_engine.service.db.models.projects import Project


class Studio(Base):
    """Project workspace: a studio or installer (`studio`), or the personal workspace of a flat
    owner (`personal`, one project). The access boundary is the studio."""

    __tablename__ = "studio"
    # At most one core studio (decision 2026-12-05)
    __table_args__ = (
        CheckConstraint("plan IN ('free', 'pro')", name="studio_plan"),
        Index("uq_studio_one_core", "core", unique=True, postgresql_where=text("core")),
    )
    # plan is not fetched back on insert (RETURNING): rows are written on older schemas in tests
    __mapper_args__ = {"eager_defaults": False}  # noqa: RUF012
    id: Mapped[uuid.UUID] = _id()
    name: Mapped[str] = mapped_column(String(200))
    kind: Mapped[str] = mapped_column(String(20), default="studio")  # studio | personal | unowned
    # Firm (kind = studio) at registration: kind, city, phone (access.register_firm)
    business: Mapped[str | None] = mapped_column(String(20))  # design | electric | …
    city: Mapped[str] = mapped_column(String(100), default="")
    phone: Mapped[str] = mapped_column(String(40), default="")
    # Folder of the studio's projects in the viewer root (access.studio_folder): None — its own
    # folder named by id, "" — the root itself (the operator's projects/, access.claim_root)
    folder: Mapped[str | None] = mapped_column(String(100))
    # Plan of the workspace (decision 2026-12-05, docs/free-plan.md, db/plans.py): free | pro
    # Only a server default: an insert does not name the column (tests write on older schemas)
    plan: Mapped[str] = mapped_column(String(10), server_default="free")
    # The core studio (the operator's, decision 2026-12-05): its price list is the base layer of
    # every other studio's and the only one of "Мой ремонт" (access.core_studio, set_core)
    core: Mapped[bool] = mapped_column(Boolean, default=False)
    # The chat assistant's spend per month, $: None — the default (db/assistant_limits.py)
    assistant_usd: Mapped[float | None] = mapped_column(Numeric(10, 2, asdecimal=False))
    created_at: Mapped[datetime] = _created()
    profile: Mapped[StudioProfile | None] = relationship(back_populates="studio")
    projects: Mapped[list[Project]] = relationship(back_populates="studio")


class AppUser(Base):
    """User (user is a reserved word in Postgres). No passwords: login through OAuth
    (oauth_account). email may be empty, not every provider returns it; phone comes from the
    Telegram login (db/telegram_login.py), "+380…"."""

    __tablename__ = "app_user"
    id: Mapped[uuid.UUID] = _id()
    email: Mapped[str | None] = mapped_column(String(320), unique=True)
    phone: Mapped[str | None] = mapped_column(String(20), unique=True)
    name: Mapped[str] = mapped_column(String(200), default="")
    # client is a flat owner, pro is a studio or installer; None means not chosen yet
    account_type: Mapped[str | None] = mapped_column(String(10))
    is_superuser: Mapped[bool] = mapped_column(Boolean, default=False)  # sees everything
    is_active: Mapped[bool] = mapped_column(Boolean, default=True)
    # Language of letters and bot messages about projects (ru | uk | en, api/notify.py), taken
    # from the upload; None — Russian. Deferred: migration 0022 reads users through this model
    # on a schema without the column
    lang: Mapped[str | None] = mapped_column(String(5), deferred=True)
    last_login_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    created_at: Mapped[datetime] = _created()


class OAuthAccount(Base):
    """Account at a login provider (google, …), linked to a user."""

    __tablename__ = "oauth_account"
    __table_args__ = (UniqueConstraint("provider", "provider_user_id"),)
    id: Mapped[uuid.UUID] = _id()
    user_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("app_user.id", ondelete="CASCADE"))
    provider: Mapped[str] = mapped_column(String(20))
    provider_user_id: Mapped[str] = mapped_column(String(255))
    email: Mapped[str | None] = mapped_column(String(320))
    created_at: Mapped[datetime] = _created()


class UserSession(Base):
    """Login session: the cookie holds a random token, the table only its sha256."""

    __tablename__ = "user_session"
    id: Mapped[uuid.UUID] = _id()
    user_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("app_user.id", ondelete="CASCADE"))
    token_hash: Mapped[str] = mapped_column(String(64), unique=True)
    user_agent: Mapped[str] = mapped_column(Text, default="")
    created_at: Mapped[datetime] = _created()
    last_seen_at: Mapped[datetime] = _created()
    expires_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))


class EmailCode(Base):
    """E-mail login code (db/email_codes.py): one-time, 6 digits, only the sha256 of "email:code" is
    stored; entry attempts and send time are kept for limits."""

    __tablename__ = "email_code"
    __table_args__ = (Index("ix_email_code_email_created", "email", "created_at"),)
    id: Mapped[uuid.UUID] = _id()
    email: Mapped[str] = mapped_column(String(320))
    code_hash: Mapped[str] = mapped_column(String(64))
    attempts: Mapped[int] = mapped_column(Integer, default=0)
    created_at: Mapped[datetime] = _created()
    expires_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    used_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)


class LoginTicket(Base):
    """Telegram login (db/telegram_login.py): the page gives the link t.me/<bot>?start=<token>, the
    bot remembers the chat on "/start token" and the phone on contact; the page polls the ticket
    and logs in. Only the sha256 of the token is stored."""

    __tablename__ = "login_ticket"
    __table_args__ = (Index("ix_login_ticket_chat", "chat_id", "created_at"),)
    id: Mapped[uuid.UUID] = _id()
    token_hash: Mapped[str] = mapped_column(String(64), unique=True)
    lang: Mapped[str] = mapped_column(String(5), default="ru")
    chat_id: Mapped[int | None] = mapped_column(BigInteger)
    telegram_user_id: Mapped[str | None] = mapped_column(String(32))
    phone: Mapped[str | None] = mapped_column(String(20))
    name: Mapped[str] = mapped_column(String(200), default="")
    created_at: Mapped[datetime] = _created()
    expires_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    used_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)


class Membership(Base):
    """A person in a workspace (studio.id is the key): the owner of a firm or of "Мой ремонт",
    or a firm employee. One workspace per person (several firms — later): the unique user_id."""

    __tablename__ = "membership"
    __table_args__ = (UniqueConstraint("user_id", name="uq_membership_one_space"),)
    studio_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("studio.id", ondelete="CASCADE"), primary_key=True
    )
    user_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("app_user.id", ondelete="CASCADE"), primary_key=True
    )
    role: Mapped[str] = mapped_column(String(20))  # owner | designer | installer
    created_at: Mapped[datetime] = _created()


class StudioProfile(Base):
    """Studio profile: what currently lives in projects/studio.yaml."""

    __tablename__ = "studio_profile"
    studio_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("studio.id", ondelete="CASCADE"), primary_key=True
    )
    organization: Mapped[str] = mapped_column(Text, default="")
    stage: Mapped[str] = mapped_column(String(40), default="")
    signatures: Mapped[list[Any]] = mapped_column(default=list)
    studio: Mapped[Studio] = relationship(back_populates="profile")


class Symbol(Base):
    """Studio symbol sample for recognising electrical points on sheets."""

    __tablename__ = "symbol"
    id: Mapped[uuid.UUID] = _id()
    studio_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("studio.id", ondelete="CASCADE"))
    point_type: Mapped[str] = mapped_column(String(40))  # socket | switch | …
    object_key: Mapped[str] = mapped_column(Text)
