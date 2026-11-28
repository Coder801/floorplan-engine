"""Service database tables (SQLAlchemy 2): Postgres in production, SQLite in tests.

The schema follows the ER diagram in docs/database.md. YAML stays the project model format:
the database stores its versions (model_version), and the core still builds the drawing from
a folder. Files (sources, DXF, .epd, PNG, symbol samples) live in object storage: the database
holds only the object_key.
"""

from __future__ import annotations

import uuid
from datetime import UTC, date, datetime
from typing import Any, ClassVar

from sqlalchemy import (
    BigInteger,
    Boolean,
    CheckConstraint,
    Date,
    DateTime,
    Float,
    ForeignKey,
    Index,
    Integer,
    Numeric,
    String,
    Text,
    UniqueConstraint,
    Uuid,
    text,
)
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import DeclarativeBase, Mapped, mapped_column, relationship

# JSON is jsonb: indexes and queries inside it (Postgres only)
Json = JSONB()


def now() -> datetime:
    return datetime.now(UTC)


class Base(DeclarativeBase):
    type_annotation_map: ClassVar[dict[Any, Any]] = {dict[str, Any]: Json, list[Any]: Json}


def _id() -> Mapped[uuid.UUID]:
    return mapped_column(Uuid, primary_key=True, default=uuid.uuid4)


def _created() -> Mapped[datetime]:
    return mapped_column(DateTime(timezone=True), default=now)


# --- Studios and access (docs/database.md, "Access" and "Login") --------------------------


class Studio(Base):
    """Project workspace: a studio or installer (`studio`), or the personal workspace of a flat
    owner (`personal`, one project). The access boundary is the studio."""

    __tablename__ = "studio"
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


# --- Project and sources -------------------------------------------------------------


class Project(Base):
    __tablename__ = "project"
    # The name (slug) is unique inside a studio: two studios may each have their own kv42
    __table_args__ = (UniqueConstraint("studio_id", "slug", name="uq_project_studio_slug"),)
    id: Mapped[uuid.UUID] = _id()
    studio_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("studio.id", ondelete="CASCADE"))
    name: Mapped[str] = mapped_column(String(200))
    # Project folder in the viewer (projects/<slug>), while projects live in folders; for a
    # project of the service API (api/app.py) — its id in Storage
    slug: Mapped[str | None] = mapped_column(String(100))
    # State: values of service.models.ProjectState
    state: Mapped[str] = mapped_column(String(20), default="created")
    message: Mapped[str] = mapped_column(Text, default="")
    round: Mapped[int] = mapped_column(Integer, default=0)
    # Enabled services (decision 2026-11-23, db/services.py): keys of services.SERVICES;
    # None — all of them (projects made before the column lose nothing)
    services: Mapped[list[str] | None] = mapped_column(JSONB(none_as_null=True), nullable=True)
    created_at: Mapped[datetime] = _created()
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=now, onupdate=now)
    studio: Mapped[Studio] = relationship(back_populates="projects")
    sources: Mapped[list[Source]] = relationship(back_populates="project")


class ProjectMember(Base):
    """Access to one project: a client (flat owner) or an outside installer.
    A client is in one project only (partial unique index)."""

    __tablename__ = "project_member"
    __table_args__ = (
        Index(
            "uq_project_member_one_client",
            "user_id",
            unique=True,
            postgresql_where=text("role = 'client'"),
        ),
    )
    project_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("project.id", ondelete="CASCADE"), primary_key=True
    )
    user_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("app_user.id", ondelete="CASCADE"), primary_key=True
    )
    role: Mapped[str] = mapped_column(String(20))  # client | installer
    invited_by: Mapped[uuid.UUID | None] = mapped_column(
        ForeignKey("app_user.id", ondelete="SET NULL")
    )
    created_at: Mapped[datetime] = _created()
    # Access term (decision 2026-11-28, access.ACCESS_DAYS): after it the person no longer sees
    # the project (access.project_role); NULL — no term
    expires_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))


