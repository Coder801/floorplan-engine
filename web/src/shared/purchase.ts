// Material purchase without React (docs/purchasing.md; tests next to it): what each side may edit,
// "to buy" in packs, the buyer filter, grouping by task and by shop, the client's rows first in the
// simple mode, the product form ↔ the request body. The numbers come from the server as they are.

import type {
  CatalogEntry, Product, ProductField, PurchaseBuyer, PurchaseExtra, PurchaseRow, PurchaseSide, PurchaseState, PurchaseStatus,
} from "./types";

export const PURCHASE_STATUSES: readonly PurchaseStatus[] = ["needed", "ordered", "bought", "on_site"];
export const BUYERS: readonly PurchaseBuyer[] = ["studio", "client"];
export const PRODUCT_FIELDS: readonly ProductField[] = ["title", "brand", "article", "url", "shop", "pack_qty", "pack_label"];
export const MAX_RESERVE = 0.5;   // the server's limit for a reserve share

// A write against the project key; true — done (the list is read again), false — refused (error)
export type PurchaseRun = (call: (key: string) => Promise<unknown>) => Promise<boolean>;

// --- What a side may change (service/db/purchase.ALLOWED) ------------------------------------

export interface PurchaseRights {
  edit: boolean;                    // anything at all in this row
  product: boolean;
  buyer: boolean;
  reserve: boolean;
  statuses: PurchaseStatus[];       // statuses it may set; empty — none
  bought: boolean;                  // bought_qty
  note: boolean;
  toCatalog: boolean;               // "remember in the studio catalog"
  extraFields: boolean;             // title, unit, qty of an extra material
  remove: boolean;                  // delete an extra material
}

const NONE: PurchaseRights = {
  edit: false, product: false, buyer: false, reserve: false, statuses: [], bought: false, note: false,
  toCatalog: false, extraFields: false, remove: false,
};

// A row of the need (extra false) or an extra material (extra true) for the side
export function rightsOf(side: PurchaseSide, item: Pick<PurchaseRow, "buyer" | "product_source"> & { key?: string }, extra = false): PurchaseRights {
  if (side === "studio") {
    return {
      edit: true, product: true, buyer: true, reserve: !extra, statuses: [...PURCHASE_STATUSES], bought: true, note: true,
      toCatalog: !extra && item.product_source === "project" && !!item.key && !item.key.startsWith("~"),
      extraFields: extra, remove: extra,
    };
  }
  if (side === "client") {
    if (item.buyer !== "client") return NONE;
    return { ...NONE, edit: true, product: true, statuses: ["needed", "ordered", "bought"], bought: true, note: true, extraFields: extra, remove: extra };
  }
  if (side === "installer") return { ...NONE, edit: true, statuses: ["on_site"], note: true };
  return NONE;
}

// Who adds extra materials: the studio and the client (always as its buyer)
export const canAddExtra = (side: PurchaseSide) => side === "studio" || side === "client";

// --- Quantities ------------------------------------------------------------------------------

// A quantity in the interface language: up to 0.1 for metres, as the server rounds them
export const qtyText = (v: number, locale: string) =>
  new Intl.NumberFormat(locale, { maximumFractionDigits: 2 }).format(v);

// "To buy": packs when the product has a pack, otherwise the amount alone
export interface BuyParts { packs: number | null; packLabel: string | null; total: number; unit: string }
export function buyParts(row: Pick<PurchaseRow, "packs" | "pack_qty" | "to_buy" | "unit" | "product">): BuyParts {
  const packed = row.packs != null && row.pack_qty != null;
  return {
    packs: packed ? row.packs : null,
    packLabel: packed ? row.product.pack_label?.trim() || null : null,
    total: row.to_buy,
    unit: row.unit,
  };
}

// Bought part of what to buy: something bought and something left
export const partial = (row: Pick<PurchaseRow, "bought_qty" | "left" | "status">) =>
  (row.bought_qty ?? 0) > 0 && row.left > 0 && row.status !== "bought" && row.status !== "on_site";

// --- Lists -----------------------------------------------------------------------------------

export type BuyerFilter = "all" | PurchaseBuyer;
export const BUYER_FILTERS: readonly BuyerFilter[] = ["all", "studio", "client"];
export const byBuyer = <T extends { buyer: PurchaseBuyer }>(items: T[], f: BuyerFilter) =>
  (f === "all" ? items : items.filter((i) => i.buyer === f));

// The simple mode: the client's own rows first, otherwise in the server's order
export const clientFirst = <T extends { buyer: PurchaseBuyer }>(items: T[]) =>
  [...items.filter((i) => i.buyer === "client"), ...items.filter((i) => i.buyer !== "client")];

export type PurchaseGrouping = "list" | "tasks" | "shops";
export const GROUPINGS: readonly PurchaseGrouping[] = ["list", "tasks", "shops"];

// A group of rows; qty — the row's share in this group (a task's), otherwise null
export interface PurchaseGroup { key: string; title: string | null; rows: { row: PurchaseRow; qty: number | null }[] }

