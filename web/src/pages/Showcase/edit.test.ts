import { describe, expect, it } from "vitest";
import type { Item, SideTable } from "@/shared/types";
import { editEstimate, editPlan, formatNumber, linesOf, parseNumber, sectionsOf, textPath, type Glyphs, type ShowcasePage } from "./edit";

// A font of two letters: "I" a unit square 0.5 wide, "-" a bar; both advance 1
const font: Glyphs = {
  font: "test",
  glyphs: {
    I: { a: 1, d: "M0 0L0.5 0L0.5 -1L0 -1Z" },
    "-": { a: 1, d: "M0 -0.5L1 -0.5Z" },
    " ": { a: 0.5, d: "" },
    "м": { a: 1, d: "M0 0L1 0Z" },
    "²": { a: 0.5, d: "M0 -1L0.5 -1Z" },
    "1": { a: 1, d: "M0 0L0 -1Z" },
    ",": { a: 0.5, d: "M0 0L0 0.2Z" },
  },
};

describe("textPath", () => {
  it("centres the line on x, scales glyphs by the cap height from the baseline", () => {
    const { d, missing } = textPath("II", { x: 10, y: 20, h: 2 }, font);
    expect(missing).toEqual([]);
    // width 2 advances × h 2 = 4: the pen starts at 8
    expect(d).toBe("M8 20L9 20L9 18L8 18ZM10 20L11 20L11 18L10 18Z");
  });

  it("skips characters the font lacks and names them", () => {
    const { d, missing } = textPath("IЖ", { x: 0, y: 0, h: 1 }, font);
    expect(missing).toEqual(["Ж"]);
    expect(d).toBe("M-0.5 0L0 0L0 -1L-0.5 -1Z");
  });
});

const label = (o: string, d = "M0 0Z"): Item => ({ k: "f", c: "#111111", l: "A-TEXT", o, d });
const plan: ShowcasePage = {
  name: "План", format: "A3", size: [420, 297], background: "#fff",
  items: [label("room:a", "OLD"), label("room:b", "KEEP"), { k: "s", c: "#000", l: "A-WALL", d: "M0 0L1 1" }],
  tables: [{
    title: "Експлікація", columns: ["№", "Найменування", "Площа, м²"], align: ["center", "left", "center"],
    rows: [{ cells: ["1", "A", "1,00"], keys: ["room:a"] }, { cells: ["2", "B", "2,50"], keys: ["room:b"] }],
    total: ["", "Загальна площа", "3,50"],
  }],
  labels: [
    { key: "room:a", name: "A", area: "1,00", lines: [{ x: 0, y: 0, h: 1 }, { x: 0, y: 2, h: 1 }] },
    { key: "room:b", name: "B", area: "2,50", lines: [{ x: 5, y: 0, h: 1 }, { x: 5, y: 2, h: 1 }] },
  ],
};

describe("editPlan", () => {
  it("leaves an unchanged room with the build's own outline", () => {
    const rooms = [{ key: "room:a", name: "A", area: "1,00" }, { key: "room:b", name: "B", area: "2,50" }];
    expect(editPlan(plan, rooms, font).page.items).toBe(plan.items);
  });

  it("draws an edited room anew, in its colour, and recounts the explication", () => {
    const rooms = [{ key: "room:a", name: "I-I", area: "11,1" }, { key: "room:b", name: "B", area: "2,50" }];
    const { page, missing } = editPlan(plan, rooms, font);
    const a = page.items.filter((it) => it.o === "room:a");
    expect(a).toHaveLength(1);
    expect(a[0]).toMatchObject({ k: "f", c: "#111111", l: "A-TEXT" });
    expect(a[0].d).not.toBe("OLD");
    expect(page.items.find((it) => it.o === "room:b")?.d).toBe("KEEP");
    expect(missing).toEqual([]);
    expect(page.tables![0].rows[0].cells).toEqual(["1", "I-I", "11,1"]);
    expect(page.tables![0].total).toEqual(["", "Загальна площа", "13,60"]);
  });
});

describe("numbers", () => {
  it("reads the estimate's numbers and nothing else", () => {
    expect(parseNumber("7 393,50")).toBe(7393.5);
    expect(parseNumber("164,3")).toBe(164.3);
    expect(parseNumber("—")).toBeNull();
    expect(parseNumber("")).toBeNull();
  });

  it("writes money as the estimate does", () => {
    expect(formatNumber(17298)).toBe("17 298,00");
    expect(formatNumber(1234567.005)).toBe("1 234 567,01");
    expect(formatNumber(5)).toBe("5,00");
  });
});

const estimate: SideTable = {
  title: "Кошторис електрики",
  columns: ["№", "Найменування", "Од.", "Кільк.", "Ціна, грн", "Сума, грн"],
  align: ["center", "left", "center", "right", "right", "right"],
  rows: [
    { cells: ["", "Матеріали", "", "", "", ""], section: true },
    { cells: ["1", "Кабель", "м", "10", "45,00", "450,00"], hint: "у гофрі" },
    { cells: ["2", "Коробка", "шт", "2", "—", "—"] },
    { cells: ["", "Разом", "", "", "", "450,00"] },
    { cells: ["", "Роботи", "", "", "", ""], section: true },
    { cells: ["1", "Штроба", "м", "3", "200,00", "600,00"], scope: { includes: ["штробити"], result: "штроба" } },
    { cells: ["", "Разом", "", "", "", "600,00"] },
    { cells: ["", "Чистові", "", "", "", ""], section: true },
    { cells: ["1", "Розетка", "шт", "5", "", ""] },
  ],
  total: ["", "Усього", "", "", "", "1 050,00"],
  notes: ["Ціни: прайс студії"],
};

describe("editEstimate", () => {
  it("rebuilds the build's estimate unchanged from its own lines", () => {
    const out = editEstimate(estimate, { lines: linesOf(estimate), notes: true });
    expect(out).toEqual(estimate);
  });

  it("recounts sums, section totals and the total after a change", () => {
    const lines = linesOf(estimate).map((l) => (l.name === "Кабель" ? { ...l, qty: "12,5", price: "40" } : l));
    const out = editEstimate(estimate, { lines });
    expect(out.rows[1].cells).toEqual(["1", "Кабель", "м", "12,5", "40", "500,00"]);
    expect(out.rows[3].cells.at(-1)).toBe("500,00");
    expect(out.total!.at(-1)).toBe("1 100,00");
    expect(out.notes).toBeUndefined();  // the build's notes are about its own numbers
  });

  it("shows chosen sections only and totals what is shown", () => {
    const out = editEstimate(estimate, { lines: linesOf(estimate), sections: ["Роботи"], title: "Роботи" });
    expect(out.title).toBe("Роботи");
    expect(sectionsOf(out)).toEqual(["Роботи"]);
    expect(out.total!.at(-1)).toBe("600,00");
  });

  it("drops lines without a price and a section left empty", () => {
    const out = editEstimate(estimate, { lines: linesOf(estimate), pricedOnly: true });
    expect(out.rows.map((r) => r.cells[1])).toEqual(["Матеріали", "Кабель", "Разом", "Роботи", "Штроба", "Разом"]);
  });

  it("keeps the scope of a work line unless the lines should not unfold", () => {
    expect(editEstimate(estimate, { lines: linesOf(estimate) }).rows[5].scope).toBeDefined();
    expect(editEstimate(estimate, { lines: linesOf(estimate), expandable: false }).rows[5].scope).toBeUndefined();
  });
});
