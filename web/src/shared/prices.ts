// Prices in the interface (decision 2026-12-17: "for now only the scope of work"). Off — no price
// or sum is shown anywhere: the estimate is a bill of quantities, the wizard and the overview
// compare metres and devices, tasks have lines without money, the studio has no price list. The
// wording without prices is in i18n/volumes.ts. The twin switch of the build and the downloads is
// PRICES_SHOWN in src/floorplan_engine/pipeline/prices.py: turn both at once.
// An object, not a constant: tests turn it on and off (i18n setPrices).

import { rowKind } from "./estimate";
import type { SideTable } from "./types";

export const PRICES = { shown: false };

const COLUMNS = 4;  // №, name, unit, quantity; a priced table has price and sum after them
// "Цены: прайс студии", "Без цены: 3 поз.", "ведомость без цен", the same in Ukrainian
const ABOUT_PRICES = /(^|[^\p{L}])(цен|цін)/iu;
const aboutPrices = (text: string | null | undefined) => !!text && ABOUT_PRICES.test(text);

// The estimate table to show. While prices are off, a build made with them loses the price and sum
// columns, section totals, the total and the notes on prices; as without_prices of the report
// (epd/report_estimate.py). A new build has none of these already
export function shownEstimate(table: SideTable): SideTable {
  if (PRICES.shown || table.columns.length <= COLUMNS) return table;
  const { total: _, ...rest } = table;
  return {
    ...rest,
    title: table.title.replace(/^Смета/, "Ведомость объёмов").replace(/^Кошторис/, "Відомість обсягів"),
    columns: table.columns.slice(0, COLUMNS),
    align: table.align.slice(0, COLUMNS),
    rows: table.rows.filter((r) => rowKind(r) !== "subtotal").map((r) => ({
      ...r, cells: r.cells.slice(0, COLUMNS), hint: aboutPrices(r.hint) ? undefined : r.hint,
    })),
    notes: table.notes?.filter((n) => !aboutPrices(n)),
  };
}
