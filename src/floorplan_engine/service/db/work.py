"""Installation by tasks (docs/work-tasks.md): the work plan of a project, its tasks and lines, with
the rules of who may do what and when; adding, editing, ordering, merging and deleting tasks —
db/work_tasks.py; photos, comments and payments — db/work_records.py.

The plan is made from the .epd `work_plan` draft of the latest build (pipeline/work_plan.py); the
service does not recount it. A new build remakes a draft plan the studio has not edited and marks
a plan not yet approved as outdated when its draft is not the latest one (decision 2026-12-21,
refresh_draft, outdated). Plan: draft → proposed → approved → closed, one plan that is not
closed per project. Task: proposed → todo → in_progress → review → accepted, or review →
returned → in_progress | review; a task added after approval is extra and starts in proposed
until the client agrees to it. Sums are not stored: totals() counts them from the lines.

Rights are the actions of access.py (work_do, work_accept, work_manage) by the caller's project
role; the studio does what is the client's (work_accept) only for the client, with the channel of
the client's confirmation (on_behalf). Functions take an open Session and do not commit, like
repositories.py; a broken rule is a WorkError with a message for the user in Russian and an HTTP
status.
"""

from __future__ import annotations

import hashlib
import json
import math
import uuid
from collections.abc import Iterable, Mapping
from dataclasses import dataclass
from typing import Any, TypeVar

from sqlalchemy import select
from sqlalchemy.orm import Session

from floorplan_engine.model.money import cents, line_total, money_sum
from floorplan_engine.pipeline import prices as price_layers
from floorplan_engine.service.db import access as acc
from floorplan_engine.service.db.models import (
    AppUser,
    Build,
    Membership,
    Project,
    ProjectMember,
    WorkComment,
    WorkLine,
    WorkPayment,
    WorkPhoto,
    WorkPlan,
    WorkTask,
)
from floorplan_engine.service.db.services import normalize

PLAN_STATES = ("draft", "proposed", "approved", "closed")
STATUSES = ("proposed", "todo", "in_progress", "review", "returned", "accepted")
PHOTO = ("required", "optional", "none")
DOMAINS = ("electrical", "plumbing", "other")
KINDS = ("work", "material")
# Task status names for messages
STATUS_TEXT = {
    "proposed": "предложена",
    "todo": "к работе",
    "in_progress": "в работе",
    "review": "на приёмке",
    "returned": "возвращена",
    "accepted": "принята",
}
# Status change → the right it needs (docs/work-tasks.md, "Статусы задачи")
TRANSITIONS: dict[tuple[str, str], acc.Action] = {
    ("proposed", "todo"): "work_accept",  # the client agreed to an extra task
    ("todo", "in_progress"): "work_do",
    ("in_progress", "review"): "work_do",
    ("review", "accepted"): "work_accept",
    ("review", "returned"): "work_accept",
    ("returned", "in_progress"): "work_do",
    ("returned", "review"): "work_do",
}
# Plan action → the state it needs, the state it gives and the right
PLAN_ACTIONS: dict[str, tuple[tuple[str, ...], str | None, acc.Action]] = {
    "propose": (("draft",), "proposed", "work_manage"),
    "approve": (("proposed",), "approved", "work_accept"),
    "close": (("approved",), "closed", "work_manage"),
    "discard": (("draft", "proposed"), None, "work_manage"),  # remove a plan not yet approved
}
# The studio acts for the client (decision 2026-11-12): how the client confirmed it
CHANNELS = ("phone", "telegram", "other")
CLIENT_ROLES = frozenset({"client", "client_code"})  # act for themselves, never "for the client"
NOTE_MAX = 500
TEXT_MAX = 4000  # a comment, a description
TITLE_MAX = 200
_Row = TypeVar("_Row", WorkTask, WorkLine, WorkPhoto, WorkPayment)


