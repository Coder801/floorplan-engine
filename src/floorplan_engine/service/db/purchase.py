"""Material purchase (decision 2026-12-21, docs/purchasing.md): what to buy for the electrical
work tasks, which product, who buys and what is bought.

The need is not stored: it is the material lines of the current work plan's electrical tasks
(fact ?? plan), summed by the line key (a line without one — by its title and unit). A task added
after the approval that the client has not agreed to yet does not count. The product is layered
field by field: the project's own (purchase_item.product) over the studio catalog over the core
studio's (studio_product); the reserve — project, studio, core, then the default group of the core
(electrical/purchase.py), which also rounds up to whole packs. purchase_item rows hold only what
people changed: a material nobody touched is a row of the need and the catalog alone.
"""

from __future__ import annotations

from collections.abc import Mapping
from dataclasses import dataclass, field
from typing import Any, Literal

from sqlalchemy import select
from sqlalchemy.orm import Session

from floorplan_engine.electrical.estimate import default_name
from floorplan_engine.electrical.estimate.items import LINES, WORK_PREFIX, split_key
from floorplan_engine.electrical.purchase import MAX_RESERVE, load_reserves, to_buy
from floorplan_engine.service.db import access as acc
from floorplan_engine.service.db.models import (
    Project,
    PurchaseItem,
    StudioProduct,
    WorkPlan,
)
from floorplan_engine.service.db.work import (
    Actor,
    WorkError,
    audit,
    current_plan,
    money_field,
    number_field,
    text_field,
)

DOMAIN = "electrical"  # only electrical for now (decision 2026-12-21)
BUYERS = ("studio", "client")
STATUSES = ("needed", "ordered", "bought", "on_site")
CLIENT_STATUSES = ("needed", "ordered", "bought")  # the client does not confirm the site
TEXT_FIELDS: dict[str, int] = {
    "title": 300,
    "brand": 100,
    "article": 100,
    "url": 2000,
    "shop": 100,
    "pack_label": 40,
}
PRODUCT_FIELDS = (*TEXT_FIELDS, "pack_qty")
MANUAL = "~"  # key of a task line without one: "~title|unit"
Source = Literal["project", "studio", "core", "none"]


# --- Product ------------------------------------------------------------------------------


def parse_product(data: object, where: str) -> dict[str, Any]:
    """A product from a request: only the fields set; unknown fields, a link that is not
    http(s), a pack that is not a whole number above 0 — 422 with the field path."""
    if not isinstance(data, Mapping):
        raise WorkError(f"{where}: нужен объект с полями товара", 422)
    out: dict[str, Any] = {}
    for name, value in data.items():
        path = f"{where}.{name}"
        if name == "pack_qty":
            if value is None:
                continue
            if isinstance(value, bool) or not isinstance(value, int) or value < 1:
                raise WorkError(f"{path}: в упаковке целое число больше 0", 422)
            out[name] = value
        elif name in TEXT_FIELDS:
            text = text_field("" if value is None else value, path, TEXT_FIELDS[name])
            if name == "url" and text and not text.startswith(("http://", "https://")):
                raise WorkError(f"{path}: нужна ссылка http(s)://…", 422)
            if text:
                out[name] = text
        else:
            raise WorkError(f"{path}: нет такого поля товара", 422)
    return out


def reserve_field(value: object, where: str) -> float | None:
    number = number_field(value, where)
    if number is not None and number > MAX_RESERVE:
        raise WorkError(f"{where}: запас от 0 до {MAX_RESERVE}", 422)
    return number


def product_of(row: StudioProduct | None) -> dict[str, Any]:
    if row is None:
        return {}
    values = {name: getattr(row, name) for name in PRODUCT_FIELDS}
    return {k: v for k, v in values.items() if v not in ("", None)}


@dataclass(frozen=True)
class Catalog:
    """The product layers a project sees: its studio's rows and the core studio's."""

    studio: dict[str, StudioProduct]
    core: dict[str, StudioProduct]

    def product(self, key: str, own: Mapping[str, Any]) -> tuple[dict[str, Any], Source]:
        merged = {**product_of(self.core.get(key)), **product_of(self.studio.get(key)), **own}
        source: Source = (
            "project"
            if own
            else "studio"
            if product_of(self.studio.get(key))
            else "core"
            if product_of(self.core.get(key))
            else "none"
        )
        return merged, source

    def reserve(self, key: str) -> float | None:
        for layer in (self.studio, self.core):
            row = layer.get(key)
            if row is not None and row.reserve is not None:
                return row.reserve
        return None


