// Showcase edits (Storybook, landing screenshots): what a person changes is put back into the
// real sheet and estimate, so the real widgets draw it. Text on a sheet is curves
// (docs/epd-format.md): an edited room label is laid out again from the outlines of the sheet
// font (scripts/showcase.py writes them with the fixture), with the line's own centre, baseline
// and cap height measured from the build. Estimate sums and totals are recounted from
// quantity × price, rounded to kopecks as the backend does (shared/money.cents).

import { cents } from "@/shared/money";
import type { Item, Page, SideTable, TableRow, WorkScope } from "@/shared/types";

export interface Glyph { a: number; d: string }  // advance and outline at cap height 1, Y down
export interface Glyphs { font: string; glyphs: Record<string, Glyph> }

// One line of a room label: centre x, baseline y (sheet mm, Y down) and cap height
export interface LabelLine { x: number; y: number; h: number }
export interface RoomLabel { key: string; name: string; area: string; lines: [LabelLine, LabelLine] }
export interface ShowcasePage extends Page { labels?: RoomLabel[] }

export const AREA_SUFFIX = " м²";  // drawing/plan.draw_room_label

// --- Room labels --------------------------------------------------------------------------

const TOKEN = /[MLQCZ]|-?\d+(?:\.\d+)?/g;

// The outline of one line of text: glyphs side by side by their advances, centred on line.x.
// A character the font lacks is skipped and returned, so the story can say so
export function textPath(text: string, line: LabelLine, font: Glyphs): { d: string; missing: string[] } {
  const missing: string[] = [];
  const known = [...text].filter((ch) => {
    if (font.glyphs[ch]) return true;
    missing.push(ch);
    return false;
  });
  const width = known.reduce((w, ch) => w + font.glyphs[ch].a, 0);
  let pen = line.x - (width * line.h) / 2;
  const parts: string[] = [];
  for (const ch of known) {
    const g = font.glyphs[ch];
    if (g.d) parts.push(placed(g.d, pen, line.y, line.h));
    pen += g.a * line.h;
  }
  return { d: parts.join(""), missing };
}

// A glyph path moved to (x, y) and scaled by h: every number pair is a point
function placed(d: string, x: number, y: number, h: number): string {
  let odd = false;
  return (d.match(TOKEN) ?? []).map((tok) => {
    if (/[MLQCZ]/.test(tok)) return tok;
    const v = round(odd ? y + Number(tok) * h : x + Number(tok) * h);
    odd = !odd;
    return v;
  }).join(" ").replace(/ ?([MLQCZ]) ?/g, "$1");
}

const round = (v: number) => String(Math.round(v * 1000) / 1000);

export interface RoomEdit { key: string; name: string; area: string }

export const roomsOf = (page: ShowcasePage): RoomEdit[] =>
  (page.labels ?? []).map(({ key, name, area }) => ({ key, name, area }));

// The plan with edited rooms: their labels drawn anew, the explication table and its total
// area follow. An unchanged room keeps the build's own outline
export function editPlan(page: ShowcasePage, rooms: readonly RoomEdit[], font: Glyphs): { page: Page; missing: string[] } {
  const missing = new Set<string>();
  const changed = new Map<string, Item>();
  for (const label of page.labels ?? []) {
    const edit = rooms.find((r) => r.key === label.key);
    if (!edit || (edit.name === label.name && edit.area === label.area)) continue;
    const name = textPath(edit.name, label.lines[0], font);
    const area = textPath(edit.area + AREA_SUFFIX, label.lines[1], font);
    [...name.missing, ...area.missing].forEach((ch) => missing.add(ch));
    const old = page.items.find((it) => it.o === label.key && it.l === "A-TEXT");
    changed.set(label.key, { k: "f", c: old?.c ?? "#000000", l: "A-TEXT", o: label.key, d: name.d + area.d });
  }
  const items = changed.size
    ? [...page.items.filter((it) => !(it.l === "A-TEXT" && it.o && changed.has(it.o))), ...changed.values()]
    : page.items;
  const tables = page.tables?.map((t) => explication(t, rooms));
  return { page: { ...page, items, tables }, missing: [...missing] };
}