class WorkError(ValueError):
    """A broken rule: the message is for the user, status is the HTTP answer (409 — not in this
    state, 403 — not your right, 422 — a wrong value, 404 — no such thing)."""

    def __init__(self, message: str, status: int = 409) -> None:
        super().__init__(message)
        self.status = status


@dataclass(frozen=True)
class Actor:
    """Who acts: a user, or someone logged in by a code (user None, label — the code's label);
    role — the project role."""

    role: str | None
    user: AppUser | None = None
    label: str = ""

    @property
    def user_id(self) -> uuid.UUID | None:
        return self.user.id if self.user is not None else None

    def can(self, action: acc.Action) -> bool:
        return acc.can(self.role, action)

    def need(self, action: acc.Action) -> None:
        if not self.can(action):
            raise WorkError("нет права на это действие", 403)


def actor_of(who: acc.Principal | None, role: str | None) -> Actor:
    """The actor of a request: a user by name, a code by its label ("код: Иван")."""
    user = who.user if who is not None else None
    if user is not None:
        return Actor(role, user, user.name or user.email or user.phone or "")
    if who is not None and who.by_code:
        return Actor(role, None, f"код: {who.code_label}" if who.code_label else "код доступа")
    return Actor(role)


# --- Reading --------------------------------------------------------------------------


def current_plan(session: Session, project: Project) -> WorkPlan | None:
    """The plan that is not closed, otherwise the latest closed one."""
    return session.scalar(
        select(WorkPlan)
        .where(WorkPlan.project_id == project.id)
        .order_by((WorkPlan.state == "closed").asc(), WorkPlan.created_at.desc())
        .limit(1)
    )


def task_of(session: Session, plan: WorkPlan | None, task_id: str) -> WorkTask:
    task = get_row(session, WorkTask, task_id)
    if task is None or plan is None or task.plan_id != plan.id:
        raise WorkError(f"задачи {task_id} нет", 404)
    return task


def get_row(session: Session, model: type[_Row], key: str) -> _Row | None:
    try:
        return session.get(model, uuid.UUID(key))
    except ValueError:
        return None


def line_of(session: Session, task: WorkTask, line_id: str) -> WorkLine:
    line = get_row(session, WorkLine, line_id)
    if line is None or line.task_id != task.id:
        raise WorkError(f"строки {line_id} нет", 404)
    return line


@dataclass(frozen=True)
class Totals:
    work: float
    material: float
    paid: float
    unpriced: int  # lines without a price: the sum is counted without them
    materials_included: bool

    @property
    def total(self) -> float:
        return money_sum((self.work, self.material if self.materials_included else 0.0))

    @property
    def settled(self) -> bool:
        """Paid in full ("оплачено" on the card)."""
        return self.paid >= self.total


def line_sum(line: WorkLine) -> float | None:
    qty = line.fact_qty if line.fact_qty is not None else line.plan_qty
    return None if line.price is None else line_total(qty, line.price)


def totals(task: WorkTask) -> Totals:
    """Σ (fact ?? plan) × price over the lines, work and materials apart; materials count in the
    total if the task includes them; paid — Σ payments."""

    def by(kind: str) -> float:
        return money_sum(line_sum(ln) or 0.0 for ln in task.lines if ln.kind == kind)

    return Totals(
        by("work"),
        by("material"),
        money_sum(p.amount for p in task.payments),
        sum(1 for ln in task.lines if ln.price is None),
        task.materials_included,
    )


def refers(task: WorkTask, ref: str) -> bool:
    return ref in (task.key, str(task.id))


def waiting(task: WorkTask, tasks: Iterable[WorkTask]) -> list[WorkTask]:
    """Tasks this one comes after that are not accepted yet (a soft dependency)."""
    others = [t for t in tasks if t.id != task.id]
    return [
        t for ref in task.after for t in others if refers(t, str(ref)) and t.status != "accepted"
    ]


