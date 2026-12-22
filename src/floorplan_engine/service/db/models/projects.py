"""Projects and access to one project: members, invites, access codes, support grants, the
audit log; project sources and their cached digests."""

from __future__ import annotations

import uuid
from datetime import datetime
from typing import TYPE_CHECKING, Any

from sqlalchemy import (
    Boolean,
    CheckConstraint,
    DateTime,
    Float,
    ForeignKey,
    Index,
    Integer,
    Numeric,
    String,
    Text,
    UniqueConstraint,
    text,
)
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import Mapped, mapped_column, relationship

from floorplan_engine.service.db.models.base import Base, _created, _id, now

if TYPE_CHECKING:
    from floorplan_engine.service.db.models.accounts import Studio


class Project(Base):
    __tablename__ = "project"
    # The name (slug) is unique inside a studio: two studios may each have their own kv42
    __table_args__ = (
        UniqueConstraint("studio_id", "slug", name="uq_project_studio_slug"),
        CheckConstraint(
            "intake_status IN ('queued', 'in_progress', 'ready', 'needs_input')",
            name="project_intake_status",
        ),
        Index(
            "ix_project_intake_queue",
            "intake_since",
            postgresql_where=text("intake_status IN ('queued', 'in_progress', 'needs_input')"),
        ),
    )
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
    # The chat assistant (db/assistant_limits.py): answers the client by itself — on by default
    # (decision 2026-12-22; off until then), the admin switches it off; its spend per month, $
    # (None — the default)
    assistant_on: Mapped[bool] = mapped_column(Boolean, default=True, server_default=text("true"))
    assistant_usd: Mapped[float | None] = mapped_column(Numeric(10, 2, asdecimal=False))
    # The client's setup chat of the first visit (decision 2026-12-22, db/setup_talk.py):
    # [{who: assistant | client, text, at}], as the viewer rendered it; None — none was kept.
    # Loaded on first use: the project lists do not need it
    setup_talk: Mapped[list[dict[str, Any]] | None] = mapped_column(
        JSONB(none_as_null=True), nullable=True, deferred=True
    )
    # The operator's queue for a project uploaded in «Мой ремонт» (decision 2026-12-05,
    # db/intake_queue.py): queued → in_progress → ready | needs_input. None — the project is not
    # in the intake flow (studio projects, everything made before): it behaves as always,
    # in the flow. Loaded on first use (deferred, one group): migration 0022 reads projects
    # through this model on a schema without these columns
    intake_status: Mapped[str | None] = mapped_column(
        String(20), deferred=True, deferred_group="intake"
    )
    intake_reason: Mapped[str | None] = mapped_column(  # why needs_input
        Text, deferred=True, deferred_group="intake"
    )
    intake_since: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True), deferred=True, deferred_group="intake"
    )
    # Uploaded without an account (decision 2026-12-17, db/guest_upload.py): where the letters
    # about the project go, and their language. Not verified: it opens nothing
    contact_email: Mapped[str | None] = mapped_column(
        String(320), deferred=True, deferred_group="intake"
    )
    contact_lang: Mapped[str | None] = mapped_column(
        String(5), deferred=True, deferred_group="intake"
    )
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
