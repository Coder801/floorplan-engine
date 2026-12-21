// A synthetic purchase list for tests and Storybook: a cable in coils, partly bought; clips the
// client buys without a product; flush boxes on site; one extra material
import type { PurchaseControl } from "./usePurchase";
import type { PurchaseExtra, PurchaseRow, PurchaseSide, PurchaseState } from "@/shared/types";

export const cable: PurchaseRow = {
  key: "cable.3x2.5", title: "Кабель ВВГнг-LS 3×2,5", unit: "м", need: 380, reserve: 0.1, with_reserve: 418, pack_qty: 100, packs: 5,
  to_buy: 500, left: 300, status: "ordered", buyer: "studio", mixed: false, price: 42,
  by_task: [{ task_id: "t1", title: "Штробы и кабель: розетки", qty: 250 }, { task_id: "t2", title: "Кабель: свет", qty: 130 }],
  product: { title: "ВВГнг-LS 3×2,5", brand: "Одескабель", article: "12345", url: "https://shop.example/cable", shop: "Епіцентр", pack_qty: 100, pack_label: "бухт" },
  product_source: "studio", bought_qty: 200, bought_price: null, note: "",
};
export const clips: PurchaseRow = {
  key: "conduit_clip.20", title: "Клипса для гофры Ø20", unit: "шт", need: 657, reserve: 0.05, with_reserve: 690, pack_qty: null, packs: null,
  to_buy: 690, left: 690, status: "needed", buyer: "client", mixed: true, price: null,
  by_task: [{ task_id: "t2", title: "Кабель: свет", qty: 657 }],
  product: {}, product_source: "none", bought_qty: null, bought_price: null, note: "",
};
export const boxes: PurchaseRow = {
  key: "socket_box", title: "Подрозетник", unit: "шт", need: 81, reserve: 0.05, with_reserve: 86, pack_qty: null, packs: null,
  to_buy: 86, left: 0, status: "on_site", buyer: "studio", mixed: false, price: 12,
  by_task: [{ task_id: "t1", title: "Штробы и кабель: розетки", qty: 81 }],
  product: { title: "Подрозетник 68 мм", brand: "Hager" }, product_source: "project", bought_qty: 86, bought_price: null, note: "",
};
export const plaster: PurchaseExtra = {
  id: "e1", title: "Гипс Ротбанд 30 кг", unit: "шт", qty: 2, status: "bought", buyer: "client",
  product: { shop: "Епіцентр", url: "https://shop.example/plaster" }, product_source: "project", bought_qty: 2, bought_price: null, note: "",
};

export const purchaseState = (over: Partial<PurchaseState> = {}): PurchaseState => ({
  domain: "electrical", plan_state: "approved", currency: "UAH", side: "studio",
  rows: [cable, clips, boxes], extra: [plaster], ...over,
});

export const noPurchaseRun = async () => true;
export const control = (side: PurchaseSide = "studio", over: Partial<PurchaseControl> = {}): PurchaseControl => ({
  state: purchaseState({ side }), error: null, busy: false, run: noPurchaseRun, clearError: () => {}, ...over,
});