def assignees(session: Session, project: Project) -> list[AppUser]:
    """Who can be assigned: the people of the project's studio and installers invited to it
    whose access term has not run out."""
    studio = select(Membership.user_id).where(
        Membership.studio_id == project.studio_id, Membership.role.in_(acc.STUDIO_ROLES)
    )
    invited = select(ProjectMember.user_id).where(
        ProjectMember.project_id == project.id,
        ProjectMember.role == "installer",
        acc.member_alive(),
    )
    return list(
        session.scalars(
            select(AppUser)
            .where(AppUser.id.in_(studio.union(invited)), AppUser.is_active)
            .order_by(AppUser.name, AppUser.email)
        )
    )


# --- The plan ---------------------------------------------------------------------------


def audit(
    session: Session, actor: Actor, project: Project, action: str, payload: dict[str, Any]
) -> None:
    if actor.user is None and actor.label:
        payload = {**payload, "by": actor.label}
    acc.audit(session, action, user=actor.user, project=project, payload=payload)


def text_field(value: object, field: str, limit: int, required: bool = False) -> str:
    if not isinstance(value, str):
        raise WorkError(f"{field}: нужна строка", 422)
    value = value.strip()
    if required and not value:
        raise WorkError(f"{field}: не может быть пустым", 422)
    if len(value) > limit:
        raise WorkError(f"{field}: не длиннее {limit} знаков", 422)
    return value


def number_field(value: object, field: str, nullable: bool = True) -> float | None:
    if value is None and nullable:
        return None
    # NaN and Infinity come through JSON too: not a number for a quantity or a price
    if (
        isinstance(value, bool)
        or not isinstance(value, int | float)
        or not math.isfinite(value)
        or value < 0
    ):
        raise WorkError(f"{field}: нужно число не меньше 0", 422)
    return float(value)


MONEY_MAX = 9_999_999_999.99  # numeric(12, 2): the largest price the column holds


def money_field(value: object, field: str) -> float | None:
    """A price: a number not below 0, rounded to the cent (numeric(12, 2), model/money.py)."""
    number = number_field(value, field)
    if number is None:
        return None
    if number > MONEY_MAX:
        raise WorkError(f"{field}: не больше {MONEY_MAX:,.2f}".replace(",", " "), 422)
    return cents(number)


def parse_line(position: int, data: Mapping[str, Any], where: str) -> WorkLine:
    kind = data.get("kind", "work")
    if kind not in KINDS:
        raise WorkError(f"{where}.kind: work или material", 422)
    qty = number_field(data.get("qty"), f"{where}.qty", nullable=False)
    return WorkLine(
        position=position,
        key=text_field(data.get("key", ""), f"{where}.key", 80),
        kind=kind,
        title=text_field(data.get("title"), f"{where}.title", TITLE_MAX, required=True),
        unit=text_field(data.get("unit", ""), f"{where}.unit", 20),
        plan_qty=qty,
        price=money_field(data.get("price"), f"{where}.price"),
    )


def service_tasks(project: Project, draft: object) -> list[dict[str, Any]]:
    """The draft's tasks of the project's switched-on services (decision 2026-11-25,
    db/services.py): a service ticked off in the admin page gives no tasks, as it gives no viewer
    sheets. A task's `after` naming a dropped one waits for nothing (waiting finds no such task)."""
    tasks = draft.get("tasks") if isinstance(draft, dict) else None
    if not isinstance(tasks, list):
        return []
    on = set(normalize(project.services))
    return [t for t in tasks if isinstance(t, dict) and t.get("domain") in on]


def _sha(data: object) -> str:
    text = json.dumps(data, ensure_ascii=False, sort_keys=True, default=str)
    return hashlib.sha256(text.encode("utf-8")).hexdigest()


