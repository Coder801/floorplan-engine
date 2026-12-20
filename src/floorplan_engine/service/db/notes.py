"""Notes on sheets (docs/notes-mode.md; migration 0024): a pin on an element of the drawing with a
thread of messages, as comments in Figma. A note is a question thread without a question
(question_thread.kind = note) with an anchor — anchor_key (point:<id> or wall:<room>.<wall>),
anchor_sheet (the page stage it was put on), anchor_at (where it was clicked, mm of the model) —
its number in the project and the side of its author (audience: studio | client | installer).

- Anyone with the `note` right puts a pin (create); the anchor must be an element of the latest
  build's .epd (epd_anchors, check_anchor): the ids of points come from the YAML and of walls from
  room.yaml, so they hold from build to build and over wiring variants.
- The studio accepts a message (threads.accept: open → checking); the AI edit (answer_check) puts
  the change into a new model version without a build (apply: checking → applied) or asks the
  author (ask: checking → open with an analyzer message). The drawing is redrawn by one build for
  all of them: any build that came out (`built`) of a version not older than a note's edit
  resolves it (resolve_applied, from project_store.build); a redraw that did not come out leaves
  them applied with a system message (redraw_failed).
- No `superseded` chain: there is no question to ask anew, the same thread goes on.
- intake.yaml, answers.yaml, push and pull do not know notes; the folder viewer has none.

A general thread (kind general, decision 2026-12-15; migration 0027) is a message to the studio
with neither a question nor an anchor: anyone with the `note` right writes one (write_general).
One live (open, checking) general thread per person and project — the user, or the access code
of a code session — which they continue; a new one starts once it is closed, resolved or applied.
Its side, states, accept and the AI edit are a note's (is_free: the threads without a question),
without an anchor: what to change and where comes from the text alone.

Functions take an open Session and do not commit, as repositories.py.
"""

from __future__ import annotations

import json
import math
import uuid
import zipfile
from collections.abc import Iterable
from dataclasses import dataclass, field
from io import BytesIO
from typing import Any

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from floorplan_engine.model.intake import ANCHOR_KINDS, ELEMENT_KEY_MAX
from floorplan_engine.service.db import access as acc
from floorplan_engine.service.db import threads as th
from floorplan_engine.service.db.models import ModelVersion, Project, QuestionThread, now

KIND = "note"
GENERAL = "general"  # a message to the studio: no question, no anchor
FREE = (KIND, GENERAL)  # threads without a question: an accepted message is an edit by the AI
APPLIED = "applied"  # the edit is in the model, not on the drawing yet
LIVE = ("open", "checking")  # a general thread its author continues
# The elevation sheet names a wall by its view: elevation:<room>.<wall> is the wall itself
ELEVATION = "elevation"
NOT_WALLS = ("ceiling", "floor")  # elevation:<room>.ceiling is a ceiling view, not a wall
AUDIENCES = ("studio", "client", "installer")
KEY_MAX = ELEMENT_KEY_MAX
SHEET_MAX = 40
COORD_MAX = 1e7  # mm: a click farther than 10 km is not a click
MANIFEST = "manifest.json"  # epd/artifact.MANIFEST: the .epd is read here as plain zip and JSON


class AnchorError(ValueError):
    """The anchor of a note does not fit: the message is for the user (Russian, with the field)."""


@dataclass(frozen=True)
class Anchor:
    key: str  # point:<id> | wall:<room>.<wall>
    sheet: str  # the page stage: plan, electrical, elevations…
    at: dict[str, Any]  # {plan: [x, y]} | {wall: "<room>.<wall>", x, y}


def side_of(role: str | None, project: Project) -> str:
    """The side of a note's author by their project role: client, installer or studio; the owner
    of a «Мой ремонт» project — the client."""
    if role in acc.CLIENT_SIDE or acc.personal_owner(role, project):
        return "client"
    if role in acc.INSTALLER_SIDE:
        return "installer"
    return "studio"


def normalize_key(key: str) -> str:
    """elevation:<room>.<wall> (the elevation sheet) is written as wall:<room>.<wall>; the views
    of a ceiling or a floor stay as they are (and are refused: not an element)."""
    kind, _, rest = key.partition(":")
    if kind == ELEVATION and "." in rest and rest.rsplit(".", 1)[1] not in NOT_WALLS:
        return f"wall:{rest}"
    return key


def _number(value: Any, field: str) -> float:
    if isinstance(value, bool) or not isinstance(value, int | float):
        raise AnchorError(f"{field}: нужно число, мм")
    if not math.isfinite(value) or abs(value) > COORD_MAX:
        raise AnchorError(f"{field}: число вне листа")
    return float(value)