class Invite(Base):
    """Invite link to a studio or a project; only the sha256 of the token is stored."""

    __tablename__ = "invite"
    __table_args__ = (
        CheckConstraint(
            "(studio_id IS NULL) <> (project_id IS NULL)", name="invite_studio_or_project"
        ),
    )
    id: Mapped[uuid.UUID] = _id()
    studio_id: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("studio.id", ondelete="CASCADE"))
    project_id: Mapped[uuid.UUID | None] = mapped_column(
        ForeignKey("project.id", ondelete="CASCADE")
    )
    role: Mapped[str] = mapped_column(String(20))
    email: Mapped[str | None] = mapped_column(String(320))  # who it was sent to, for the list
    # Project invite: the access term in days the member gets on accept (expires_at = accept
    # time + days, project_member.expires_at); NULL — no term. The link itself lives expires_at
    access_days: Mapped[int | None] = mapped_column(Integer)
    token_hash: Mapped[str] = mapped_column(String(64), unique=True)
    invited_by: Mapped[uuid.UUID | None] = mapped_column(
        ForeignKey("app_user.id", ondelete="SET NULL")
    )
    created_at: Mapped[datetime] = _created()
    expires_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    accepted_by: Mapped[uuid.UUID | None] = mapped_column(
        ForeignKey("app_user.id", ondelete="SET NULL")
    )
    accepted_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    revoked_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))


class AccessCode(Base):
    """Project access code (db/access_codes.py): the studio issues a code, a person enters it on the
    login screen and opens that one project without an account. role: viewer — read only,
    client_code — the client also answers and sets the project up (decision 2026-11-11). Only the
    sha256 of the code is stored; label says who it was given to, for the list."""

    __tablename__ = "access_code"
    __table_args__ = (Index("ix_access_code_project", "project_id", "created_at"),)
    id: Mapped[uuid.UUID] = _id()
    project_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("project.id", ondelete="CASCADE"))
    code_hash: Mapped[str] = mapped_column(String(64), unique=True)
    code: Mapped[str | None] = mapped_column(String(16))
    label: Mapped[str] = mapped_column(String(200), default="")
    role: Mapped[str] = mapped_column(String(20), default="viewer", server_default="viewer")
    created_by: Mapped[uuid.UUID | None] = mapped_column(
        ForeignKey("app_user.id", ondelete="SET NULL")
    )
    created_at: Mapped[datetime] = _created()
    expires_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    revoked_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    uses: Mapped[int] = mapped_column(Integer, default=0)
    last_used_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))


class SupportGrant(Base):
    """Developer access to someone else's project: granted by the studio owner, with a reason and
    a term.
    """

    __tablename__ = "support_grant"
    id: Mapped[uuid.UUID] = _id()
    project_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("project.id", ondelete="CASCADE"))
    user_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("app_user.id", ondelete="CASCADE"))
    granted_by: Mapped[uuid.UUID | None] = mapped_column(
        ForeignKey("app_user.id", ondelete="SET NULL")
    )
    reason: Mapped[str] = mapped_column(Text, default="")
    created_at: Mapped[datetime] = _created()
    expires_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    revoked_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))


class AuditEvent(Base):
    """Audit log: logins, answers, builds, invites, downloads, support."""

    __tablename__ = "audit_event"
    __table_args__ = (Index("ix_audit_event_project", "project_id", "created_at"),)
    id: Mapped[uuid.UUID] = _id()
    # SET NULL: the journal outlives the project (project_guard.forget keeps its id in payload)
    project_id: Mapped[uuid.UUID | None] = mapped_column(
        ForeignKey("project.id", ondelete="SET NULL")
    )
    user_id: Mapped[uuid.UUID | None] = mapped_column(
        ForeignKey("app_user.id", ondelete="SET NULL")
    )
    action: Mapped[str] = mapped_column(String(30))
    payload: Mapped[dict[str, Any]] = mapped_column(default=dict)
    created_at: Mapped[datetime] = _created()


class Source(Base):
    __tablename__ = "source"
    __table_args__ = (UniqueConstraint("project_id", "sha256"),)
    id: Mapped[uuid.UUID] = _id()
    project_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("project.id", ondelete="CASCADE"))
    file_name: Mapped[str] = mapped_column(Text)
    sha256: Mapped[str] = mapped_column(String(64))
    kind: Mapped[str] = mapped_column(String(20))  # vector | raster | image | text | sketch
    pages: Mapped[int] = mapped_column(Integer, default=0)
    object_key: Mapped[str] = mapped_column(Text)
    created_at: Mapped[datetime] = _created()
    project: Mapped[Project] = relationship(back_populates="sources")


