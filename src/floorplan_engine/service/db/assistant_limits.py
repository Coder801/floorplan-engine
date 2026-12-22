"""Spend limits of the chat assistant (docs/assistant-chat.md, «Лимиты расхода»): checked before a
call, so one call over the limit is possible. Money is the sum of usage.cost_usd of the
assistant's calls; the edit by the AI after «Принять» and the analysis of sources are the studio's
work and do not count here. Days and months are UTC.

Defaults are those of the free plan; the admin sets another sum for a project or a studio
(project.assistant_usd, studio.assistant_usd) and switches the assistant off for a project
(project.assistant_on, on by default since 2026-12-22). With studio.plan (docs/free-plan.md)
the defaults will depend on it.
"""

from __future__ import annotations

from datetime import datetime
from typing import Any, Literal

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from floorplan_engine.service.db.models import (
    Project,
    QuestionThread,
    Studio,
    ThreadMessage,
    Usage,
)
from floorplan_engine.service.db.models.base import now

KIND = "assistant"  # usage.kind of the assistant's calls
PERSON_DAY = 30  # answers to one person (an account or an access code) per day
PROJECT_MONTH_USD = 1.0
STUDIO_MONTH_USD = 5.0
PLATFORM_DAY_USD = 20.0  # the whole server; SHTROBA_ASSISTANT_DAILY_USD

Limit = Literal["off", "platform", "studio", "project", "person"]
DAILY: tuple[Limit, ...] = ("platform", "person")  # the limits that are over tomorrow


def day_start() -> datetime:
    return now().replace(hour=0, minute=0, second=0, microsecond=0)


def month_start() -> datetime:
    return day_start().replace(day=1)


def spent(
    session: Session,
    since: datetime,
    project: Project | None = None,
    studio: Studio | None = None,
) -> float:
    """The assistant's spend since a moment, $: of a project, of a studio or of the platform."""
    query = select(func.sum(Usage.cost_usd)).where(Usage.kind == KIND, Usage.created_at >= since)
    if project is not None:
        query = query.where(Usage.project_id == project.id)
    if studio is not None:
        query = query.join(Project, Project.id == Usage.project_id).where(
            Project.studio_id == studio.id
        )
    return float(session.scalar(query) or 0.0)


def answers_today(session: Session, thread: QuestionThread) -> int:
    """The assistant's answers today to the author of a general thread, in all their threads;
    «лимит исчерпан» and an answer by the code (`by`: no call) are not ones."""
    author = (
        QuestionThread.author_user_id == thread.author_user_id
        if thread.author_user_id is not None
        else QuestionThread.author_code_id == thread.author_code_id
    )
    return int(
        session.scalar(
            select(func.count())
            .select_from(ThreadMessage)
            .join(QuestionThread, QuestionThread.id == ThreadMessage.thread_id)
            .where(
                author,
                ThreadMessage.author == "analyzer",
                ThreadMessage.created_at >= day_start(),
                ThreadMessage.meta.has_key("reply_to"),
                ~ThreadMessage.meta.has_key("limit"),
                ~ThreadMessage.meta.has_key("by"),
            )
        )
        or 0
    )


def project_limit(project: Project) -> float:
    return PROJECT_MONTH_USD if project.assistant_usd is None else project.assistant_usd


def studio_limit(studio: Studio) -> float:
    return STUDIO_MONTH_USD if studio.assistant_usd is None else studio.assistant_usd


def month_over(session: Session, project: Project) -> Literal["studio", "project"] | None:
    """The limit of the month that is used up: of the whole studio or of the project."""
    if spent(session, month_start(), studio=project.studio) >= studio_limit(project.studio):
        return "studio"
    if spent(session, month_start(), project=project) >= project_limit(project):
        return "project"
    return None


def reached(
    session: Session, project: Project, thread: QuestionThread, daily_usd: float
) -> Limit | None:
    """The limit that does not let the assistant answer in the thread now; None — it may."""
    if not project.assistant_on:
        return "off"
    if spent(session, day_start()) >= daily_usd:
        return "platform"
    over = month_over(session, project)
    if over is not None:
        return over
    if answers_today(session, thread) >= PERSON_DAY:
        return "person"
    return None


def project_view(session: Session, project: Project) -> dict[str, Any]:
    """The assistant of a project for the admin and the studio: limit_usd — the sum set by the
    admin (None — the default), month_usd — spent this month, over — the limit of the month that
    is used up (studio | project)."""
    return {
        "on": project.assistant_on,
        "limit_usd": project.assistant_usd,
        "default_usd": PROJECT_MONTH_USD,
        "month_usd": spent(session, month_start(), project=project),
        "over": month_over(session, project),
    }


def studio_view(session: Session, studio: Studio) -> dict[str, Any]:
    return {
        "limit_usd": studio.assistant_usd,
        "default_usd": STUDIO_MONTH_USD,
        "month_usd": spent(session, month_start(), studio=studio),
    }