def _at(raw: Any) -> dict[str, Any]:
    """Where the pin was clicked: {plan: [x, y]} on a plan sheet, {wall: "<room>.<wall>", x, y}
    on an elevation (mm of the wall: from its left corner and from the floor)."""
    if not isinstance(raw, dict) or not raw:
        raise AnchorError("anchor_at: нужен объект {plan: [x, y]} или {wall, x, y}")
    extra = sorted(set(raw) - {"plan", "wall", "x", "y"})
    if extra:
        raise AnchorError(f"anchor_at.{extra[0]}: такого поля нет")
    if "plan" in raw:
        if set(raw) != {"plan"}:
            raise AnchorError("anchor_at: plan — без wall, x, y")
        plan = raw["plan"]
        if not isinstance(plan, list) or len(plan) != 2:
            raise AnchorError("anchor_at.plan: нужно [x, y], мм модели")
        return {"plan": [_number(v, f"anchor_at.plan[{i}]") for i, v in enumerate(plan)]}
    wall = raw.get("wall")
    if not isinstance(wall, str) or "." not in wall or len(wall) > KEY_MAX:
        raise AnchorError("anchor_at.wall: нужна стена «<комната>.<стена>»")
    x, y = _number(raw.get("x"), "anchor_at.x"), _number(raw.get("y"), "anchor_at.y")
    return {"wall": wall, "x": x, "y": y}


def parse_anchor(key: Any, sheet: Any, at: Any) -> Anchor:
    """The anchor from the request: the key normalized, its kind on, the sheet and the click
    checked. Whether the element is there is check_anchor's."""
    if not isinstance(key, str) or not key.strip():
        raise AnchorError("anchor_key: нужен ключ элемента (point:<id> или wall:<комната>.<стена>)")
    key = normalize_key(key.strip())
    if len(key) > KEY_MAX:
        raise AnchorError(f"anchor_key: длиннее {KEY_MAX} символов")
    kind, _, rest = key.partition(":")
    if not rest:
        raise AnchorError(f"anchor_key: «{key}» — нет id после «{kind}:»")
    if kind not in ANCHOR_KINDS:
        raise AnchorError(
            f"anchor_key: «{key}» — заметку ставят только на точку или стену, не на {kind}"
        )
    if not ANCHOR_KINDS[kind]:
        raise AnchorError(f"anchor_key: «{key}» — заметки на щите пока выключены")
    if kind == "wall" and "." not in rest:
        raise AnchorError(f"anchor_key: «{key}» — стена пишется wall:<комната>.<стена>")
    if not isinstance(sheet, str) or not sheet.strip() or len(sheet.strip()) > SHEET_MAX:
        raise AnchorError("anchor_sheet: нужен лист (stage страницы)")
    return Anchor(key, sheet.strip(), _at(at))


@dataclass(frozen=True)
class Face:
    """The inner face of a wall on the plan (an elevation's `face`, mm of the model) — start is
    the left corner — and the length of the elevation along it."""

    start: tuple[float, float]
    end: tuple[float, float]
    length: float


@dataclass(frozen=True)
class Drawn:
    """What a build's .epd has to pin on: the element keys, the page stages and the faces of the
    walls of its elevations (by "<room>.<wall>")."""

    elements: frozenset[str]
    sheets: frozenset[str]
    faces: dict[str, Face] = field(default_factory=dict)


def _point(raw: Any) -> tuple[float, float] | None:
    if not isinstance(raw, list | tuple) or len(raw) != 2:
        return None
    if not all(isinstance(v, int | float) and not isinstance(v, bool) for v in raw):
        return None
    return float(raw[0]), float(raw[1])


def _faces(page: dict[str, Any]) -> Iterable[tuple[str, Face]]:
    for view in page.get("elevations") or []:
        if not isinstance(view, dict) or not isinstance(view.get("key"), str):
            continue
        kind, _, wall = normalize_key(view["key"]).partition(":")
        face = view.get("face")
        ends = [_point(p) for p in face] if isinstance(face, list) and len(face) == 2 else []
        if kind != "wall" or len(ends) != 2 or ends[0] is None or ends[1] is None:
            continue
        start, end = ends[0], ends[1]
        span = math.dist(start, end)
        length = view.get("length")
        drawn = float(length) if isinstance(length, int | float) and length > 0 else span
        if span > 0:
            yield wall, Face(start, end, drawn)


