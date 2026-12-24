"""The project's chat as the platform superuser sees it (docs/assistant-conversation.md): every
general thread with every message, the client's talk with the assistant included. A message the
studio does not see is marked `hidden`; the studio's own views drop such messages
(threads.studio_messages)."""

from __future__ import annotations

from typing import Any

from sqlalchemy import select
from sqlalchemy.orm import Session

from floorplan_engine.service.db import threads as th
from floorplan_engine.service.db.access import aware
from floorplan_engine.service.db.models import Project, QuestionThread, ThreadMessage
from floorplan_engine.service.db.notes import GENERAL

# Meta keys of the chat assistant (service/assistant_chat.py): the layer of db/ cannot import it
_FORWARD, _FORWARDED_FROM, _REQUEST = "forward", "forwarded_from", "request"


def _kind(meta: dict[str, Any]) -> dict[str, Any]:
    """What the message is in the talk: a question sent to the studio, an assistant's offer to
    send one (its status: sent | dismissed | none yet), a change request (its status), or a plain
    message."""
    if _FORWARDED_FROM in meta:
        return {"kind": "forwarded"}
    request = meta.get(_REQUEST)
    if isinstance(request, dict):
        return {"kind": "request", "status": request.get("status")}
    offer = meta.get(_FORWARD)
    if isinstance(offer, dict):
        return {"kind": "offer", "status": offer.get("status"), "offer": offer.get("text", "")}
    return {"kind": "message"}


def _message(m: ThreadMessage) -> dict[str, Any]:
    return {
        "id": str(m.id),
        "author": m.author,  # user | analyzer | system
        "label": m.author_label,
        "role": m.role,
        "text": m.text,
        "created": aware(m.created_at).isoformat(),
        "hidden": th.hidden(m),
        **_kind(m.meta or {}),
    }


def project_chat(session: Session, project: Project) -> list[dict[str, Any]]:
    """The project's general threads, the newest first, each with its messages oldest first."""
    threads = session.scalars(
        select(QuestionThread)
        .where(QuestionThread.project_id == project.id, QuestionThread.kind == GENERAL)
        .order_by(QuestionThread.created_at.desc(), QuestionThread.id.desc())
    )
    return [
        {
            "id": str(t.id),
            "audience": t.audience,
            "state": t.state,
            "created": aware(t.created_at).isoformat(),
            "messages": [_message(m) for m in th.messages(session, t)],
        }
        for t in threads
    ]