def draft_digest(project: Project, draft: object) -> str | None:
    """The digest of a build's draft as a plan takes it: its tasks of the switched-on services and
    the currency; None — no tasks to make a plan of."""
    tasks = service_tasks(project, draft)
    if not tasks or not isinstance(draft, dict):
        return None
    return _sha({"currency": str(draft.get("currency", ""))[:8], "tasks": tasks})


def plan_digest(plan: WorkPlan) -> str:
    """The digest of everything the studio and the others can change in a plan: tasks, their
    order, `after`, assignees, descriptions, lines, ticks, the feed, photos and payments. Equal to
    the one kept at creation — nobody has touched the plan."""
    return _sha(
        {
            "currency": plan.currency,
            "tasks": [
                {
                    "key": t.key,
                    "domain": t.domain,
                    "position": t.position,
                    "title": t.title,
                    "description": t.description,
                    "status": t.status,
                    "extra": t.extra,
                    "photo": t.photo,
                    "result": t.result,
                    "checked": t.checked,
                    "after": t.after,
                    "assignee": t.assignee_id,
                    "materials_included": t.materials_included,
                    "lines": [
                        [
                            ln.position,
                            ln.key,
                            ln.kind,
                            ln.title,
                            ln.unit,
                            ln.plan_qty,
                            ln.fact_qty,
                            ln.price,
                        ]
                        for ln in t.lines
                    ],
                    "records": [len(t.comments), len(t.photos), len(t.payments)],
                }
                for t in plan.tasks
            ],
        }
    )


def create_plan(
    session: Session, project: Project, build: Build | None, draft: object, actor: Actor
) -> WorkPlan:
    """A draft plan from the .epd work_plan of a build: its tasks of the switched-on services
    (service_tasks) in the draft's order, all proposed until the client approves the plan."""
    actor.need("work_manage")
    if session.scalar(
        select(WorkPlan.id).where(WorkPlan.project_id == project.id, WorkPlan.state != "closed")
    ):
        raise WorkError("у проекта уже есть план работ")
    plan = _new_plan(session, project, build, draft, actor.user_id)
    if plan is None:
        raise WorkError("в последней сборке нет черновика задач — пересоберите проект")
    audit(
        session,
        actor,
        project,
        "work_plan_create",
        {"plan": str(plan.id), "tasks": len(plan.tasks)},
    )
    return plan


def _new_plan(
    session: Session,
    project: Project,
    build: Build | None,
    draft: object,
    created_by: uuid.UUID | None,
) -> WorkPlan | None:
    """A draft plan with the draft's tasks and both digests; None — no tasks to make it of."""
    tasks = service_tasks(project, draft)
    digest = draft_digest(project, draft)
    if build is None or not isinstance(draft, dict) or digest is None:
        return None
    plan = WorkPlan(
        project_id=project.id,
        model_version_id=build.model_version_id,
        build_id=build.id,
        state="draft",
        currency=str(draft.get("currency", ""))[:8],
        created_by=created_by,
        draft_digest=digest,
    )
    session.add(plan)
    for k, item in enumerate(tasks):
        task = WorkTask(
            key=str(item["key"]),
            domain=str(item["domain"]),
            position=k,
            title=str(item["title"])[:TITLE_MAX],
            status="proposed",
            photo=str(item.get("photo", "optional")),
            result=list(item.get("result", [])),
            after=list(item.get("after", [])),
        )
        plan.tasks.append(task)
        for j, ln in enumerate(item.get("lines", [])):
            task.lines.append(parse_line(j, ln, f"tasks[{k}].lines[{j}]"))
    session.flush()
    plan.plan_digest = plan_digest(plan)
    return plan


def edited(plan: WorkPlan) -> bool:
    """Whether the plan was changed after it was made; a plan made before the digests (NULL) —
    unknown, so edited."""
    return plan.plan_digest is None or plan_digest(plan) != plan.plan_digest