def plan_point(at: dict[str, Any], drawn: Drawn) -> list[float] | None:
    """Where on the plan a click on an elevation is: along the wall's face by the share of the
    elevation's length (x / length, kept within the wall), rounded to 0.1 mm; None — the build has
    no face of that wall or the click is already on the plan."""
    face = drawn.faces.get(at.get("wall") or "") if "plan" not in at else None
    if face is None:
        return None
    share = min(max(float(at.get("x", 0.0)) / face.length, 0.0), 1.0)
    return [round(a + share * (b - a), 1) for a, b in zip(face.start, face.end, strict=True)]


def _page_keys(page: dict[str, Any]) -> Iterable[str]:
    yield from (k for k in page.get("objects") or {} if isinstance(k, str))
    for view in page.get("elevations") or []:
        if not isinstance(view, dict):
            continue
        if isinstance(view.get("key"), str):
            yield normalize_key(view["key"])
        for p in view.get("points") or []:
            if isinstance(p, dict) and isinstance(p.get("key"), str):
                yield p["key"]


def epd_anchors(data: bytes) -> Drawn:
    """The elements of a .epd a note may pin (the cards of its pages — `objects`, the walls and
    points of the elevations) and its sheets (`stage` of the pages)."""
    elements: set[str] = set()
    sheets: set[str] = set()
    faces: dict[str, Face] = {}
    with zipfile.ZipFile(BytesIO(data)) as zf:
        manifest = json.loads(zf.read(MANIFEST))
        for entry in manifest.get("pages") or []:
            if not isinstance(entry, dict) or not isinstance(entry.get("file"), str):
                continue
            if isinstance(entry.get("stage"), str):
                sheets.add(entry["stage"])
            page = json.loads(zf.read(entry["file"]))
            if isinstance(page, dict):
                elements.update(_page_keys(page))
                faces.update(_faces(page))
    return Drawn(frozenset(elements), frozenset(sheets), faces)


def check_anchor(anchor: Anchor, drawn: Drawn) -> None:
    """The anchor is on the drawing the caller sees: its sheet and its element."""
    if anchor.sheet not in drawn.sheets:
        raise AnchorError(f"anchor_sheet: листа «{anchor.sheet}» нет в сборке")
    if anchor.key not in drawn.elements:
        raise AnchorError(f"anchor_key: элемента «{anchor.key}» нет на чертеже последней сборки")


def with_plan(anchor: Anchor, drawn: Drawn) -> Anchor:
    """A pin put on an elevation keeps its wall click and gets its place on the plan as well
    (anchor_at.plan, plan_point): the plan sheets draw it there."""
    plan = plan_point(anchor.at, drawn)
    if plan is None:
        return anchor
    return Anchor(anchor.key, anchor.sheet, {**anchor.at, "plan": plan})


# --- Writing ------------------------------------------------------------------------------


def is_note(thread: QuestionThread) -> bool:
    return thread.kind == KIND


def is_general(thread: QuestionThread) -> bool:
    return thread.kind == GENERAL


def is_free(thread: QuestionThread) -> bool:
    """A thread without a question — a note or a general thread: seen by the side of its author,
    written with the `note` right, its accepted message applied by the AI as an edit."""
    return thread.kind in FREE


def next_number(session: Session, project_id: uuid.UUID) -> int:
    """The number of the next note of the project (№1, №2…): numbers are not reused."""
    last = session.scalar(
        select(func.max(QuestionThread.number)).where(QuestionThread.project_id == project_id)
    )
    return (last or 0) + 1


def create(
    session: Session,
    project: Project,
    writer: th.Writer,
    anchor: Anchor,
    text: str,
    version_id: uuid.UUID | None,
) -> QuestionThread:
    """A new open note with its first message; the side of the author by their role. The project
    row is locked while the number is taken: two pins at once get two numbers."""
    session.get(Project, project.id, with_for_update=True)
    thread = QuestionThread(
        project_id=project.id,
        kind=KIND,
        number=next_number(session, project.id),
        audience=side_of(writer.role, project),
        anchor_key=anchor.key,
        anchor_sheet=anchor.sheet,
        anchor_at=anchor.at,
        model_version_id=version_id,
        state="open",
    )
    session.add(thread)
    session.flush()
    th.add_message(session, thread, writer, text)
    return thread


def live_general(
    session: Session, project_id: uuid.UUID, writer: th.Writer
) -> QuestionThread | None:
    """The writer's open or checking general thread in the project: by their user, else by the
    access code of their code session; None — none, or the writer is neither."""
    if writer.user_id is not None:
        whose = QuestionThread.author_user_id == writer.user_id
    elif writer.code_id is not None:
        whose = QuestionThread.author_code_id == writer.code_id
    else:
        return None
    return session.scalar(
        select(QuestionThread).where(
            QuestionThread.project_id == project_id,
            QuestionThread.kind == GENERAL,
            QuestionThread.state.in_(LIVE),
            whose,
        )
    )


