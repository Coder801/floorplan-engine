"""Material purchase (service/db/purchase.py, api/purchase.py; docs/purchasing.md): the need is
the material lines of the electrical tasks, the product is layered project → studio → core, the
reserve and packs come from the core, each side edits only its own."""

from __future__ import annotations

import csv
import io
import uuid
from pathlib import Path
from typing import Any

import pytest
from openpyxl import load_workbook
from sqlalchemy.orm import Session

from floorplan_engine.service.api.auth import Auth
from floorplan_engine.service.db import access as acc
from floorplan_engine.service.db import purchase, repositories, work
from floorplan_engine.service.db.models import Project
from floorplan_engine.service.objects import LocalObjectStore
from tests.service.conftest import World
from tests.service.test_work import _client, api  # noqa: F401  (pytest fixture)

API = tuple[Auth, LocalObjectStore, dict[str, Any]]


@pytest.fixture
def world(db: Session, tmp_path: Path) -> World:
    w = World(db, tmp_path)
    w.approved()
    return w


def _row(w: World, key: str) -> dict[str, Any]:
    return next(r for r in purchase.state(w.db, w.project)["rows"] if r["key"] == key)


def test_need_from_the_electrical_tasks_with_reserve(world: World) -> None:
    data = purchase.state(world.db, world.project)
    assert data["plan_state"] == "approved" and data["currency"] == "грн"
    assert [r["key"] for r in data["rows"]] == ["socket_box", "cable.3x1.5"]
    cable = _row(world, "cable.3x1.5")
    assert (cable["need"], cable["reserve"], cable["to_buy"], cable["packs"]) == (
        110.0, 0.10, 121.0, None
    )  # fmt: skip
    assert cable["by_task"][0]["title"] == "Прокладка кабеля"
    assert (cable["status"], cable["buyer"], cable["mixed"]) == ("needed", "studio", False)
    assert cable["product_source"] == "none" and data["extra"] == []


def test_no_plan_no_rows(db: Session, tmp_path: Path) -> None:
    w = World(db, tmp_path)
    assert purchase.state(db, w.project) == {
        "domain": "electrical", "plan_state": None, "currency": "", "rows": [], "extra": [],
    }  # fmt: skip


def test_fact_counts_and_buyer_follows_materials_included(world: World) -> None:
    plan = world.plan()
    plan.tasks[1].lines[1].fact_qty = 200.0
    plan.tasks[1].materials_included = False
    world.db.flush()
    cable = _row(world, "cable.3x1.5")
    assert (cable["need"], cable["to_buy"], cable["buyer"]) == (200.0, 220.0, "client")


def test_product_layers_and_packs(world: World) -> None:
    core = repositories.create_studio(world.db, "Главная")
    acc.set_core(world.db, core)
    purchase.save_catalog(
        world.db,
        core.id,
        {"cable.3x1.5": {"title": "ВВГ", "url": "https://a.ua/c", "pack_qty": 100}},
    )
    row = _row(world, "cable.3x1.5")
    assert row["product_source"] == "core" and (row["packs"], row["to_buy"]) == (2, 200.0)
    purchase.save_catalog(
        world.db, world.project.studio_id, {"cable.3x1.5": {"brand": "Одескабель"}}
    )
    row = _row(world, "cable.3x1.5")
    assert row["product_source"] == "studio"
    assert row["product"] == {"title": "ВВГ", "url": "https://a.ua/c", "pack_qty": 100,
                              "brand": "Одескабель"}  # fmt: skip
    purchase.edit_row(world.db, world.project, "cable.3x1.5",
                      {"product": {"article": "A-1"}}, world.owner)  # fmt: skip
    row = _row(world, "cable.3x1.5")
    assert row["product_source"] == "project" and row["product"]["article"] == "A-1"
    assert row["product"]["brand"] == "Одескабель"  # the rest still from the catalog
    # Back to the catalog: the project's own product goes into the studio row
    purchase.to_catalog(world.db, world.project, "cable.3x1.5", world.owner)
    row = _row(world, "cable.3x1.5")
    assert row["product_source"] == "studio" and row["product"]["article"] == "A-1"
    page = purchase.catalog_page(world.db, world.project.studio_id)
    [entry] = page["rows"]
    assert entry["own"]["article"] == "A-1" and entry["base"]["title"] == "ВВГ"
    assert entry["names"]["ru"].startswith("Кабель") and "1,5" in entry["names"]["ru"]