def studio_rows(session: Session, studio_id: Any) -> dict[str, StudioProduct]:
    rows = session.scalars(select(StudioProduct).where(StudioProduct.studio_id == studio_id))
    return {r.key: r for r in rows}


def catalog_of(session: Session, project: Project) -> Catalog:
    core = acc.core_studio(session)
    core_rows = studio_rows(session, core.id) if core is not None else {}
    if core is not None and core.id == project.studio_id:
        return Catalog({}, core_rows)
    return Catalog(studio_rows(session, project.studio_id), core_rows)


# --- Need and rows ------------------------------------------------------------------------


@dataclass
class Need:
    key: str
    title: str
    unit: str
    qty: float = 0.0
    price: float | None = None
    included: set[bool] = field(default_factory=set)  # materials_included of its tasks
    by_task: list[dict[str, Any]] = field(default_factory=list)


def line_key(key: str, title: str, unit: str) -> str:
    return key or f"{MANUAL}{title}|{unit}"


def needs(plan: WorkPlan | None) -> dict[str, Need]:
    """Material need of the plan's electrical tasks by key, in task and line order."""
    out: dict[str, Need] = {}
    if plan is None:
        return out
    for task in plan.tasks:
        if task.domain != DOMAIN or (task.extra and task.status == "proposed"):
            continue
        for line in task.lines:
            if line.kind != "material":
                continue
            key = line_key(line.key, line.title, line.unit)
            need = out.setdefault(key, Need(key, line.title, line.unit))
            qty = line.fact_qty if line.fact_qty is not None else line.plan_qty
            need.qty += qty
            need.price = need.price if need.price is not None else line.price
            need.included.add(task.materials_included)
            need.by_task.append({"task_id": str(task.id), "title": task.title, "qty": qty})
    for need in out.values():
        need.qty = round(need.qty, 3)  # float sums of 0.1 m lines
    return out


def is_material(key: str) -> bool:
    base = split_key(key)[0]
    return base in LINES and not base.startswith(WORK_PREFIX)


def items_of(session: Session, project: Project) -> list[PurchaseItem]:
    return list(
        session.scalars(
            select(PurchaseItem)
            .where(PurchaseItem.project_id == project.id)
            .order_by(PurchaseItem.position, PurchaseItem.updated_at)
        )
    )


def shown_status(item: PurchaseItem | None, buy: float) -> str:
    """The stored status; needed or ordered with everything bought — bought."""
    status = item.status if item is not None else "needed"
    bought = (item.bought_qty or 0.0) if item is not None else 0.0
    if status in ("needed", "ordered") and buy > 0 and bought >= buy:
        return "bought"
    return status


def common(item: PurchaseItem | None, product: dict[str, Any], source: Source) -> dict[str, Any]:
    return {
        "product": product,
        "product_source": source,
        "bought_qty": item.bought_qty if item is not None else None,
        "bought_price": item.bought_price if item is not None else None,
        "note": item.note if item is not None else "",
    }


def row_json(
    need: Need, item: PurchaseItem | None, catalog: Catalog, buyer_default: str, mixed: bool
) -> dict[str, Any]:
    own = item.product if item is not None else {}
    product, source = catalog.product(need.key, own)
    reserve = item.reserve if item is not None and item.reserve is not None else None
    if reserve is None:
        reserve = catalog.reserve(need.key)
    if reserve is None:
        reserve = load_reserves().reserve(need.key)
    bought = to_buy(need.qty, need.unit, reserve, product.get("pack_qty"))
    left = max(bought.to_buy - ((item.bought_qty or 0.0) if item is not None else 0.0), 0.0)
    return {
        "key": need.key,
        "title": need.title,
        "unit": need.unit,
        "need": need.qty,
        "reserve": reserve,
        "with_reserve": bought.with_reserve,
        "pack_qty": bought.pack_qty,
        "packs": bought.packs,
        "to_buy": bought.to_buy,
        "left": round(left, 3),
        "status": shown_status(item, bought.to_buy),
        "buyer": item.buyer if item is not None and item.buyer else buyer_default,
        "mixed": mixed,
        "price": need.price,
        "by_task": need.by_task,
        **common(item, product, source),
    }