class FactsPage(Base):
    """Source page digest (facts.analysis.to_dict), cached by hash and algorithm version.
    The summary (scale, number of dimensions, confidence) is in columns: the "failed" gate and
    cross-project queries use it."""

    __tablename__ = "facts_page"
    __table_args__ = (UniqueConstraint("source_id", "page", "algo_version"),)
    id: Mapped[uuid.UUID] = _id()
    source_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("source.id", ondelete="CASCADE"))
    page: Mapped[int] = mapped_column(Integer)
    algo_version: Mapped[str] = mapped_column(String(20))
    adapter: Mapped[str] = mapped_column(String(10))  # vector | raster
    unit: Mapped[str] = mapped_column(String(4))
    scale_mm: Mapped[float | None] = mapped_column(Float)
    scale_dims: Mapped[int] = mapped_column(Integer, default=0)
    dims_count: Mapped[int] = mapped_column(Integer, default=0)
    confidence: Mapped[float] = mapped_column(Float, default=1.0)
    facts: Mapped[dict[str, Any]] = mapped_column()
    created_at: Mapped[datetime] = _created()


# --- Model, questions, builds ------------------------------------------------------


class ModelVersion(Base):
    """Project model version: YAML texts, who wrote them and when. The text is the truth
    (comments like "# PDF, масштаб" and the field order survive, a pull writes the files back
    byte for byte); `data` is a parsed copy by file name for queries and the admin."""

    __tablename__ = "model_version"
    __table_args__ = (UniqueConstraint("project_id", "version"),)
    id: Mapped[uuid.UUID] = _id()
    project_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("project.id", ondelete="CASCADE"))
    version: Mapped[int] = mapped_column(Integer)
    room_yaml: Mapped[str | None] = mapped_column(Text)
    electrical_yaml: Mapped[str | None] = mapped_column(Text)
    intake_yaml: Mapped[str | None] = mapped_column(Text)
    answers_yaml: Mapped[str | None] = mapped_column(Text)
    wiring_yaml: Mapped[str | None] = mapped_column(Text)  # manual route edits (read by the build)
    plumbing_yaml: Mapped[str | None] = mapped_column(Text)
    variant_yaml: Mapped[str | None] = mapped_column(Text)  # wiring variant chosen in the viewer
    furniture_yaml: Mapped[str | None] = mapped_column(Text)  # furniture plan (2026-11-15)
    data: Mapped[dict[str, Any]] = mapped_column(default=dict)
    author: Mapped[str] = mapped_column(String(20))  # analyzer | user | operator
    user_id: Mapped[uuid.UUID | None] = mapped_column(
        ForeignKey("app_user.id", ondelete="SET NULL")
    )
    created_at: Mapped[datetime] = _created()


class Revision(Base):
    """A named point of the project (decision 2026-11-28, db/revisions.py): v1, v2… in the viewer's
    version list, fixed by the studio on a model version; the versions in between are not listed.
    The first model version is v1 by itself. author: system (v1) | user | operator (the CLI)."""

    __tablename__ = "revision"
    __table_args__ = (
        UniqueConstraint("project_id", "number"),
        UniqueConstraint("model_version_id"),
    )
    id: Mapped[uuid.UUID] = _id()
    project_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("project.id", ondelete="CASCADE"))
    number: Mapped[int] = mapped_column(Integer)  # 1, 2… — v1, v2
    label: Mapped[str] = mapped_column(Text, default="")
    model_version_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("model_version.id", ondelete="CASCADE")
    )
    author: Mapped[str] = mapped_column(String(20))
    user_id: Mapped[uuid.UUID | None] = mapped_column(
        ForeignKey("app_user.id", ondelete="SET NULL")
    )
    author_label: Mapped[str] = mapped_column(String(200), default="")
    created_at: Mapped[datetime] = _created()