// By task: in the plan's task order (order — task ids; unknown tasks after, as met), a row in
// every task that uses it, with that task's share
export function byTask(rows: PurchaseRow[], order: readonly string[] = []): PurchaseGroup[] {
  const groups = new Map<string, PurchaseGroup>();
  for (const row of rows) {
    for (const share of row.by_task) {
      let g = groups.get(share.task_id);
      if (!g) { g = { key: share.task_id, title: share.title, rows: [] }; groups.set(share.task_id, g); }
      g.rows.push({ row, qty: share.qty });
    }
  }
  const rank = (id: string) => { const i = order.indexOf(id); return i < 0 ? order.length : i; };
  const met = [...groups.keys()];
  const out = [...groups.values()].sort((a, b) => rank(a.key) - rank(b.key) || met.indexOf(a.key) - met.indexOf(b.key));
  // Rows of no task (bought before the plan changed) close the list
  const loose = rows.filter((r) => !r.by_task.length);
  if (loose.length) out.push({ key: "", title: null, rows: loose.map((row) => ({ row, qty: null })) });
  return out;
}

// By shop: one list per basket, in order of first appearance; no shop — last (title null)
export function byShop(rows: PurchaseRow[]): PurchaseGroup[] {
  const groups = new Map<string, PurchaseGroup>();
  for (const row of rows) {
    const shop = row.product.shop?.trim() ?? "";
    let g = groups.get(shop);
    if (!g) { g = { key: shop, title: shop || null, rows: [] }; groups.set(shop, g); }
    g.rows.push({ row, qty: null });
  }
  const none = groups.get("");
  return [...[...groups.values()].filter((g) => g.key !== ""), ...(none ? [none] : [])];
}

export function groupsOf(rows: PurchaseRow[], grouping: PurchaseGrouping, order: readonly string[] = []): PurchaseGroup[] {
  if (grouping === "tasks") return byTask(rows, order);
  if (grouping === "shops") return byShop(rows);
  return [{ key: "", title: null, rows: rows.map((row) => ({ row, qty: null })) }];
}

// No work plan yet: nothing to buy, the tasks tab first
export const purchaseEmpty = (state: PurchaseState) => state.plan_state === null;

// The buyer of the shop list download: the client's own, otherwise the filter's
export const downloadBuyer = (side: PurchaseSide, f: BuyerFilter): PurchaseBuyer | null =>
  (side === "client" ? "client" : f === "all" ? null : f);

// --- Product form ----------------------------------------------------------------------------

export type ProductDraft = Record<ProductField, string>;

export const productDraft = (p: Product | null | undefined): ProductDraft =>
  Object.fromEntries(PRODUCT_FIELDS.map((f) => [f, p?.[f] == null ? "" : String(p[f])])) as ProductDraft;

// The form → the request body: trimmed, empty fields left out; the pack as a number (the server
// says what is wrong with it)
export function productBody(d: ProductDraft): Product {
  const out: Product = {};
  for (const f of PRODUCT_FIELDS) {
    const v = d[f].trim();
    if (!v) continue;
    if (f === "pack_qty") out.pack_qty = Number(v.replace(",", "."));
    else out[f] = v;
  }
  return out;
}

// A number typed in a field: "," is a decimal point too; empty — null, not a number — undefined
export function parseQty(text: string): number | null | undefined {
  const v = text.trim().replace(/\s/g, "").replace(",", ".");
  if (!v) return null;
  const n = Number(v);
  return Number.isFinite(n) && n >= 0 ? n : undefined;
}

// Reserve in percent in the form ↔ a share in the API
export const reservePercent = (share: number | null | undefined) => (share == null ? "" : String(Math.round(share * 1000) / 10));
export function parseReserve(text: string): number | null | undefined {
  const v = parseQty(text);
  if (v == null) return v;
  const share = Math.round(v * 10) / 1000;
  return share <= MAX_RESERVE ? share : undefined;
}

// An extra material shown with the same columns as a row: its quantity is what to buy
export const extraLeft = (e: PurchaseExtra) => Math.max(e.qty - (e.bought_qty ?? 0), 0);

// --- Studio catalog --------------------------------------------------------------------------

export interface CatalogDraft { product: ProductDraft; reserve: string }
// A draft per key: the typed product, or null — drop the studio's own row (back to the base)
export type CatalogDrafts = Record<string, CatalogDraft | null>;

// The drafts → POST /api/catalog items; null — something typed wrong (nothing is sent)
export function catalogItems(drafts: CatalogDrafts): Record<string, CatalogEntry | null> | null {
  const out: Record<string, CatalogEntry | null> = {};
  for (const [key, d] of Object.entries(drafts)) {
    if (d === null) { out[key] = null; continue; }
    const reserve = parseReserve(d.reserve);
    if (reserve === undefined) return null;
    out[key] = { ...productBody(d.product), reserve };
  }
  return out;
}
