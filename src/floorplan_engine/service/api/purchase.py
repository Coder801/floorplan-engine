"""Material purchase in the viewer (decision 2026-12-21, docs/purchasing.md): the project's list
(/api/projects/{key}/purchase…) and the studio product catalog (/api/catalog). Only with the
database and only when the project's `work` function is on, like the tasks (api/work.py). The
middleware (auth.Auth.check) lets anyone who sees the project through (view) and puts the role
into request.state.role; each edit checks its side by that role (db/purchase.side_of)."""

from __future__ import annotations

import csv
from collections.abc import Callable, Iterator
from contextlib import contextmanager
from io import BytesIO, StringIO
from typing import Annotated, Any

from fastapi import Body, FastAPI, HTTPException, Request
from fastapi.responses import Response
from openpyxl import Workbook
from sqlalchemy.orm import Session

from floorplan_engine.service.api.auth import Auth
from floorplan_engine.service.db import purchase, services, work
from floorplan_engine.service.db.models import Project

XLSX = "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet"


def install_purchase_routes(
    app: FastAPI, auth: Auth, project_of: Callable[[Session, Request, str], Project]
) -> None:
    """The /api/projects/{key}/purchase routes and /api/catalog."""

    @contextmanager
    def acting(request: Request, key: str) -> Iterator[tuple[Session, Project, work.Actor]]:
        with auth.db() as db:
            project = project_of(db, request, key)
            if not services.enabled(project.services, services.WORK):
                raise HTTPException(404, "задачи выключены для проекта")
            actor = work.actor_of(auth.principal(db, request), getattr(request.state, "role", None))
            try:
                yield db, project, actor
            except work.WorkError as exc:
                raise HTTPException(exc.status, str(exc)) from exc

    @app.get("/api/projects/{key}/purchase")
    def purchase_state(request: Request, key: str) -> dict[str, Any]:
        with acting(request, key) as (db, project, actor):
            data = purchase.state(db, project)
            data["side"] = _side(actor)
            return data

    @app.patch("/api/projects/{key}/purchase/items/{item_key:path}")
    def edit_item(
        request: Request, key: str, item_key: str, body: Annotated[dict[str, Any], Body()]
    ) -> dict[str, Any]:
        with acting(request, key) as (db, project, actor):
            return purchase.edit_row(db, project, item_key, body, actor)

    @app.post("/api/projects/{key}/purchase/to-catalog")
    def to_catalog(
        request: Request, key: str, body: Annotated[dict[str, Any], Body()]
    ) -> dict[str, Any]:
        """Body {key}: the material key travels in the body — it may hold a dot or a slash."""
        with acting(request, key) as (db, project, actor):
            item_key = body.get("key")
            if not isinstance(item_key, str):
                raise work.WorkError("key: нужен ключ материала", 422)
            return purchase.to_catalog(db, project, item_key, actor)

    @app.post("/api/projects/{key}/purchase/extra")
    def add_extra(
        request: Request, key: str, body: Annotated[dict[str, Any], Body()]
    ) -> dict[str, Any]:
        with acting(request, key) as (db, project, actor):
            item = purchase.add_extra(db, project, body, actor)
            return purchase.extra_json(item, purchase.catalog_of(db, project))

    @app.patch("/api/projects/{key}/purchase/extra/{item_id}")
    def edit_extra(
        request: Request, key: str, item_id: str, body: Annotated[dict[str, Any], Body()]
    ) -> dict[str, Any]:
        with acting(request, key) as (db, project, actor):
            item = purchase.edit_extra(db, project, item_id, body, actor)
            return purchase.extra_json(item, purchase.catalog_of(db, project))

    @app.delete("/api/projects/{key}/purchase/extra/{item_id}")
    def delete_extra(request: Request, key: str, item_id: str) -> dict[str, bool]:
        with acting(request, key) as (db, project, actor):
            purchase.delete_extra(db, project, item_id, actor)
            return {"deleted": True}

    @app.get("/api/projects/{key}/purchase.{fmt}")
    def export(request: Request, key: str, fmt: str, buyer: str | None = None) -> Response:
        """The shop list: XLSX or CSV; ?buyer=client|studio — only the rows that side buys."""
        if fmt not in ("xlsx", "csv"):
            raise HTTPException(404, f"нет выгрузки .{fmt}: xlsx или csv")
        if buyer not in (None, *purchase.BUYERS):
            raise HTTPException(422, "buyer: studio или client")
        with acting(request, key) as (db, project, _):
            rows = purchase.export_rows(purchase.state(db, project), buyer)
            name = f"purchase-{project.slug or project.id}"
        if fmt == "csv":
            text = StringIO()
            writer = csv.writer(text)
            writer.writerow(purchase.EXPORT_HEAD)
            writer.writerows(rows)
            return Response(
                "\ufeff" + text.getvalue(),  # BOM: Excel opens UTF-8 Cyrillic right
                media_type="text/csv; charset=utf-8",
                headers={"Content-Disposition": f'attachment; filename="{name}.csv"'},
            )
        book = Workbook()
        sheet = book.active
        assert sheet is not None
        sheet.title = "Закупка"
        sheet.append(list(purchase.EXPORT_HEAD))
        for row in rows:
            sheet.append(row)
        out = BytesIO()
        book.save(out)
        return Response(
            out.getvalue(),
            media_type=XLSX,
            headers={"Content-Disposition": f'attachment; filename="{name}.xlsx"'},
        )

    @app.get("/api/catalog")
    def catalog(request: Request) -> dict[str, Any]:
        """The caller's studio catalog over the core studio's (gated like the price page)."""
        with auth.db() as db:
            page = purchase.catalog_page(db, getattr(request.state, "studio_id", None))
            page["editable"] = page["editable"] and bool(
                getattr(request.state, "edit_prices", False)
            )
            return page

    @app.post("/api/catalog")
    def save_catalog(request: Request, body: Annotated[dict[str, Any], Body()]) -> dict[str, Any]:
        studio_id = getattr(request.state, "studio_id", None)
        if not getattr(request.state, "edit_prices", False) or studio_id is None:
            raise HTTPException(403, "каталог правит только студия")
        with auth.db() as db:
            try:
                purchase.save_catalog(db, studio_id, body.get("items"))
            except work.WorkError as exc:
                raise HTTPException(exc.status, str(exc)) from exc
            return purchase.catalog_page(db, studio_id)


def _side(actor: work.Actor) -> str | None:
    """What the caller may edit: studio | client | installer; None — only view."""
    try:
        return purchase.side_of(actor)
    except work.WorkError:
        return None