def outdated(project: Project, plan: WorkPlan, latest: Build | None, draft: object) -> bool:
    """A plan not yet approved whose draft is not the one of the latest build (the latest build's
    draft and the latest build itself are given): the studio may remake it (discard + create).
    False for an approved or closed plan, and when the latest build has no draft to remake it of.
    A plan made before the digests — when it is not from the latest build."""
    if plan.state not in ("draft", "proposed"):
        return False
    digest = draft_digest(project, draft)
    if digest is None:
        return False
    if plan.draft_digest is None:
        return latest is not None and plan.build_id != latest.id
    return digest != plan.draft_digest


def refresh_draft(
    session: Session, project: Project, build: Build, draft: object
) -> WorkPlan | None:
    """After a build (decision 2026-12-21): a plan in draft nobody has edited (edited) is remade
    from the build's draft when that draft is another one; with the same draft it only moves to
    the new build and model version. A plan edited, proposed, approved or closed is left as it is
    (outdated marks it). The new plan, None — nothing remade."""
    plan = session.scalar(
        select(WorkPlan).where(WorkPlan.project_id == project.id, WorkPlan.state != "closed")
    )
    digest = draft_digest(project, draft)
    if plan is None or plan.state != "draft" or digest is None or edited(plan):
        return None
    if digest == plan.draft_digest:
        plan.build_id, plan.model_version_id = build.id, build.model_version_id
        session.flush()
        return None
    old, created_by = plan.id, plan.created_by
    session.delete(plan)
    session.flush()
    fresh = _new_plan(session, project, build, draft, created_by)
    assert fresh is not None  # digest is not None: the draft has tasks
    payload = {"plan": str(fresh.id), "from": str(old), "tasks": len(fresh.tasks)}
    acc.audit(session, "work_plan_refresh", project=project, payload=payload)
    return fresh


@dataclass(frozen=True)
class OnBehalf:
    """The studio acted for the client: channel — how the client confirmed (phone | telegram |
    other), note — when, who, what was said."""

    channel: str
    note: str = ""

    def payload(self) -> dict[str, str]:
        return {"on_behalf": self.channel, "note": self.note}


def on_behalf(actor: Actor, right: acc.Action, body: Mapping[str, Any] | None) -> OnBehalf | None:
    """The confirmation channel of an action from the body {on_behalf?, note?}. A work_accept
    action (approve the plan, agree, accept, return) by anyone but the client side needs it — the
    studio acts for the client and says how the client confirmed; the client never sends it."""
    body = body or {}
    value, note = body.get("on_behalf"), body.get("note")
    if right != "work_accept" or actor.role in CLIENT_ROLES:
        if value is not None or note is not None:
            whom = (
                "заказчик действует сам" if right == "work_accept" else "это не действие заказчика"
            )
            raise WorkError(f"on_behalf: {whom} — поле не нужно", 422)
        return None
    if value is None:
        raise WorkError(
            "on_behalf: за заказчика — только с его подтверждением: "
            f"укажите, как он подтвердил ({', '.join(CHANNELS)})",
            422,
        )
    if value not in CHANNELS:
        raise WorkError(f"on_behalf: одно из {', '.join(CHANNELS)}", 422)
    return OnBehalf(value, text_field("" if note is None else note, "note", NOTE_MAX))