// The explication table: names and areas of the edited rooms, the total recounted
function explication(table: SideTable, rooms: readonly RoomEdit[]): SideTable {
  const edit = (r: TableRow) => rooms.find((e) => r.keys?.includes(e.key));
  if (!table.rows.some(edit)) return table;
  const rows = table.rows.map((r) => {
    const e = edit(r);
    return e ? { ...r, cells: [r.cells[0], e.name, e.area, ...r.cells.slice(3)] } : r;
  });
  const sum = rows.filter(edit).reduce((s, r) => s + (parseNumber(r.cells[2]) ?? 0), 0);
  const recount = (cells: string[]) => [...cells.slice(0, 2), formatNumber(sum), ...cells.slice(3)];
  if (table.total) return { ...table, rows, total: recount(table.total) };
  return { ...table, rows: rows.map((r) => (!edit(r) && !r.cells[0] && parseNumber(r.cells[2]) !== null ? { ...r, cells: recount(r.cells) } : r)) };
}

// --- Estimate ------------------------------------------------------------------------------

// Numbers as the estimate writes them: "7 393,50", "164,3"; "—" and "" are not numbers
export function parseNumber(text: string | undefined): number | null {
  const s = (text ?? "").replace(/[\s  ]/g, "").replace(",", ".");
  if (!s || !/^-?\d+(\.\d+)?$/.test(s)) return null;
  return Number(s);
}

// Money as the estimate writes it: thousands by a space, a decimal comma, two decimals
export function formatNumber(value: number): string {
  const [int, frac] = Math.abs(cents(value)).toFixed(2).split(".");
  return `${value < 0 ? "-" : ""}${int.replace(/\B(?=(\d{3})+(?!\d))/g, " ")},${frac}`;
}

// A line of the estimate as a person edits it; price "—" — no price yet, "" — a list without
// prices (finish materials). Section is the heading the line is under
export interface EstimateLine { section: string; name: string; unit: string; qty: string; price: string }

export function linesOf(table: SideTable): EstimateLine[] {
  const out: EstimateLine[] = [];
  let section = "";
  for (const r of table.rows) {
    if (r.section) section = r.cells[1];
    else if (r.cells[0]) out.push({ section, name: r.cells[1], unit: r.cells[2], qty: r.cells[3], price: r.cells[4] });
  }
  return out;
}

export const sectionsOf = (table: SideTable): string[] => table.rows.filter((r) => r.section).map((r) => r.cells[1]);

export interface EstimateView {
  title?: string;
  lines: readonly EstimateLine[];
  sections?: readonly string[] | null;  // the sections shown, in the estimate order; null — all
  pricedOnly?: boolean;                  // only lines with a price (no "—" and no lists without prices)
  notes?: boolean;                       // the notes under the estimate (the build wrote them for its own numbers)
  expandable?: boolean;                  // work lines unfold to their scope
}

// The estimate from edited lines: numbering, sums, section totals and the total, in the look
// of the build (the "Total" labels and the column count are the build's)
export function editEstimate(table: SideTable, view: EstimateView): SideTable {
  const width = table.columns.length;
  const subtotal = table.rows.find((r) => !r.section && !r.cells[0] && r.cells[1])?.cells[1] ?? "";
  const extras = new Map<string, { hint?: string; scope?: WorkScope }>();
  for (const r of table.rows) if (r.cells[0]) extras.set(r.cells[1], { hint: r.hint, scope: r.scope });
  const order = [...new Set([...sectionsOf(table), ...view.lines.map((l) => l.section)])];
  const shown = order.filter((s) => !view.sections || view.sections.includes(s));
  const rows: TableRow[] = [];
  let total = 0, anyTotal = false;
  for (const section of shown) {
    const lines = view.lines.filter((l) => l.section === section && (!view.pricedOnly || parseNumber(l.price) !== null));
    if (!lines.length) continue;
    rows.push({ cells: ["", section, ...Array(width - 2).fill("")], section: true });
    let sum = 0, priced = false;
    lines.forEach((l, i) => {
      const qty = parseNumber(l.qty), price = parseNumber(l.price);
      const value = qty !== null && price !== null ? cents(qty * price) : null;
      if (value !== null) { sum += value; priced = true; }
      const cell = value !== null ? formatNumber(value) : l.price === "" ? "" : "—";
      const extra = extras.get(l.name);
      rows.push({
        cells: [String(i + 1), l.name, l.unit, l.qty, l.price, cell],
        ...(extra?.hint ? { hint: extra.hint } : {}),
        ...(view.expandable !== false && extra?.scope ? { scope: extra.scope } : {}),
      });
    });
    if (priced) {
      rows.push({ cells: ["", subtotal, ...Array(width - 3).fill(""), formatNumber(sum)] });
      total += sum; anyTotal = true;
    }
  }
  return {
    ...table,
    title: view.title ?? table.title,
    rows,
    total: table.total && anyTotal ? [...table.total.slice(0, width - 1), formatNumber(total)] : undefined,
    notes: view.notes ? table.notes : undefined,
  };
}