class Question(Base):
    """A project question (docs/database.md, «Вопросы и ответы»): who asked it and its definition —
    what the answer is put into and how it is given. The wording changes by revisions
    (question_revision), the answers too (answer_revision). intake.yaml is made from these rows:
    `position` is the place there; None — not written there (a code-built question, one removed
    from intake.yaml, or one known only by an answer to it)."""

    __tablename__ = "question"
    __table_args__ = (UniqueConstraint("project_id", "qid"),)
    id: Mapped[uuid.UUID] = _id()
    project_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("project.id", ondelete="CASCADE"))
    qid: Mapped[str] = mapped_column(String(100))  # q1, panel_input… — the id in YAML
    source: Mapped[str] = mapped_column(String(20))  # analyzer | studio | operator | code
    stage: Mapped[str | None] = mapped_column(String(20))
    target: Mapped[str | None] = mapped_column(Text)
    also: Mapped[list[Any]] = mapped_column(default=list)
    unit: Mapped[str | None] = mapped_column(String(20))
    # studio | client | installer
    audience: Mapped[str] = mapped_column(String(10), default="studio")
    kind: Mapped[str] = mapped_column(String(10), default="text")  # value | choice | text | groups
    options: Mapped[list[Any]] = mapped_column(default=list)
    option_labels: Mapped[dict[str, Any]] = mapped_column(default=dict)
    position: Mapped[int | None] = mapped_column(Integer)
    created_at: Mapped[datetime] = _created()


class QuestionRevision(Base):
    """The wording of a question from one model version on: text, assumption, severity and the
    YAML comment next to it (note). reason: new | edit | removed | restored | superseded (the
    answer did not close it: a new question follows, db/threads.follow_up). The author is a user
    (user_id), a client code (author_label), the analyzer, the operator or code."""

    __tablename__ = "question_revision"
    __table_args__ = (UniqueConstraint("question_id", "number"),)
    id: Mapped[uuid.UUID] = _id()
    question_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("question.id", ondelete="CASCADE"))
    number: Mapped[int] = mapped_column(Integer)  # 1, 2… in the question
    text: Mapped[str] = mapped_column(Text)
    assumption: Mapped[Any] = mapped_column(JSONB(none_as_null=True), nullable=True)
    severity: Mapped[str | None] = mapped_column(String(10))
    note: Mapped[str] = mapped_column(Text, default="")
    reason: Mapped[str] = mapped_column(String(20))
    author: Mapped[str] = mapped_column(String(20))  # analyzer | operator | user | code
    user_id: Mapped[uuid.UUID | None] = mapped_column(
        ForeignKey("app_user.id", ondelete="SET NULL")
    )
    author_label: Mapped[str] = mapped_column(String(200), default="")
    model_version_id: Mapped[uuid.UUID | None] = mapped_column(
        ForeignKey("model_version.id", ondelete="SET NULL")
    )
    created_at: Mapped[datetime] = _created()


class AnswerRevision(Base):
    """An answer to a question from one model version on: the value as in answers.yaml (None —
    the answer was removed) and its `log` entry as written. A text answer has a state: pending
    (waits for the studio), resolved, returned (with the studio comment)."""

    __tablename__ = "answer_revision"
    __table_args__ = (UniqueConstraint("question_id", "number"),)
    id: Mapped[uuid.UUID] = _id()
    question_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("question.id", ondelete="CASCADE"))
    number: Mapped[int] = mapped_column(Integer)
    value: Mapped[Any] = mapped_column(JSONB(none_as_null=True), nullable=True)
    state: Mapped[str | None] = mapped_column(String(10))  # pending | resolved | returned
    comment: Mapped[str | None] = mapped_column(Text)  # returned: what the studio asks
    log: Mapped[Any] = mapped_column(JSONB(none_as_null=True), nullable=True)
    author: Mapped[str] = mapped_column(String(20))
    user_id: Mapped[uuid.UUID | None] = mapped_column(
        ForeignKey("app_user.id", ondelete="SET NULL")
    )
    author_label: Mapped[str] = mapped_column(String(200), default="")
    model_version_id: Mapped[uuid.UUID | None] = mapped_column(
        ForeignKey("model_version.id", ondelete="SET NULL")
    )
    created_at: Mapped[datetime] = _created()