def plan_action(
    session: Session,
    project: Project,
    plan: WorkPlan | None,
    action: str,
    actor: Actor,
    body: Mapping[str, Any] | None = None,
) -> WorkPlan | None:
    """propose (studio), approve (client: tasks go to todo, who and when is kept; the studio — only
    for the client, with on_behalf in body), close (studio: every task accepted and paid; only
    accepted while prices are off, pipeline.prices.PRICES_SHOWN), discard (studio: a plan not
    approved yet is removed). The plan, None after discard."""
    if action not in PLAN_ACTIONS:
        raise WorkError(f"действие плана — одно из: {', '.join(PLAN_ACTIONS)}", 404)
    states, to, right = PLAN_ACTIONS[action]
    actor.need(right)
    if plan is None:
        raise WorkError("плана работ ещё нет", 404)
    if plan.state not in states:
        raise WorkError(f"план в состоянии {plan.state}: {action} недоступно")
    if action == "close":
        paid = price_layers.PRICES_SHOWN
        open_ = [
            t.title
            for t in plan.tasks
            if t.status != "accepted" or (paid and not totals(t).settled)
        ]
        if open_:
            what = "не приняты или не оплачены" if paid else "не приняты"
            raise WorkError(f"{what}: {', '.join(open_)}")
    confirm = on_behalf(actor, right, body)
    payload: dict[str, Any] = {"plan": str(plan.id), "from": plan.state, "to": to}
    if confirm is not None:
        payload |= confirm.payload()
    audit(session, actor, project, f"work_plan_{action}", payload)
    if to is None:
        session.delete(plan)
        session.flush()
        return None
    plan.state = to
    if action == "approve":
        plan.approved_by, plan.approved_label = actor.user_id, actor.label
        plan.approved_at = acc.now()
        plan.approved_on_behalf = confirm.channel if confirm is not None else None
        plan.approved_note = confirm.note if confirm is not None else ""
        for task in plan.tasks:
            if task.status == "proposed":
                task.status = "todo"
    if action == "close":
        plan.closed_at = acc.now()
    session.flush()
    return plan


# --- Tasks ------------------------------------------------------------------------------


def check_open(plan: WorkPlan) -> None:
    if plan.state == "closed":
        raise WorkError("план работ закрыт")


def money_editable(plan: WorkPlan, task: WorkTask) -> bool:
    """Prices and lines change until the client approves: in a plan not yet approved, or in an
    extra task the client has not agreed to yet."""
    return plan.state in ("draft", "proposed") or (task.extra and task.status == "proposed")


def need_money(plan: WorkPlan, task: WorkTask) -> None:
    if not money_editable(plan, task):
        raise WorkError("сумма задачи согласована с заказчиком — добавьте доп. работу")


def feed(
    task: WorkTask,
    actor: Actor,
    kind: str,
    text: str,
    status: str | None = None,
    confirm: OnBehalf | None = None,
) -> None:
    task.comments.append(
        WorkComment(
            user_id=actor.user_id,
            author_label=actor.label,
            kind=kind,
            status=status,
            text=text,
            on_behalf=confirm.channel if confirm is not None else None,
            on_behalf_note=confirm.note if confirm is not None else "",
        )
    )


def change_status(
    session: Session,
    project: Project,
    plan: WorkPlan,
    task: WorkTask,
    to: object,
    comment: object,
    actor: Actor,
    body: Mapping[str, Any] | None = None,
) -> WorkTask:
    """A status change by the rules of docs/work-tasks.md: only in an approved plan; a task with
    photo: required is handed in only with a photo; returned only with a comment; accepted only
    with every item of the acceptance criterion ticked (decision 2026-11-24; a task without a
    criterion — as is); a task waiting for others is started only by the studio; the studio
    agrees, accepts or returns only for the client, with on_behalf in body. Goes to the task feed
    and the journal."""
    if to not in STATUSES:
        raise WorkError(f"to: одно из {', '.join(STATUSES)}", 422)
    if comment is not None and not isinstance(comment, str):
        raise WorkError("comment: нужна строка", 422)
    text = (comment or "").strip()[:TEXT_MAX]
    right = TRANSITIONS.get((task.status, to))
    if right is None:
        raise WorkError(
            f"задачу со статусом «{STATUS_TEXT[task.status]}» нельзя перевести "
            f"в «{STATUS_TEXT[to]}»"
        )
    actor.need(right)
    check_open(plan)
    if plan.state != "approved":
        raise WorkError("план работ ещё не утверждён заказчиком")
    if to == "in_progress" and task.status == "todo":
        before = waiting(task, plan.tasks)
        if before and not actor.can("work_manage"):
            names = ", ".join(t.title for t in before)
            raise WorkError(f"задача ждёт: {names} — начать раньше может только студия")
    if to == "review" and task.photo == "required" and not task.photos:
        raise WorkError(f"сдать задачу «{task.title}» можно только с фото")
    if to == "returned" and not text:
        raise WorkError("comment: вернуть задачу можно только с комментарием", 422)
    if to == "accepted" and task.result:
        ticked = {int(k) for k in task.checked} & set(range(len(task.result)))
        left = len(task.result) - len(ticked)
        if left:
            raise WorkError(
                f"принять задачу «{task.title}» можно только с отмеченным критерием приёмки: "
                f"не отмечено {left} из {len(task.result)}"
            )
    confirm = on_behalf(actor, right, body)
    before_status, task.status = task.status, to
    feed(task, actor, "return" if to == "returned" else "status", text, to, confirm)
    session.flush()
    payload: dict[str, Any] = {"task": str(task.id), "from": before_status, "to": to}
    if confirm is not None:
        payload |= confirm.payload()
    audit(session, actor, project, "work_status", payload)
    return task