def extra_json(item: PurchaseItem, catalog: Catalog) -> dict[str, Any]:
    product, source = catalog.product("", item.product)
    qty = item.extra_qty or 0.0
    return {
        "id": str(item.id),
        "title": item.title,
        "unit": item.unit,
        "qty": qty,
        "status": shown_status(item, qty),
        "buyer": item.buyer or "studio",
        **common(item, product, source),
    }


def state(session: Session, project: Project) -> dict[str, Any]:
    """GET /purchase: the rows of the need (with stored ones whose material left the need but
    something was bought or marked), the extra materials."""
    plan = current_plan(session, project)
    catalog = catalog_of(session, project)
    items = items_of(session, project)
    stored = {i.key: i for i in items if not i.extra and i.key is not None}
    need = needs(plan)
    for key, item in stored.items():
        if key not in need and (item.bought_qty or item.status != "needed"):
            unit = item.unit or (LINES[split_key(key)[0]][1] if is_material(key) else "")
            need[key] = Need(key, item.title or key, unit)
    rows = []
    for n in need.values():
        mixed = len(n.included) > 1
        default = "studio" if n.included == {True} else "client" if n.included else "studio"
        rows.append(row_json(n, stored.get(n.key), catalog, default, mixed))
    return {
        "domain": DOMAIN,
        "plan_state": plan.state if plan is not None else None,
        "currency": plan.currency if plan is not None else "",
        "rows": rows,
        "extra": [extra_json(i, catalog) for i in items if i.extra],
    }


# --- Edits --------------------------------------------------------------------------------


def need_row(session: Session, project: Project, key: str) -> dict[str, Any]:
    for row in state(session, project)["rows"]:
        if row["key"] == key:
            return dict(row)
    raise WorkError(f"нет материала {key} в закупке", 404)


def side_of(actor: Actor) -> str:
    """Whose edits: the studio (all), the client (rows they buy), the installer (the site)."""
    if actor.can("purchase_manage"):
        return "studio"
    if actor.can("purchase_mark"):
        return "client"
    if actor.can("purchase_site"):
        return "installer"
    raise WorkError("нет права на это действие", 403)


ALLOWED = {
    "studio": {"product", "buyer", "reserve", "status", "bought_qty", "bought_price", "note"},
    "client": {"product", "status", "bought_qty", "bought_price", "note"},
    "installer": {"status", "note"},
}


def apply(item: PurchaseItem, data: Mapping[str, Any], side: str, where: str = "") -> None:
    """Fields of a row edit, checked by the side; a field the side may not change — 403."""
    for name in data:
        if name not in ALLOWED[side]:
            known = ALLOWED["studio"] | {"title", "unit", "qty"}
            if name not in known:
                raise WorkError(f"{where}{name}: нет такого поля", 422)
            if name in ALLOWED["studio"]:
                raise WorkError(f"{where}{name}: это поле правит студия", 403)
    if "product" in data:
        value = data["product"]
        item.product = {} if value is None else parse_product(value, f"{where}product")
    if "buyer" in data:
        if data["buyer"] not in (*BUYERS, None):
            raise WorkError(f"{where}buyer: studio или client", 422)
        item.buyer = data["buyer"]
    if "reserve" in data:
        item.reserve = reserve_field(data["reserve"], f"{where}reserve")
    if "status" in data:
        allowed = {"studio": STATUSES, "client": CLIENT_STATUSES, "installer": ("on_site",)}[side]
        if data["status"] not in allowed:
            raise WorkError(f"{where}status: одно из {', '.join(allowed)}", 422)
        item.status = data["status"]
    if "bought_qty" in data:
        item.bought_qty = number_field(data["bought_qty"], f"{where}bought_qty")
    if "bought_price" in data:
        item.bought_price = money_field(data["bought_price"], f"{where}bought_price")
    if "note" in data:
        item.note = text_field("" if data["note"] is None else data["note"], f"{where}note", 1000)


def snapshot(item: PurchaseItem) -> dict[str, Any]:
    names = ("product", "reserve", "buyer", "status", "bought_qty", "bought_price", "note")
    return {n: getattr(item, n) for n in names}