class QuestionThread(Base):
    """The discussion of a question (docs/question-threads.md, db/threads.py): messages of the one
    asked and of the studio; the studio accepts one of them as the answer. State: open → checking
    (accepted, the AI checks it) → resolved | superseded (not answered: a new question and thread
    with previous_thread_id) | open again; open → resolved (a form answer) or closed (by the
    studio). One open or checking thread per question.

    A note on a sheet (kind note, docs/notes-mode.md, db/notes.py) is a thread without a question,
    with an anchor on an element of the drawing (anchor_key, anchor_sheet, anchor_at), a number in
    the project and the side of its author (audience). Its states: open → checking → applied (the
    AI edit is in the model, the drawing not rebuilt yet) → resolved by the next build; or open
    again; open → closed."""

    __tablename__ = "question_thread"
    __table_args__ = (
        Index(
            "uq_question_thread_live",
            "question_id",
            unique=True,
            postgresql_where=text("state IN ('open', 'checking')"),
        ),
        Index("ix_question_thread_project", "project_id", "created_at"),
        Index(
            "uq_question_thread_note_number",
            "project_id",
            "number",
            unique=True,
            postgresql_where=text("number IS NOT NULL"),
        ),
        CheckConstraint(
            "(kind = 'note') = (question_id IS NULL AND anchor_key IS NOT NULL"
            " AND anchor_sheet IS NOT NULL AND anchor_at IS NOT NULL AND number IS NOT NULL"
            " AND audience IS NOT NULL)",
            name="question_thread_note_anchor",
        ),
        CheckConstraint("state <> 'applied' OR kind = 'note'", name="question_thread_applied_note"),
    )
    id: Mapped[uuid.UUID] = _id()
    project_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("project.id", ondelete="CASCADE"))
    question_id: Mapped[uuid.UUID | None] = mapped_column(
        ForeignKey("question.id", ondelete="CASCADE")
    )
    # The unresolved thread before this one in the chain
    previous_thread_id: Mapped[uuid.UUID | None] = mapped_column(
        ForeignKey("question_thread.id", ondelete="SET NULL")
    )
    # open | checking | resolved | superseded | closed; a note also applied
    state: Mapped[str] = mapped_column(String(12), default="open")
    accepted_message_id: Mapped[uuid.UUID | None] = mapped_column(
        ForeignKey(
            "thread_message.id",
            ondelete="SET NULL",
            use_alter=True,
            name="fk_question_thread_accepted_message",
        )
    )
    # The model version made by the accepted answer
    result_version_id: Mapped[uuid.UUID | None] = mapped_column(
        ForeignKey("model_version.id", ondelete="SET NULL")
    )
    created_at: Mapped[datetime] = _created()
    closed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    # question | note (migration 0024)
    kind: Mapped[str] = mapped_column(String(10), default="question", server_default="question")
    # A note: its number in the project (№1, №2… — the pin label) and the side of its author:
    # studio | client | installer (a question thread takes its audience from the question)
    number: Mapped[int | None] = mapped_column(Integer)
    audience: Mapped[str | None] = mapped_column(String(12))
    # point:<id> | wall:<room>.<wall>; the sheet (page stage) it was put on; where it was clicked,
    # mm of the model: {plan: [x, y]} or {wall: "<room>.<wall>", x, y}
    anchor_key: Mapped[str | None] = mapped_column(String(200))
    anchor_sheet: Mapped[str | None] = mapped_column(String(40))
    anchor_at: Mapped[dict[str, Any] | None] = mapped_column(JSONB(none_as_null=True))
    # The model version the note was left on
    model_version_id: Mapped[uuid.UUID | None] = mapped_column(
        ForeignKey("model_version.id", ondelete="SET NULL")
    )


class ThreadMessage(Base):
    """A message of a thread. author: user (user_id, or a client code by author_label), analyzer
    (its verdict, changes and reason in meta) or system (a failed check, a quote of the accepted
    answer). role — the author's project role when it was written ("" — not known)."""

    __tablename__ = "thread_message"
    __table_args__ = (Index("ix_thread_message_thread", "thread_id", "created_at"),)
    id: Mapped[uuid.UUID] = _id()
    thread_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("question_thread.id", ondelete="CASCADE")
    )
    author: Mapped[str] = mapped_column(String(10))  # user | analyzer | system
    user_id: Mapped[uuid.UUID | None] = mapped_column(
        ForeignKey("app_user.id", ondelete="SET NULL")
    )
    author_label: Mapped[str] = mapped_column(String(200), default="")
    role: Mapped[str] = mapped_column(String(20), default="")
    text: Mapped[str] = mapped_column(Text, default="")
    meta: Mapped[dict[str, Any]] = mapped_column(default=dict)
    created_at: Mapped[datetime] = _created()


