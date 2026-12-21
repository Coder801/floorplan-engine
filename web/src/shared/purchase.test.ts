import { describe, expect, it } from "vitest";
import {
  buyParts, byShop, byTask, catalogItems, clientFirst, downloadBuyer, parseQty, parseReserve, partial, productBody, productDraft,
  reservePercent, rightsOf,
} from "./purchase";
import type { PurchaseRow } from "./types";

const row = (over: Partial<PurchaseRow>): PurchaseRow => ({
  key: "k", title: "T", unit: "шт", need: 10, reserve: 0, with_reserve: 10, pack_qty: null, packs: null, to_buy: 10, left: 10,
  status: "needed", buyer: "studio", mixed: false, price: null, by_task: [], product: {}, product_source: "none",
  bought_qty: null, bought_price: null, note: "", ...over,
});

describe("закупка: кто что правит", () => {
  it("студия — всё; в каталог — только свой товар материала сметы", () => {
    const own = rightsOf("studio", { key: "cable.3x2.5", buyer: "client", product_source: "project" });
    expect(own).toMatchObject({ edit: true, product: true, buyer: true, reserve: true, bought: true, toCatalog: true, remove: false });
    expect(own.statuses).toEqual(["needed", "ordered", "bought", "on_site"]);
    expect(rightsOf("studio", { key: "cable.3x2.5", buyer: "studio", product_source: "studio" }).toCatalog).toBe(false);
    expect(rightsOf("studio", { key: "~Своё|шт", buyer: "studio", product_source: "project" }).toCatalog).toBe(false);
    expect(rightsOf("studio", { buyer: "studio", product_source: "project" }, true)).toMatchObject({ reserve: false, extraFields: true, remove: true, toCatalog: false });
  });

  it("заказчик — только свои строки, без «на объекте», покупателя и запаса", () => {
    expect(rightsOf("client", { buyer: "studio", product_source: "none" }).edit).toBe(false);
    const mine = rightsOf("client", { buyer: "client", product_source: "none" });
    expect(mine).toMatchObject({ edit: true, product: true, buyer: false, reserve: false, bought: true, note: true, toCatalog: false });
    expect(mine.statuses).toEqual(["needed", "ordered", "bought"]);
    expect(rightsOf("client", { buyer: "client", product_source: "none" }, true)).toMatchObject({ extraFields: true, remove: true });
  });

  it("монтажник — статус «на объекте» и заметка; без стороны — только просмотр", () => {
    expect(rightsOf("installer", { buyer: "studio", product_source: "none" })).toMatchObject({ edit: true, product: false, bought: false, note: true, statuses: ["on_site"] });
    expect(rightsOf(null, { buyer: "client", product_source: "none" }).edit).toBe(false);
  });
});

describe("закупка: числа и списки", () => {
  it("к покупке — упаковками, если они есть, с подписью упаковки товара", () => {
    expect(buyParts(row({ packs: 5, pack_qty: 100, to_buy: 500, unit: "м", product: { pack_label: "бухт" } })))
      .toEqual({ packs: 5, packLabel: "бухт", total: 500, unit: "м" });
    expect(buyParts(row({ packs: 7, pack_qty: 100, to_buy: 700 })).packLabel).toBeNull();
    expect(buyParts(row({ to_buy: 86 }))).toEqual({ packs: null, packLabel: null, total: 86, unit: "шт" });
  });

  it("частично — что-то куплено и что-то осталось", () => {
    expect(partial(row({ bought_qty: 200, left: 300, status: "ordered" }))).toBe(true);
    expect(partial(row({ bought_qty: null, left: 10 }))).toBe(false);
    expect(partial(row({ bought_qty: 10, left: 0, status: "bought" }))).toBe(false);
  });

  it("по задачам — в порядке плана, строка в каждой своей задаче со своей долей", () => {
    const a = row({ key: "a", by_task: [{ task_id: "t2", title: "Свет", qty: 3 }, { task_id: "t1", title: "Розетки", qty: 7 }] });
    const b = row({ key: "b", by_task: [{ task_id: "t1", title: "Розетки", qty: 1 }] });
    const loose = row({ key: "c" });
    const groups = byTask([a, b, loose], ["t1", "t2"]);
    expect(groups.map((g) => g.title)).toEqual(["Розетки", "Свет", null]);
    expect(groups[0].rows.map((r) => [r.row.key, r.qty])).toEqual([["a", 7], ["b", 1]]);
    expect(groups[1].rows.map((r) => [r.row.key, r.qty])).toEqual([["a", 3]]);
    // Without the plan's order — as met
    expect(byTask([a, b]).map((g) => g.key)).toEqual(["t2", "t1"]);
  });

  it("по магазинам — без магазина в конце", () => {
    const groups = byShop([row({ key: "a" }), row({ key: "b", product: { shop: "Епіцентр" } }), row({ key: "c", product: { shop: "Епіцентр" } })]);
    expect(groups.map((g) => [g.title, g.rows.length])).toEqual([["Епіцентр", 2], [null, 1]]);
  });

  it("в простом режиме — сначала строки заказчика, порядок внутри сохраняется", () => {
    const list = [row({ key: "a" }), row({ key: "b", buyer: "client" }), row({ key: "c" }), row({ key: "d", buyer: "client" })];
    expect(clientFirst(list).map((r) => r.key)).toEqual(["b", "d", "a", "c"]);
  });

  it("выгрузка: заказчику — свои строки, остальным — по фильтру", () => {
    expect(downloadBuyer("client", "all")).toBe("client");
    expect(downloadBuyer("studio", "all")).toBeNull();
    expect(downloadBuyer("studio", "studio")).toBe("studio");
  });
});

describe("закупка: формы", () => {
  it("товар: пустые поля не отправляются, упаковка — числом", () => {
    const d = productDraft({ title: "ВВГ", pack_qty: 100 });
    expect(d.pack_qty).toBe("100");
    expect(productBody({ ...d, brand: "  ", url: " https://x " })).toEqual({ title: "ВВГ", url: "https://x", pack_qty: 100 });
  });

  it("числа и запас в процентах", () => {
    expect(parseQty("1 200,5")).toBe(1200.5);
    expect(parseQty("")).toBeNull();
    expect(parseQty("abc")).toBeUndefined();
    expect(reservePercent(0.1)).toBe("10");
    expect(reservePercent(null)).toBe("");
    expect(parseReserve("12,5")).toBe(0.125);
    expect(parseReserve("")).toBeNull();
    expect(parseReserve("60")).toBeUndefined();
  });

  it("каталог: null снимает строку, неверный запас — ничего не отправляется", () => {
    const d = { product: productDraft({ title: "ВВГ" }), reserve: "10" };
    expect(catalogItems({ a: d, b: null })).toEqual({ a: { title: "ВВГ", reserve: 0.1 }, b: null });
    expect(catalogItems({ a: { ...d, reserve: "x" } })).toBeNull();
  });
});
