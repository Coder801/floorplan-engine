// Studio price page (GET /api/prices, pipeline.price_page): electrical works and materials, the
// studio price (the studio price list, kept in the database) and, for works, the market spread
// (market.yaml)
export interface MarketQuote { source: string; price: number; text: string }
export interface MarketSpread {
  n: number; min: number; q1: number; median: number; q3: number; max: number;
  basis: string;              // what is compared: wall material, unit
  quotes: MarketQuote[];      // by price, cheapest first
}
// How wires are joined in the flush boxes of switches (the studio's price list, key splice):
// Wago 221 clamps or crimp sleeves with heat shrink
export type SpliceMethod = "wago" | "crimp";
export interface PriceRow {
  key: string;                // estimate item key: work.* or a material; with a parameter — cable.3x1.5
  kind?: "work" | "material"; // missing on an older server: works only
  section: "rough" | "finish" | "material_rough" | "material_finish";
  unit: string;
  name: { ru: string; uk: string };
  hint: { ru: string; uk: string } | null;
  price: number | null;       // the studio's own price; null — none in its list (then base, if any)
  base?: number | null;       // the core studio's price for the key: the row follows it without an
                              // own price; null — none, always null on the core page; missing on an
                              // older server
  market: MarketSpread | null;
}
// Period of market prices: "YYYY" or "YYYY-MM"; no dated sources — empty strings
export interface MarketPeriod { start: string; end: string; dated: number; undated: number }
export interface MarketSource {
  id: string; name: string; url: string; date: string;
  kind: "company" | "master" | "platform" | "review"; note: string;
}
export interface PricePage {
  file: string;
  exists: boolean;
  currency: string;
  date: string;
  note: string;
  splice?: SpliceMethod;   // missing on an older server: "wago"
  rows: PriceRow[];
  stale?: string[];        // finish materials the list still prices: ignored, dropped on the next save
  market: { region: string; collected: string; currency: string; period: MarketPeriod; sources: MarketSource[] } | null;
  issues: string[];
  editable: boolean;
  // Inheritance: a studio list holds only the prices it changed, every other
  // item takes the core studio's price (Shtroba, the platform owner's) and follows its changes.
  // core — this is the core studio's own list; base — the core list it inherits from (null on the
  // core page or without a core list). Both missing on an older server: false / null
  core?: boolean;
  base?: { name: string; date: string } | null;
}
