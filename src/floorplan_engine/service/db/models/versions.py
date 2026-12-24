"""Model versions and named revisions, questions and their revisions, question threads and
notes on sheets, builds, price lists and LLM usage."""

from __future__ import annotations

import uuid
from datetime import datetime
from typing import Any

from sqlalchemy import (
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
from sqlalchemy import true as sql_true
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import Mapped, mapped_column, relationship

from floorplan_engine.service.db.models.base import Base, _created, _id, now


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
    """A named point of the project (db/revisions.py): v1, v2… in the viewer's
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
    # The element of the drawing it is about: point:<id> | wall:<room>.<wall> (migration 0027)
    object: Mapped[str | None] = mapped_column(String(200))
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
    again; open → closed.

    A general thread (kind general) is a message to the studio with neither a
    question nor an anchor: the side of its author (audience) and who opened it (author_user_id or
    author_code_id: one live general thread per person and project). Its states are a note's.
    """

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
        CheckConstraint(
            "state <> 'applied' OR kind IN ('note', 'general')", name="question_thread_applied_note"
        ),
        CheckConstraint(
            "kind <> 'general' OR (question_id IS NULL AND anchor_key IS NULL AND number IS NULL"
            " AND audience IS NOT NULL)",
            name="question_thread_general",
        ),
        # One live general thread per person in a project: a user, or an access code
        Index(
            "uq_question_thread_general_user",
            "project_id",
            "author_user_id",
            unique=True,
            postgresql_where=text(
                "kind = 'general' AND state IN ('open', 'checking') AND author_user_id IS NOT NULL"
            ),
        ),
        Index(
            "uq_question_thread_general_code",
            "project_id",
            "author_code_id",
            unique=True,
            postgresql_where=text(
                "kind = 'general' AND state IN ('open', 'checking') AND author_code_id IS NOT NULL"
            ),
        ),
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
    # question | note (migration 0024) | general (0027)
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
    # A general thread (kind general, migration 0027): who opened it — a user or an access code;
    # they continue it while it is live
    author_user_id: Mapped[uuid.UUID | None] = mapped_column(
        ForeignKey("app_user.id", ondelete="SET NULL")
    )
    author_code_id: Mapped[uuid.UUID | None] = mapped_column(
        ForeignKey("access_code.id", ondelete="SET NULL")
    )


class ThreadMessage(Base):
    """A message of a thread. author: user (user_id, or a client code by author_label), analyzer
    (its verdict, changes and reason in meta) or system (a failed check, a quote of the accepted
    answer). role — the author's project role when it was written ("" — not known).
    studio_visible — the studio sees it (migration 0036): false — the client's talk with the chat
    assistant, until the client sends a question or confirms a request."""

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
    studio_visible: Mapped[bool] = mapped_column(Boolean, default=True, server_default=sql_true())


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
    # When the list was last written (shown in the admin); rows written
    # before the column have none
    updated_at: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True), default=now, onupdate=now
    )


class Usage(Base):
    """LLM usage, a row per call: the basis for billing and for the spend limits of the chat
    assistant (db/assistant_limits.py). kind — what the call was for: analyze | check |
    assistant; thread, person or access code — whose message it answered."""

    __tablename__ = "usage"
    __table_args__ = (
        Index("ix_usage_kind_created", "kind", "created_at"),
        Index("ix_usage_project_created", "project_id", "created_at"),
    )
    id: Mapped[uuid.UUID] = _id()
    project_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("project.id", ondelete="CASCADE"))
    round: Mapped[int] = mapped_column(Integer)
    kind: Mapped[str] = mapped_column(String(20))  # analyze | check | assistant
    thread_id: Mapped[uuid.UUID | None] = mapped_column(
        ForeignKey("question_thread.id", ondelete="SET NULL")
    )
    user_id: Mapped[uuid.UUID | None] = mapped_column(
        ForeignKey("app_user.id", ondelete="SET NULL")
    )
    access_code_id: Mapped[uuid.UUID | None] = mapped_column(
        ForeignKey("access_code.id", ondelete="SET NULL")
    )
    backend: Mapped[str] = mapped_column(String(20))  # claude-code | api
    model: Mapped[str] = mapped_column(String(60), default="")
    input_tokens: Mapped[int] = mapped_column(Integer, default=0)
    output_tokens: Mapped[int] = mapped_column(Integer, default=0)
    # Six digits: a call of a small model costs less than a hundredth of a cent
    cost_usd: Mapped[float] = mapped_column(Numeric(12, 6, asdecimal=False), default=0)
    created_at: Mapped[datetime] = _created()
