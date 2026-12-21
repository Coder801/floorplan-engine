// Material purchase: GET /api/projects/{key}/purchase and the studio product catalog
// GET /api/catalog (docs/service-api.md, "Просмотр: закупка материалов"; docs/purchasing.md).
// Quantities are numbers, the page formats them
import type { WorkPlanState } from "./work";

export type PurchaseStatus = "needed" | "ordered" | "bought" | "on_site";
export type PurchaseBuyer = "studio" | "client";
// What the caller may edit: the studio all, the client the rows it buys, the installer the site
export type PurchaseSide = "studio" | "client" | "installer" | null;
// Where the product of a row comes from: the project, the studio catalog, the core studio's, none
export type ProductSource = "project" | "studio" | "core" | "none";

// A product: only the fields set; pack_qty — a whole number in a pack (100 m in a coil)
export interface Product {
  title?: string;
  brand?: string;
  article?: string;
  url?: string;
  shop?: string;
  pack_qty?: number;
  pack_label?: string;
}
export type ProductField = keyof Product;

// The share of a material in one task of the plan
export interface PurchaseShare { task_id: string; title: string; qty: number }

interface PurchaseCommon {
  title: string;               // project language
  unit: string;
  status: PurchaseStatus;      // "bought" by itself once bought_qty reaches what to buy
  buyer: PurchaseBuyer;
  product: Product;            // merged: project → studio catalog → core catalog
  product_source: ProductSource;
  bought_qty: number | null;   // null: nothing marked
  bought_price: number | null;
  note: string;
}

// A material of the need (the tasks' material lines by key)
export interface PurchaseRow extends PurchaseCommon {
  key: string;                 // cable.3x2.5; a task line without a key — "~title|unit"
  need: number;
  reserve: number;             // share: 0.1
  with_reserve: number;
  pack_qty: number | null;
  packs: number | null;
  to_buy: number;
  left: number;                // still to buy
  mixed: boolean;              // its tasks differ in materials_included: the buyer is the client
  price: number | null;
  by_task: PurchaseShare[];
}

// An extra material typed by hand: no reserve, no packs
export interface PurchaseExtra extends PurchaseCommon {
  id: string;
  qty: number;
}

export interface PurchaseState {
  domain: string;
  plan_state: WorkPlanState | null;   // null: no work plan yet
  currency: string;
  side: PurchaseSide;
  rows: PurchaseRow[];
  extra: PurchaseExtra[];
}

// Studio catalog: the studio's own product and the core studio's (base) by material key
export interface CatalogEntry extends Product { reserve: number | null }
// names: the material's estimate name by language ("" — none of its own); an older server sends none
export interface CatalogRow { key: string; names?: { ru: string; uk: string }; unit: string; own: CatalogEntry | null; base: CatalogEntry | null }
export interface CatalogPage { core: boolean; editable: boolean; rows: CatalogRow[] }