class Build(Base):
    """A build_project run for a model version: report (report.json) and status."""

    __tablename__ = "build"
    id: Mapped[uuid.UUID] = _id()
    model_version_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("model_version.id", ondelete="CASCADE")
    )
    status: Mapped[str] = mapped_column(String(20))  # built | insufficient | failed
    report: Mapped[dict[str, Any]] = mapped_column()
    created_at: Mapped[datetime] = _created()
    files: Mapped[list[BuildFile]] = relationship(back_populates="build")


class BuildFile(Base):
    """Build file: dxf, epd, png, estimate, csv; the file itself is in object storage."""

    __tablename__ = "build_file"
    id: Mapped[uuid.UUID] = _id()
    build_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("build.id", ondelete="CASCADE"))
    kind: Mapped[str] = mapped_column(String(20))
    name: Mapped[str] = mapped_column(Text)  # path inside out/: project.dxf, estimate.csv…
    object_key: Mapped[str] = mapped_column(Text)
    build: Mapped[Build] = relationship(back_populates="files")


class PriceList(Base):
    """Price list: what currently lives in prices.yaml, the project's own or the studio's shared
    one (projects/prices.yaml)."""

    __tablename__ = "price_list"
    __table_args__ = (
        CheckConstraint(
            "(studio_id IS NULL) <> (project_id IS NULL)", name="price_list_studio_or_project"
        ),
    )
    id: Mapped[uuid.UUID] = _id()
    studio_id: Mapped[uuid.UUID | None] = mapped_column(
        ForeignKey("studio.id", ondelete="CASCADE"), unique=True
    )
    project_id: Mapped[uuid.UUID | None] = mapped_column(
        ForeignKey("project.id", ondelete="CASCADE"), unique=True
    )
    currency: Mapped[str] = mapped_column(String(8), default="грн")
    date: Mapped[str] = mapped_column(String(20), default="")
    note: Mapped[str] = mapped_column(Text, default="")
    items: Mapped[dict[str, Any]] = mapped_column(default=dict)
    board_kit: Mapped[list[Any]] = mapped_column(default=list)
    # prices.yaml as written, with its comments: the truth; the columns above are its parsed copy
    text: Mapped[str | None] = mapped_column(Text)
    # When the list was last written (decision 2026-11-28, shown in the admin); rows written
    # before the column have none
    updated_at: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True), default=now, onupdate=now
    )


class Usage(Base):
    """LLM usage: what is currently written to the project's usage.jsonl; the basis for billing."""

    __tablename__ = "usage"
    id: Mapped[uuid.UUID] = _id()
    project_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("project.id", ondelete="CASCADE"))
    round: Mapped[int] = mapped_column(Integer)
    backend: Mapped[str] = mapped_column(String(20))  # claude-code | api
    model: Mapped[str] = mapped_column(String(60), default="")
    input_tokens: Mapped[int] = mapped_column(Integer, default=0)
    output_tokens: Mapped[int] = mapped_column(Integer, default=0)
    cost_usd: Mapped[float] = mapped_column(Numeric(10, 4, asdecimal=False), default=0)
    created_at: Mapped[datetime] = _created()


# --- Installation by tasks (docs/work-tasks.md) -------------------------------------------


class WorkPlan(Base):
    """The work plan of a project: tasks made from the .epd work_plan draft of a build. State:
    draft → proposed → approved → closed; one plan that is not closed per project. The model
    version is the one the plan was made from and approved by."""

    __tablename__ = "work_plan"
    __table_args__ = (
        Index(
            "uq_work_plan_active",
            "project_id",
            unique=True,
            postgresql_where=text("state <> 'closed'"),
        ),
    )
    id: Mapped[uuid.UUID] = _id()
    project_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("project.id", ondelete="CASCADE"))
    model_version_id: Mapped[uuid.UUID | None] = mapped_column(
        ForeignKey("model_version.id", ondelete="SET NULL")
    )
    # Builds are pruned (project_store.KEEP_BUILDS): the plan outlives its build
    build_id: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("build.id", ondelete="SET NULL"))
    state: Mapped[str] = mapped_column(String(20), default="draft")
    currency: Mapped[str] = mapped_column(String(8), default="")
    created_by: Mapped[uuid.UUID | None] = mapped_column(
        ForeignKey("app_user.id", ondelete="SET NULL")
    )
    created_at: Mapped[datetime] = _created()
    approved_by: Mapped[uuid.UUID | None] = mapped_column(
        ForeignKey("app_user.id", ondelete="SET NULL")
    )
    approved_label: Mapped[str] = mapped_column(String(200), default="")  # a code has no user
    approved_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    # The studio approved for the client: how the client confirmed (phone | telegram | other)
    approved_on_behalf: Mapped[str | None] = mapped_column(String(10))
    approved_note: Mapped[str] = mapped_column(Text, default="")
    closed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    tasks: Mapped[list[WorkTask]] = relationship(
        back_populates="plan", order_by="WorkTask.position", cascade="all, delete-orphan"
    )


