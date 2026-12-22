"""The client's setup chat as it was (decision 2026-12-22, docs/service-api.md, POST /wizard): the
conversation of the first visit (web/src/widgets/SetupChat), already rendered by the viewer as
text in the client's language, is kept on the project (project.setup_talk) so the chat history
starts with it. It is not a chat message: no thread, no assistant run, no notice.

A new save replaces the stored talk; every line gets the same `at` — the server time of the save.
"""

from __future__ import annotations

from datetime import datetime
from typing import Any, Literal, TypedDict

from sqlalchemy.orm import Session

from floorplan_engine.service.db.models import Project
from floorplan_engine.service.db.models.base import now

WHO = ("assistant", "client")
MAX_LINES = 300
MAX_TEXT = 2000  # characters of one line, as a chat message (docs/assistant-chat.md)


class TalkLine(TypedDict):
    who: Literal["assistant", "client"]
    text: str


class TalkError(ValueError):
    """The talk of a request is broken: the message (Russian) names the field."""


def parse_talk(raw: Any, field: str = "talk") -> list[TalkLine]:
    """Lines of the talk from a request body: [{who: assistant | client, text}], at most
    MAX_LINES, a text not empty and at most MAX_TEXT characters; else TalkError."""
    if not isinstance(raw, list):
        raise TalkError(f"{field}: нужен список реплик [{{who, text}}]")
    if len(raw) > MAX_LINES:
        raise TalkError(f"{field}: не больше {MAX_LINES} реплик, а не {len(raw)}")
    lines: list[TalkLine] = []
    for i, item in enumerate(raw):
        at = f"{field}[{i}]"
        if not isinstance(item, dict):
            raise TalkError(f"{at}: нужен объект {{who, text}}")
        who, text = item.get("who"), item.get("text")
        if who == "assistant":
            speaker: Literal["assistant", "client"] = "assistant"
        elif who == "client":
            speaker = "client"
        else:
            raise TalkError(f"{at}.who: assistant или client, а не {who!r}")
        if not isinstance(text, str) or not text.strip():
            raise TalkError(f"{at}.text: нужен непустой текст")
        if len(text) > MAX_TEXT:
            raise TalkError(f"{at}.text: не длиннее {MAX_TEXT} символов, а не {len(text)}")
        lines.append({"who": speaker, "text": text})
    return lines


def set_setup_talk(
    session: Session, project: Project, lines: list[TalkLine], at: datetime | None = None
) -> list[dict[str, str]]:
    """Replace the project's setup talk; every line is stamped with `at` (now by default). Lines
    are checked as parse_talk does. Does not commit. Returns what is stored."""
    checked = parse_talk(lines)
    stamp = (at or now()).isoformat()
    stored = [{"who": line["who"], "text": line["text"], "at": stamp} for line in checked]
    project.setup_talk = stored
    session.flush()
    return stored


def setup_talk(project: Project) -> list[dict[str, str]] | None:
    """The stored talk for the viewer (None — none was kept)."""
    talk = project.setup_talk
    return list(talk) if isinstance(talk, list) else None