def edit_row(
    session: Session, project: Project, key: str, data: Mapping[str, Any], actor: Actor
) -> dict[str, Any]:
    """PATCH /purchase/items/{key}: the row of a material of the need."""
    side = side_of(actor)
    row = need_row(session, project, key)
    if side == "client" and row["buyer"] != "client":
        raise WorkError("этот материал покупает студия", 403)
    item = session.scalar(
        select(PurchaseItem).where(PurchaseItem.project_id == project.id, PurchaseItem.key == key)
    )
    if item is None:
        item = PurchaseItem(project_id=project.id, key=key, extra=False, product={})
        item.title, item.unit, item.status, item.note = row["title"], row["unit"], "needed", ""
        session.add(item)
    before = snapshot(item)
    apply(item, data, side)
    item.updated_by = actor.user_id
    session.flush()
    audit(session, actor, project, "purchase_edit", {"key": key, "before": before,
          "after": snapshot(item)})  # fmt: skip
    return need_row(session, project, key)


def extra_of(session: Session, project: Project, item_id: str) -> PurchaseItem:
    for item in items_of(session, project):
        if item.extra and str(item.id) == item_id:
            return item
    raise WorkError("нет такого дополнительного материала", 404)


def add_extra(
    session: Session, project: Project, data: Mapping[str, Any], actor: Actor
) -> PurchaseItem:
    """POST /purchase/extra: the studio's, or the client's own (buyer client)."""
    side = side_of(actor)
    if side == "installer":
        raise WorkError("дополнительные материалы добавляют студия и заказчик", 403)
    qty = number_field(data.get("qty"), "qty", nullable=False)
    position = 1 + max((i.position for i in items_of(session, project) if i.extra), default=-1)
    item = PurchaseItem(
        project_id=project.id,
        key=None,
        extra=True,
        position=position,
        title=text_field(data.get("title"), "title", 300, required=True),
        unit=text_field(data.get("unit", ""), "unit", 20),
        extra_qty=qty,
        product={},
        status="needed",
        note="",
        buyer="client" if side == "client" else "studio",
    )
    rest = {k: v for k, v in data.items() if k not in ("title", "unit", "qty")}
    if side == "client":
        rest.pop("buyer", None)
    apply(item, rest, side)
    item.updated_by = actor.user_id
    session.add(item)
    session.flush()
    audit(session, actor, project, "purchase_extra", {"id": str(item.id), "title": item.title})
    return item


def edit_extra(
    session: Session, project: Project, item_id: str, data: Mapping[str, Any], actor: Actor
) -> PurchaseItem:
    side = side_of(actor)
    item = extra_of(session, project, item_id)
    if side == "client" and item.buyer != "client":
        raise WorkError("этот материал покупает студия", 403)
    rest = dict(data)
    if "title" in rest:
        if side == "installer":
            raise WorkError("title: это поле правит студия", 403)
        item.title = text_field(rest.pop("title"), "title", 300, required=True)
    if "unit" in rest:
        if side == "installer":
            raise WorkError("unit: это поле правит студия", 403)
        item.unit = text_field(rest.pop("unit"), "unit", 20)
    if "qty" in rest:
        if side == "installer":
            raise WorkError("qty: это поле правит студия", 403)
        item.extra_qty = number_field(rest.pop("qty"), "qty", nullable=False)
    if side == "client":
        rest.pop("buyer", None)
    before = snapshot(item)
    apply(item, rest, side)
    item.updated_by = actor.user_id
    session.flush()
    audit(session, actor, project, "purchase_edit", {"id": item_id, "before": before,
          "after": snapshot(item)})  # fmt: skip
    return item


def delete_extra(session: Session, project: Project, item_id: str, actor: Actor) -> None:
    side = side_of(actor)
    item = extra_of(session, project, item_id)
    if side == "installer" or (side == "client" and item.buyer != "client"):
        raise WorkError("удалить может студия или заказчик — свой материал", 403)
    audit(session, actor, project, "purchase_extra_delete", {"id": item_id, "title": item.title})
    session.delete(item)
    session.flush()


def to_catalog(session: Session, project: Project, key: str, actor: Actor) -> dict[str, Any]:
    """POST /purchase/items/{key}/to-catalog: the project's own product and reserve become the
    studio's catalog row ("for all projects"), the project row goes back to the catalog."""
    actor.need("purchase_manage")
    if not is_material(key):
        raise WorkError(f"{key}: в каталог — только материалы сметы", 422)
    item = session.scalar(
        select(PurchaseItem).where(PurchaseItem.project_id == project.id, PurchaseItem.key == key)
    )
    if item is None or (not item.product and item.reserve is None):
        raise WorkError("у материала нет своего товара в проекте", 409)
    save_catalog(session, project.studio_id, {key: {**item.product, "reserve": item.reserve}})
    item.product, item.reserve = {}, None
    session.flush()
    audit(session, actor, project, "purchase_to_catalog", {"key": key})
    return need_row(session, project, key)