def test_reserve_by_project_over_catalog(world: World) -> None:
    world.plan().tasks[0].lines[1].unit = "шт"  # the test draft writes every line in metres
    world.db.flush()
    purchase.save_catalog(world.db, world.project.studio_id, {"socket_box": {"reserve": 0.2}})
    assert _row(world, "socket_box")["to_buy"] == 5  # 4 × 1.2 = 4.8 → 5
    purchase.edit_row(world.db, world.project, "socket_box", {"reserve": 0}, world.owner)
    assert _row(world, "socket_box")["to_buy"] == 4


def test_bought_sets_the_status_and_what_is_left(world: World) -> None:
    purchase.edit_row(world.db, world.project, "cable.3x1.5", {"bought_qty": 100}, world.owner)
    row = _row(world, "cable.3x1.5")
    assert (row["status"], row["left"]) == ("needed", 21.0)
    purchase.edit_row(world.db, world.project, "cable.3x1.5", {"bought_qty": 121}, world.owner)
    assert _row(world, "cable.3x1.5")["status"] == "bought"


def test_sides(world: World) -> None:
    key = "cable.3x1.5"
    with pytest.raises(work.WorkError, match="покупает студия"):
        purchase.edit_row(world.db, world.project, key, {"bought_qty": 1}, world.client)
    purchase.edit_row(world.db, world.project, key, {"buyer": "client"}, world.owner)
    marked = {"status": "ordered", "product": {"url": "https://shop.ua/x"}}
    purchase.edit_row(world.db, world.project, key, marked, world.code)
    with pytest.raises(work.WorkError, match="reserve: это поле правит студия"):
        purchase.edit_row(world.db, world.project, key, {"reserve": 0.2}, world.client)
    with pytest.raises(work.WorkError, match="status: одно из"):
        purchase.edit_row(world.db, world.project, key, {"status": "on_site"}, world.client)
    purchase.edit_row(world.db, world.project, key, {"status": "on_site"}, world.installer)
    with pytest.raises(work.WorkError, match="bought_qty: это поле правит студия"):
        purchase.edit_row(world.db, world.project, key, {"bought_qty": 5}, world.installer)
    with pytest.raises(work.WorkError, match="нет права"):
        purchase.edit_row(world.db, world.project, key, {"note": "x"}, world.viewer)
    assert _row(world, key)["status"] == "on_site"


@pytest.mark.parametrize(
    ("product", "message"),
    [
        ({"url": "shop.ua"}, "product.url: нужна ссылка"),
        ({"pack_qty": 0}, "product.pack_qty: в упаковке целое"),
        ({"pack_qty": 2.5}, "product.pack_qty"),
        ({"colour": "red"}, "product.colour: нет такого поля"),
    ],
)
def test_bad_product(world: World, product: dict[str, Any], message: str) -> None:
    with pytest.raises(work.WorkError, match=message):
        purchase.edit_row(world.db, world.project, "socket_box", {"product": product}, world.owner)


def test_unknown_material_and_catalog_errors(world: World) -> None:
    with pytest.raises(work.WorkError, match="нет материала nope в закупке"):
        purchase.edit_row(world.db, world.project, "nope", {"note": "x"}, world.owner)
    sid = world.project.studio_id
    for items, message in (
        ({"work.cable": {}}, "items.work.cable: нет такого материала"),
        ({"socket_box": {"reserve": 0.9}}, "items.socket_box.reserve: запас от 0"),
        ({"socket_box": "x"}, "items.socket_box: нужен объект"),
    ):
        with pytest.raises(work.WorkError, match=message):
            purchase.save_catalog(world.db, sid, items)
    purchase.save_catalog(world.db, sid, {"socket_box": {"title": "Hager"}})
    purchase.save_catalog(world.db, sid, {"socket_box": None})
    assert purchase.catalog_page(world.db, sid)["rows"] == []