# --- Lines ------------------------------------------------------------------------------


def edit_line(
    plan: WorkPlan, task: WorkTask, line: WorkLine, data: Mapping[str, Any], actor: Actor
) -> WorkLine:
    """fact_qty — the installer, while the task is not accepted (null — as planned); price — the
    studio, until the client approves (null — no price)."""
    check_open(plan)
    unknown = set(data) - {"fact_qty", "price"}
    if unknown:
        raise WorkError(f"{sorted(unknown)[0]}: у строки меняются только fact_qty и price", 422)
    if "fact_qty" in data:
        actor.need("work_do")
        if plan.state != "approved" or task.status in ("proposed", "accepted"):
            raise WorkError("факт вписывается в задачу, которая в работе")
        line.fact_qty = number_field(data["fact_qty"], "fact_qty")
    if "price" in data:
        actor.need("work_manage")
        need_money(plan, task)
        line.price = money_field(data["price"], "price")
    return line


def add_line(plan: WorkPlan, task: WorkTask, data: Mapping[str, Any], actor: Actor) -> WorkLine:
    """The studio's own line: {title, kind: work | material, unit?, qty, price?, key?}."""
    actor.need("work_manage")
    check_open(plan)
    need_money(plan, task)
    line = parse_line(len(task.lines), data, "line")
    task.lines.append(line)
    return line


# --- Acceptance ticks -------------------------------------------------------------------


def set_check(
    session: Session,
    project: Project,
    plan: WorkPlan,
    task: WorkTask,
    data: Mapping[str, Any],
    actor: Actor,
) -> WorkTask:
    """Tick or untick an item of the acceptance criterion: {index, checked}. The installer and the
    client (work_do, work_accept), in an approved plan; ticks are kept, each change is journaled."""
    if not (actor.can("work_do") or actor.can("work_accept")):
        raise WorkError("нет права на это действие", 403)
    check_open(plan)
    if plan.state != "approved":
        raise WorkError("критерий приёмки отмечается после утверждения плана")
    index, ticked = data.get("index"), data.get("checked")
    if isinstance(index, bool) or not isinstance(index, int) or not 0 <= index < len(task.result):
        top = len(task.result) - 1
        raise WorkError(
            f"index: от 0 до {top}" if top >= 0 else "index: у задачи нет критерия приёмки", 422
        )
    if not isinstance(ticked, bool):
        raise WorkError("checked: true или false", 422)
    marks = {int(k) for k in task.checked} - {index}
    task.checked = sorted(marks | {index} if ticked else marks)
    session.flush()
    payload = {"task": str(task.id), "index": index, "checked": ticked}
    audit(session, actor, project, "work_check", payload)
    return task
