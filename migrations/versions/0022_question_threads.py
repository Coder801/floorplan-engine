"""question threads

Revision ID: 0022
Revises: 0021
Create Date: 2026-11-28

Decision 2026-11-28 (docs/question-threads.md, step 1; docs/database.md, «Вопросы и ответы»): a
question is discussed in a thread (question_thread) of messages (thread_message); the studio
accepts a message as the answer. One open or checking thread per question. The threads are filled
from the answers already there (threads.backfill): a text answer — a thread with a message of its
author, the `returned` comment — a second message of the studio, `resolved` — the thread resolved;
a form answer — a resolved thread without messages; a question without answers — an open thread.
intake.yaml and answers.yaml made from the tables do not change.

The backfill is frozen here (2026-11-28, when migration 0024 gave question_thread more
columns): the same rules as threads.backfill of that day, on the tables as 0022 makes them, with
SQL instead of the models — a database still before 0022 is upgraded the same way whatever the
models say later. Only the role of an author is asked of the code (threads.role_of, the access
tables), as then.
"""

from __future__ import annotations

import uuid
from collections.abc import Sequence
from datetime import datetime, timedelta
from typing import Any

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql
from sqlalchemy.orm import Session, load_only

from floorplan_engine.service.db import threads
from floorplan_engine.service.db.models import Project