def test_extra_materials(world: World) -> None:
    item = purchase.add_extra(world.db, world.project, {"title": "Гипс", "unit": "шт", "qty": 2},
                              world.owner)  # fmt: skip
    mine = purchase.add_extra(world.db, world.project, {"title": "Свёрла", "qty": 1}, world.client)
    data = purchase.state(world.db, world.project)
    assert [(e["title"], e["buyer"], e["qty"]) for e in data["extra"]] == [
        ("Гипс", "studio", 2.0), ("Свёрла", "client", 1.0)
    ]  # fmt: skip
    with pytest.raises(work.WorkError, match="покупает студия"):
        purchase.edit_extra(world.db, world.project, str(item.id), {"qty": 3}, world.client)
    purchase.edit_extra(world.db, world.project, str(mine.id), {"bought_qty": 1}, world.client)
    assert purchase.state(world.db, world.project)["extra"][1]["status"] == "bought"
    with pytest.raises(work.WorkError, match="добавляют студия и заказчик"):
        purchase.add_extra(world.db, world.project, {"title": "x", "qty": 1}, world.installer)
    purchase.delete_extra(world.db, world.project, str(mine.id), world.client)
    assert len(purchase.state(world.db, world.project)["extra"]) == 1


def test_bought_material_stays_after_it_leaves_the_need(world: World) -> None:
    purchase.edit_row(world.db, world.project, "socket_box", {"bought_qty": 5}, world.owner)
    plan = world.plan()
    plan.tasks[0].lines = [ln for ln in plan.tasks[0].lines if ln.key != "socket_box"]
    world.db.flush()
    row = _row(world, "socket_box")
    assert (row["need"], row["to_buy"], row["bought_qty"], row["unit"]) == (0.0, 0.0, 5.0, "м")


def test_rights() -> None:
    assert acc.CAN["purchase_manage"] == {"owner", "designer", "superuser"}
    assert acc.CAN["purchase_mark"] == {"client", "client_code"}
    assert acc.CAN["purchase_site"] == {"installer"}


def test_api(api: API, tmp_path: Path) -> None:  # noqa: F811
    auth, _, tokens = api
    pid = tokens["id"]
    owner = _client(api, tmp_path, "a")
    assert owner.post(f"/api/projects/{pid}/work/plan").status_code == 200
    state = owner.get(f"/api/projects/{pid}/purchase").json()
    assert state["side"] == "studio" and state["plan_state"] == "draft"
    assert state["rows"], "the test project has electrical materials"
    key = state["rows"][0]["key"]
    edited = owner.patch(f"/api/projects/{pid}/purchase/items/{key}",
                         json={"product": {"title": "Товар", "url": "https://x.ua"}})  # fmt: skip
    assert edited.status_code == 200 and edited.json()["product"]["title"] == "Товар"
    bad = owner.patch(f"/api/projects/{pid}/purchase/items/{key}", json={"buyer": "x"})
    assert bad.status_code == 422 and "buyer" in bad.json()["detail"]
    assert (
        owner.post(f"/api/projects/{pid}/purchase/to-catalog", json={"key": key}).status_code == 200
    )
    extra = owner.post(f"/api/projects/{pid}/purchase/extra", json={"title": "Гипс", "qty": 2})
    assert extra.status_code == 200
    xlsx = owner.get(f"/api/projects/{pid}/purchase.xlsx")
    assert xlsx.status_code == 200
    sheet = load_workbook(io.BytesIO(xlsx.content)).active
    assert sheet is not None and sheet["A1"].value == "Товар" and sheet["A2"].value == "Товар"
    text = owner.get(f"/api/projects/{pid}/purchase.csv?buyer=client").content.decode("utf-8-sig")
    assert next(csv.reader(io.StringIO(text)))[0] == "Товар"
    assert owner.get(f"/api/projects/{pid}/purchase.pdf").status_code == 404
    client = _client(api, tmp_path, "client")
    assert client.get(f"/api/projects/{pid}/purchase").json()["side"] == "client"
    refused = client.patch(f"/api/projects/{pid}/purchase/items/{key}", json={"bought_qty": 1})
    assert refused.status_code == 403
    assert (
        _client(api, tmp_path, "view").get(f"/api/projects/{pid}/purchase").json()["side"] is None
    )
    # The catalog: the studio sees and edits its own; the installer — like the price page, 403
    page = owner.get("/api/catalog").json()
    assert page["editable"] and [r["key"] for r in page["rows"]] == [key]
    saved = owner.post("/api/catalog", json={"items": {key: None}})
    assert saved.status_code == 200 and saved.json()["rows"] == []
    assert owner.post("/api/catalog", json={"items": {"nope": {}}}).status_code == 422
    assert _client(api, tmp_path, "inst").get("/api/catalog").status_code == 403
    # The function off: no purchase either
    with auth.db() as db:
        project = db.get(Project, uuid.UUID(pid))
        assert project is not None
        project.services = ["electrical"]
    assert owner.get(f"/api/projects/{pid}/purchase").status_code == 404
