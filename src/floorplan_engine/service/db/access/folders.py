"""Project folders of the viewer root: studio folders, the root owner, the core studio, "no owner"
projects written from the command line, new projects and adopting folders on the owner's login."""

from __future__ import annotations

from collections.abc import Collection

from sqlalchemy import func, or_, select, update
from sqlalchemy.orm import Session

from floorplan_engine.service.db.access.accounts import client_projects, own_studio
from floorplan_engine.service.db.access.audit import audit
from floorplan_engine.service.db.access.core import AccessError, project_by_slug
from floorplan_engine.service.db.models import AppUser, Project, Studio

# studio.kind of projects written to the database from the command line before the owner logs in
UNOWNED_KIND = "unowned"


# studio.folder of the studio that owns the viewer root (the operator's projects/)
ROOT_FOLDER = ""


def studio_folder(studio: Studio) -> str:
    """Folder of the studio's projects relative to the viewer root, with its prices.yaml and
    studio.yaml: "" is the root itself (the operator's projects/ and "no owner" projects),
    otherwise the studio's own folder named by its id. Studios do not share price lists."""
    if studio.kind == UNOWNED_KIND:
        return ROOT_FOLDER
    return studio.folder if studio.folder is not None else str(studio.id)


def claim_root(session: Session, studio: Studio) -> None:
    """The studio takes the viewer root: project folders lying in the root become its projects
    (adopt_folders, `access link`). The root has one owner, and a studio with projects in its own
    folder does not move."""
    if studio.folder == ROOT_FOLDER:
        return
    other = session.scalar(
        select(Studio).where(
            Studio.folder == ROOT_FOLDER, Studio.kind != UNOWNED_KIND, Studio.id != studio.id
        )
    )
    if other is not None:
        raise AccessError(f"папка проектов в корне уже у «{other.name}»")
    if session.scalar(select(func.count(Project.id)).where(Project.studio_id == studio.id)):
        raise AccessError(f"у «{studio.name}» уже есть проекты в своей папке")
    studio.folder = ROOT_FOLDER
    session.flush()


def core_studio(session: Session) -> Studio | None:
    """The core studio (decision 2026-12-05): the operator's; its price list is the base layer of
    every other studio's and the only one of "Мой ремонт". None — not set yet."""
    return session.scalar(select(Studio).where(Studio.core))


def set_core(session: Session, studio: Studio, user: AppUser | None = None) -> None:
    """Make the studio the core one; the previous core studio stops being it (one at a time, a
    partial unique index). Only a firm (kind studio): "Мой ремонт" and "no owner" have no price
    page."""
    if studio.kind != "studio":
        raise AccessError(f"главной может быть только студия, а «{studio.name}» — {studio.kind}")
    if studio.core:
        return
    session.execute(update(Studio).where(Studio.core).values(core=False))
    session.flush()
    studio.core = True
    session.flush()
    audit(session, "studio_core", user=user, payload={"studio": str(studio.id)})


def unowned_studio(session: Session) -> Studio:
    """The "no owner" studio (one per database, no members): projects written from the command line
    before the owner logged in end up here (`access code`, `access link` without --owner). When
    the owner (SHTROBA_OWNER) logs in, adopt_folders moves them to the owner."""
    studio = session.scalar(select(Studio).where(Studio.kind == UNOWNED_KIND))
    if studio is None:
        studio = Studio(name="Без владельца", kind=UNOWNED_KIND, folder=ROOT_FOLDER)
        session.add(studio)
        session.flush()
    return studio


def create_project_unowned(session: Session, name: str, slug: str) -> Project:
    """Project row without an owner, so an access code can be issued before the owner logs in."""
    studio = unowned_studio(session)
    if project_by_slug(session, slug, studio) is not None:
        raise AccessError(f"проект {slug} уже в базе")
    project = Project(studio_id=studio.id, name=name, slug=slug)
    session.add(project)
    session.flush()
    audit(session, "project_create", project=project, payload={"unowned": True})
    return project


def create_project_for(session: Session, user: AppUser, name: str, slug: str) -> Project:
    """New project in the user's own studio; a client may have only one project."""
    studio = own_studio(session, user)
    if studio is None:
        raise AccessError("сначала выберите тип учётной записи")
    if user.account_type == "client" and client_projects(session, user) >= 1:
        raise AccessError("у хозяина квартиры — один проект")
    project = Project(studio_id=studio.id, name=name, slug=slug)
    session.add(project)
    session.flush()
    audit(session, "project_create", user=user, project=project)
    return project


def adopt_folders(
    session: Session, owner: str, slugs: Collection[str]
) -> tuple[list[str], str | None]:
    """Project folders in the viewer root without a database row and "no owner" projects
    (create_project_unowned, also in the root) move into the owner's studio, which takes the root
    (claim_root). The owner is `SHTROBA_OWNER`, an e-mail or a phone "+380…"; called on login,
    `api/auth.Auth._adopt`. Calling it again changes nothing. Returns the linked slugs and the
    reason if linking is impossible: the owner has not logged in yet, has not chosen an account
    type, has "Мой ремонт" with its single project, or the root belongs to another studio."""
    owner = owner.strip().lower()
    user = session.scalar(
        select(AppUser).where(or_(func.lower(AppUser.email) == owner, AppUser.phone == owner))
    )
    if user is None:
        return [], f"нет пользователя {owner} — пусть сначала войдёт"
    studio = own_studio(session, user)
    if studio is None:
        return [], f"{owner} ещё не выбрал тип учётной записи"
    taken = set(session.scalars(select(Project.slug).where(Project.slug.in_(list(slugs)))))
    new = sorted(set(slugs) - taken)
    unowned = session.scalars(
        select(Project)
        .join(Studio, Studio.id == Project.studio_id)
        .where(Studio.kind == UNOWNED_KIND, Project.slug.in_(list(slugs)))
        .order_by(Project.slug)
    ).all()
    if not new and not unowned:
        return [], None
    try:
        claim_root(session, studio)
    except AccessError as exc:
        return [], str(exc)
    linked: list[str] = []
    for slug in new:
        try:
            create_project_for(session, user, slug, slug)
        except AccessError as exc:
            return linked, str(exc)
        linked.append(slug)
    for project in unowned:
        if user.account_type == "client" and client_projects(session, user) >= 1:
            return linked, "у хозяина квартиры — один проект"
        project.studio_id = studio.id
        session.flush()
        audit(session, "project_adopt", user=user, project=project)
        linked.append(project.slug or project.name)
    return linked, None