def write_general(
    session: Session,
    project: Project,
    writer: th.Writer,
    text: str,
    version_id: uuid.UUID | None,
    meta: dict[str, Any] | None = None,
) -> tuple[QuestionThread, bool]:
    """A message to the studio without a question or a place on the drawing: into the writer's
    open general thread, or a new one (True) with the side of their role when they have none
    live; meta — of the message (the object the client selected: assistant_chat.ABOUT). Under
    the check it takes no messages, as any thread (ThreadError). The project row is locked: two
    messages at once go into one thread."""
    if writer.user_id is None and writer.code_id is None:
        raise th.ThreadError("писать студии можно только после входа или по коду доступа")
    session.get(Project, project.id, with_for_update=True)
    thread = live_general(session, project.id, writer)
    if thread is not None:
        if thread.state != "open":
            raise th.ThreadError("ваше сообщение на проверке: дождитесь её конца")
        # A thread of the owner of «Мой ремонт» begun before they were the client in the chat
        thread.audience = side_of(writer.role, project)
        th.add_message(session, thread, writer, text, meta)
        return thread, False
    thread = QuestionThread(
        project_id=project.id,
        kind=GENERAL,
        audience=side_of(writer.role, project),
        author_user_id=writer.user_id,
        author_code_id=writer.code_id if writer.user_id is None else None,
        model_version_id=version_id,
        state="open",
    )
    session.add(thread)
    session.flush()
    th.add_message(session, thread, writer, text, meta)
    return thread, True


def _note(thread: QuestionThread) -> None:
    if not is_free(thread):
        raise th.ThreadError("это не заметка и не общее сообщение")


def apply(session: Session, thread: QuestionThread, version_id: uuid.UUID) -> None:
    """The AI made the edit, the core checked it, a new model version holds it: the note waits
    for the redraw (checking → applied)."""
    _note(thread)
    if thread.state != "checking":
        raise th.ThreadError(f"заметка в состоянии {thread.state}, нужно checking")
    thread.state = APPLIED
    thread.result_version_id = version_id
    session.flush()


def ask(session: Session, thread: QuestionThread, question: str, meta: dict[str, Any]) -> None:
    """The AI did not see what to change: its question to the author, the note open again."""
    _note(thread)
    if thread.state != "checking":
        raise th.ThreadError(f"заметка в состоянии {thread.state}, нужно checking")
    thread.state = "open"
    thread.accepted_message_id = None
    th.add_message(session, thread, th.ANALYZER, question, meta)


def applied(session: Session, project_id: uuid.UUID) -> list[QuestionThread]:
    """The notes and general threads of the project waiting for the redraw, oldest first (the
    notes so by number too)."""
    return list(
        session.scalars(
            select(QuestionThread)
            .where(
                QuestionThread.project_id == project_id,
                QuestionThread.kind.in_(FREE),
                QuestionThread.state == APPLIED,
            )
            .order_by(QuestionThread.created_at, QuestionThread.id)
        )
    )


def checks_pending(session: Session, project_id: uuid.UUID) -> bool:
    """The AI is checking a thread of the project (a note or a question): its edit would miss a
    redraw started now."""
    found = session.scalar(
        select(QuestionThread.id)
        .where(QuestionThread.project_id == project_id, QuestionThread.state == "checking")
        .limit(1)
    )
    return found is not None


def resolve_applied(
    session: Session, project_id: uuid.UUID, built: ModelVersion
) -> list[QuestionThread]:
    """A build of `built` came out: the applied notes whose edit is in it (their version is not
    newer) are on the drawing now — resolved. Returns them."""
    done = []
    for thread in applied(session, project_id):
        version = (
            session.get(ModelVersion, thread.result_version_id)
            if thread.result_version_id is not None
            else None
        )
        if version is None or version.version <= built.version:
            thread.state = "resolved"
            thread.closed_at = now()
            done.append(thread)
    session.flush()
    return done


def redraw_failed(session: Session, project_id: uuid.UUID, reason: str) -> int:
    """The redraw did not come out: every applied note stays applied and says why in a system
    message; the studio fixes it or closes them. Returns how many."""
    waiting = applied(session, project_id)
    for thread in waiting:
        th.add_message(session, thread, th.SYSTEM, f"Чертёж не перерисован: {reason}")
    return len(waiting)