# --- Studio catalog -----------------------------------------------------------------------


def catalog_entry(row: StudioProduct | None) -> dict[str, Any] | None:
    if row is None:
        return None
    return {**product_of(row), "reserve": row.reserve}


def catalog_page(session: Session, studio_id: Any) -> dict[str, Any]:
    """GET /api/catalog: the studio's own products over the core studio's (base), by key."""
    core = acc.core_studio(session)
    is_core = core is not None and studio_id == core.id
    own = studio_rows(session, studio_id) if studio_id is not None else {}
    base = studio_rows(session, core.id) if core is not None and not is_core else {}
    if studio_id is None and core is not None:  # a superuser outside a studio: the core list
        own, is_core = studio_rows(session, core.id), True
    rows = []
    for key in sorted(own.keys() | base.keys()):
        material = is_material(key)
        unit = LINES[split_key(key)[0]][1] if material else ""
        names = {lang: default_name(key, lang) if material else "" for lang in ("ru", "uk")}
        rows.append(
            {
                "key": key,
                "names": names,
                "unit": unit,
                "own": catalog_entry(own.get(key)),
                "base": catalog_entry(base.get(key)),
            }
        )
    return {"core": is_core, "rows": rows, "editable": studio_id is not None}


def save_catalog(session: Session, studio_id: Any, items: object) -> None:
    """POST /api/catalog {items: {key: product | null}}: null removes the studio's own row (back
    to the core one). All or nothing: the first error — 422 with the field path."""
    if not isinstance(items, Mapping):
        raise WorkError("items: нужен объект ключ → товар", 422)
    rows = studio_rows(session, studio_id)
    parsed: dict[str, tuple[dict[str, Any], float | None] | None] = {}
    for key, value in items.items():
        where = f"items.{key}"
        if not isinstance(key, str) or not is_material(key):
            raise WorkError(f"{where}: нет такого материала в смете", 422)
        if value is None:
            parsed[key] = None
            continue
        if not isinstance(value, Mapping):
            raise WorkError(f"{where}: нужен объект с полями товара", 422)
        product = parse_product({k: v for k, v in value.items() if k != "reserve"}, where)
        parsed[key] = (product, reserve_field(value.get("reserve"), f"{where}.reserve"))
    for key, entry in parsed.items():
        row = rows.get(key)
        if entry is None:
            if row is not None:
                session.delete(row)
            continue
        product, reserve = entry
        if row is None:
            row = StudioProduct(studio_id=studio_id, key=key)
            session.add(row)
        for name in PRODUCT_FIELDS:
            setattr(row, name, product.get(name, None if name == "pack_qty" else ""))
        row.reserve = reserve
    session.flush()


# --- Export -------------------------------------------------------------------------------


def export_rows(data: Mapping[str, Any], buyer: str | None) -> list[list[Any]]:
    """Rows of the shop list: what to buy now (left), the product, the link."""
    out: list[list[Any]] = []
    for row in data["rows"]:
        if buyer and row["buyer"] != buyer:
            continue
        out.append(_export(row, row["to_buy"], row["left"], row["packs"]))
    for row in data["extra"]:
        if buyer and row["buyer"] != buyer:
            continue
        left = max(row["qty"] - (row["bought_qty"] or 0.0), 0.0)
        out.append(_export(row, row["qty"], left, None))
    return out


def _export(row: Mapping[str, Any], buy: float, left: float, packs: int | None) -> list[Any]:
    p = row["product"]
    pack = f"{packs} × {p['pack_qty']}" if packs is not None and p.get("pack_qty") else ""
    return [
        p.get("title") or row["title"],
        p.get("brand", ""),
        p.get("article", ""),
        row["unit"],
        buy,
        pack,
        left,
        row["buyer"],
        p.get("shop", ""),
        p.get("url", ""),
    ]


EXPORT_HEAD = (
    "Товар",
    "Бренд",
    "Артикул",
    "Од.",
    "К покупке",
    "Упаковок",
    "Осталось купить",
    "Покупает",
    "Магазин",
    "Ссылка",
)