class WorkTask(Base):
    """A task card: a stage of the draft (key electrical.cable) or the studio's own (key None).
    Status: proposed | todo | in_progress | review | returned | accepted. Sums are not stored:
    the code counts them from the lines (db/work.py)."""

    __tablename__ = "work_task"
    __table_args__ = (Index("ix_work_task_plan", "plan_id", "position"),)
    id: Mapped[uuid.UUID] = _id()
    plan_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("work_plan.id", ondelete="CASCADE"))
    key: Mapped[str | None] = mapped_column(String(60))
    domain: Mapped[str] = mapped_column(String(20))  # electrical | plumbing | other
    position: Mapped[int] = mapped_column(Integer)
    title: Mapped[str] = mapped_column(String(200))
    description: Mapped[str] = mapped_column(Text, default="")
    status: Mapped[str] = mapped_column(String(20), default="proposed")
    extra: Mapped[bool] = mapped_column(Boolean, default=False)  # outside the approved plan
    photo: Mapped[str] = mapped_column(String(10), default="optional")  # required | optional | none
    result: Mapped[list[Any]] = mapped_column(default=list)  # acceptance criterion, lines
    checked: Mapped[list[Any]] = mapped_column(default=list)  # ticked result items, indexes
    after: Mapped[list[Any]] = mapped_column(default=list)  # task keys or ids
    assignee_id: Mapped[uuid.UUID | None] = mapped_column(
        ForeignKey("app_user.id", ondelete="SET NULL")
    )
    materials_included: Mapped[bool] = mapped_column(Boolean, default=True)
    created_at: Mapped[datetime] = _created()
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=now, onupdate=now)
    plan: Mapped[WorkPlan] = relationship(back_populates="tasks")
    lines: Mapped[list[WorkLine]] = relationship(
        order_by="WorkLine.position", cascade="all, delete-orphan"
    )
    photos: Mapped[list[WorkPhoto]] = relationship(
        order_by="WorkPhoto.created_at", cascade="all, delete-orphan"
    )
    comments: Mapped[list[WorkComment]] = relationship(
        order_by="WorkComment.created_at", cascade="all, delete-orphan"
    )
    payments: Mapped[list[WorkPayment]] = relationship(
        order_by="WorkPayment.created_at", cascade="all, delete-orphan"
    )


class WorkLine(Base):
    """A task line: an estimate item (key as in the estimate) or the studio's own. price None —
    no price in the list; fact_qty None — as planned."""

    __tablename__ = "work_line"
    __table_args__ = (Index("ix_work_line_task", "task_id", "position"),)
    id: Mapped[uuid.UUID] = _id()
    task_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("work_task.id", ondelete="CASCADE"))
    position: Mapped[int] = mapped_column(Integer)
    key: Mapped[str] = mapped_column(String(80), default="")
    kind: Mapped[str] = mapped_column(String(10))  # work | material
    title: Mapped[str] = mapped_column(Text)
    unit: Mapped[str] = mapped_column(String(20), default="")
    plan_qty: Mapped[float] = mapped_column(Float)
    fact_qty: Mapped[float | None] = mapped_column(Float)
    # to the cent (decision 2026-11-28): numeric, not float; rounded on write (work.money_field)
    price: Mapped[float | None] = mapped_column(Numeric(12, 2, asdecimal=False))