revision: str = "0022"
down_revision: str | None = "0021"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.create_table(
        "question_thread",
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("project_id", sa.Uuid(), nullable=False),
        sa.Column("question_id", sa.Uuid(), nullable=True),
        sa.Column("previous_thread_id", sa.Uuid(), nullable=True),
        sa.Column("state", sa.String(length=12), nullable=False),
        sa.Column("accepted_message_id", sa.Uuid(), nullable=True),
        sa.Column("result_version_id", sa.Uuid(), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("closed_at", sa.DateTime(timezone=True), nullable=True),
        sa.ForeignKeyConstraint(["project_id"], ["project.id"], ondelete="CASCADE"),
        sa.ForeignKeyConstraint(["question_id"], ["question.id"], ondelete="CASCADE"),
        sa.ForeignKeyConstraint(
            ["previous_thread_id"], ["question_thread.id"], ondelete="SET NULL"
        ),
        sa.ForeignKeyConstraint(["result_version_id"], ["model_version.id"], ondelete="SET NULL"),
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_index(
        "uq_question_thread_live",
        "question_thread",
        ["question_id"],
        unique=True,
        postgresql_where=sa.text("state IN ('open', 'checking')"),
    )
    op.create_index("ix_question_thread_project", "question_thread", ["project_id", "created_at"])
    op.create_table(
        "thread_message",
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("thread_id", sa.Uuid(), nullable=False),
        sa.Column("author", sa.String(length=10), nullable=False),
        sa.Column("user_id", sa.Uuid(), nullable=True),
        sa.Column("author_label", sa.String(length=200), nullable=False),
        sa.Column("role", sa.String(length=20), nullable=False),
        sa.Column("text", sa.Text(), nullable=False),
        sa.Column("meta", postgresql.JSONB(astext_type=sa.Text()), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.ForeignKeyConstraint(["thread_id"], ["question_thread.id"], ondelete="CASCADE"),
        sa.ForeignKeyConstraint(["user_id"], ["app_user.id"], ondelete="SET NULL"),
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_index("ix_thread_message_thread", "thread_message", ["thread_id", "created_at"])
    op.create_foreign_key(
        "fk_question_thread_accepted_message",
        "question_thread",
        "thread_message",
        ["accepted_message_id"],
        ["id"],
        ondelete="SET NULL",
    )
    session = Session(bind=op.get_bind())
    _backfill(session)
    session.flush()
    session.close()


# --- The backfill of 0022, frozen (threads.backfill and _apply as of 2026-11-28) -----------

_QUESTION = sa.table(
    "question", sa.column("id"), sa.column("project_id"), sa.column("qid"), sa.column("created_at")
)
_WORDING = sa.table("question_revision", sa.column("question_id"), sa.column("created_at"))
_ANSWER = sa.table(
    "answer_revision",
    sa.column("question_id"),
    sa.column("number"),
    sa.column("value", postgresql.JSONB()),
    sa.column("author"),
    sa.column("user_id"),
    sa.column("author_label"),
    sa.column("created_at"),
)
_THREAD = sa.table(
    "question_thread",
    sa.column("id"),
    sa.column("project_id"),
    sa.column("question_id"),
    sa.column("state"),
    sa.column("created_at"),
    sa.column("closed_at"),
)
_MESSAGE = sa.table(
    "thread_message",
    sa.column("id"),
    sa.column("thread_id"),
    sa.column("author"),
    sa.column("user_id"),
    sa.column("author_label"),
    sa.column("role"),
    sa.column("text"),
    sa.column("meta", postgresql.JSONB()),
    sa.column("created_at"),
)
_MESSAGE_AUTHOR = {"analyzer": "analyzer", "code": "system"}


def _said(value: Any, key: str) -> str | None:
    if isinstance(value, dict) and "text" in value and value.get(key):
        return str(value[key])
    return None


def _backfill(session: Session) -> int:
    """A thread for each question, from its answers in order: a text answer — a message of its
    author, `returned` — a message of the studio, `resolved` — the thread resolved; a form answer
    — resolved without messages; a removed one — open again; no answer — open."""
    conn = session.connection()
    rows = conn.execute(
        sa.select(_QUESTION.c.id, _QUESTION.c.project_id, _QUESTION.c.created_at).order_by(
            _QUESTION.c.project_id, _QUESTION.c.qid
        )
    ).all()
    projects: dict[uuid.UUID, Project | None] = {}
    for qid, project_id, created in rows:
        if project_id not in projects:
            # Only what the role asks for: the model has columns of later migrations
            needed = load_only(Project.id, Project.studio_id, raiseload=True)
            projects[project_id] = session.get(Project, project_id, options=[needed])
        project = projects[project_id]
        answers = conn.execute(
            sa.select(_ANSWER).where(_ANSWER.c.question_id == qid).order_by(_ANSWER.c.number)
        ).all()
        first = conn.scalar(
            sa.select(sa.func.min(_WORDING.c.created_at)).where(_WORDING.c.question_id == qid)
        )
        times = [t for t in (first, answers[0].created_at if answers else None) if t is not None]
        tid = uuid.uuid4()
        state, closed = "open", None
        said: list[dict[str, Any]] = []
        before: Any = None
        for r in answers if project is not None else []:
            value, at = r.value, r.created_at
            if value is None:
                if state == "resolved":
                    state, closed = "open", None
            elif not (isinstance(value, dict) and "text" in value):
                if state == "open":
                    state, closed = "resolved", at
            else:
                kind = _MESSAGE_AUTHOR.get(r.author, "user")
                role = (
                    threads.role_of(session, project, r.user_id, r.author_label)
                    if project is not None
                    else ""
                )
                writer = (kind, r.user_id, r.author_label, role if kind == "user" else "")
                if _said(value, "text") != _said(before, "text"):
                    said.append(_message(tid, writer, str(value["text"]), at))
                comment = _said(value, "returned")
                if comment is not None and comment != _said(before, "returned"):
                    said.append(_message(tid, writer, comment, at + timedelta(microseconds=1)))
                if value.get("resolved") and state == "open":
                    state, closed = "resolved", at
            before = value
        conn.execute(
            sa.insert(_THREAD).values(
                id=tid,
                project_id=project_id,
                question_id=qid,
                state=state,
                created_at=min(times) if times else created,
                closed_at=closed,
            )
        )
        if said:
            conn.execute(sa.insert(_MESSAGE), said)
    return len(rows)


def _message(
    thread_id: uuid.UUID, writer: tuple[str, Any, str, str], text: str, at: datetime
) -> dict[str, Any]:
    kind, user_id, label, role = writer
    return {
        "id": uuid.uuid4(),
        "thread_id": thread_id,
        "author": kind,
        "user_id": user_id,
        "author_label": label,
        "role": role,
        "text": text,
        "meta": {},
        "created_at": at,
    }


def downgrade() -> None:
    # The threads and their messages are lost; the answers stay in answer_revision. A follow-up
    # question (threads.follow_up) stays a question, its predecessor keeps reason `superseded`
    op.drop_constraint("fk_question_thread_accepted_message", "question_thread", type_="foreignkey")
    op.drop_index("ix_thread_message_thread", table_name="thread_message")
    op.drop_table("thread_message")
    op.drop_index("ix_question_thread_project", table_name="question_thread")
    op.drop_index("uq_question_thread_live", table_name="question_thread")
    op.drop_table("question_thread")