class WorkPhoto(Base):
    """A photo or a PDF of a task; the file is in object storage (objects.work_photo_key)."""

    __tablename__ = "work_photo"
    __table_args__ = (Index("ix_work_photo_task", "task_id", "created_at"),)
    id: Mapped[uuid.UUID] = _id()
    task_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("work_task.id", ondelete="CASCADE"))
    object_key: Mapped[str] = mapped_column(Text)
    file_name: Mapped[str] = mapped_column(Text, default="")
    content_type: Mapped[str] = mapped_column(String(100))
    size: Mapped[int] = mapped_column(Integer, default=0)
    caption: Mapped[str] = mapped_column(Text, default="")
    target: Mapped[str | None] = mapped_column(String(100))  # drawing object type:id, later
    user_id: Mapped[uuid.UUID | None] = mapped_column(
        ForeignKey("app_user.id", ondelete="SET NULL")
    )
    author_label: Mapped[str] = mapped_column(String(200), default="")
    created_at: Mapped[datetime] = _created()


class WorkComment(Base):
    """The task feed: a comment, a return with its reason or a status change (status — the new
    status of return and status entries)."""

    __tablename__ = "work_comment"
    __table_args__ = (Index("ix_work_comment_task", "task_id", "created_at"),)
    id: Mapped[uuid.UUID] = _id()
    task_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("work_task.id", ondelete="CASCADE"))
    user_id: Mapped[uuid.UUID | None] = mapped_column(
        ForeignKey("app_user.id", ondelete="SET NULL")
    )
    author_label: Mapped[str] = mapped_column(String(200), default="")  # a code: its label
    kind: Mapped[str] = mapped_column(String(10), default="comment")  # comment | return | status
    status: Mapped[str | None] = mapped_column(String(20))
    # The studio acted for the client: how the client confirmed (phone | telegram | other)
    on_behalf: Mapped[str | None] = mapped_column(String(10))
    on_behalf_note: Mapped[str] = mapped_column(Text, default="")
    text: Mapped[str] = mapped_column(Text, default="")
    created_at: Mapped[datetime] = _created()


class WorkPayment(Base):
    """A payment for a task; an advance is a payment before acceptance."""

    __tablename__ = "work_payment"
    __table_args__ = (Index("ix_work_payment_task", "task_id", "created_at"),)
    id: Mapped[uuid.UUID] = _id()
    task_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("work_task.id", ondelete="CASCADE"))
    amount: Mapped[float] = mapped_column(Numeric(12, 2, asdecimal=False))
    paid_on: Mapped[date] = mapped_column(Date)
    note: Mapped[str] = mapped_column(Text, default="")
    recorded_by: Mapped[uuid.UUID | None] = mapped_column(
        ForeignKey("app_user.id", ondelete="SET NULL")
    )
    created_at: Mapped[datetime] = _created()


# --- Product feedback (decision 2026-11-12, db/feedback.py) --------------------------------


class Feedback(Base):
    """A viewer user's feedback about the service itself (a bug, an idea, other), read by the
    platform superuser in the admin. Not about a work task. The author is a user or an access
    code (author_label keeps the name or the code's label when the row is gone); photos are in
    object storage (objects.feedback_photo_key), their list is in `photos`."""

    __tablename__ = "feedback"
    __table_args__ = (
        Index("ix_feedback_status", "status", "created_at"),
        Index("ix_feedback_user", "user_id", "created_at"),
        Index("ix_feedback_code", "access_code_id", "created_at"),
    )
    id: Mapped[uuid.UUID] = _id()
    created_at: Mapped[datetime] = _created()
    user_id: Mapped[uuid.UUID | None] = mapped_column(
        ForeignKey("app_user.id", ondelete="SET NULL")
    )
    access_code_id: Mapped[uuid.UUID | None] = mapped_column(
        ForeignKey("access_code.id", ondelete="SET NULL")
    )
    author_label: Mapped[str] = mapped_column(String(200), default="")
    project_id: Mapped[uuid.UUID | None] = mapped_column(
        ForeignKey("project.id", ondelete="SET NULL")
    )
    kind: Mapped[str] = mapped_column(String(10))  # bug | idea | other
    text: Mapped[str] = mapped_column(Text)
    # Where it was written: sheet, page path, app version, viewport, user agent (trimmed)
    context: Mapped[dict[str, Any]] = mapped_column(default=dict)
    status: Mapped[str] = mapped_column(String(10), default="new")  # new | seen | done
    admin_note: Mapped[str | None] = mapped_column(Text)
    # [{id, key, content_type, size, file_name}]
    photos: Mapped[list[Any]] = mapped_column(default=list)
