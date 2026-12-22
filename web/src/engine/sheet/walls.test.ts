import { describe, expect, it } from "vitest";
import type { Item, Page } from "@/shared/types";
import { isPlane, laneFocus, ownerOf, splitTitle, wallPages, wallRooms, wallSheet } from "./walls";

const item = (o: string | undefined, d: string): Item => ({ k: "s", c: "#000000", l: "E-ELEV", o, d });
const page = (items: Item[], objects: Page["objects"] = {}): Page =>
  ({ name: "07", format: "A2", size: [594, 420], background: "#fff", items, objects });

describe("wallPages", () => {
  it("развёртка — габарит её примитивов с полем и имя из карточки", () => {
    const p = page(
      [item("elevation:bath.w1", "M10 10L50 10"), item("elevation:bath.w1", "M10 60L20 60"),
       item("elevation:bath.w2", "M100 10L140 70"), item(undefined, "M0 0L594 420")],
      { "elevation:bath.w1": { title: "Санвузол — стена 1", rows: [] } },
    );
    const [a, b] = wallPages([{ index: 7, page: p }]);
    expect(a).toEqual({ sheet: 7, key: "elevation:bath.w1", box: [6, 6, 54, 64], title: "Санвузол — стена 1" });
    expect(b.title).toBe("bath.w2");  // no card: the key
  });

  it("листы по порядку, развёртки листа — по первому примитиву", () => {
    const keys = wallPages([
      { index: 7, page: page([item("elevation:b.w2", "M0 0L1 1"), item("elevation:a.w1", "M0 0L1 1")]) },
      { index: 8, page: page([item("elevation:c.w1", "M0 0L1 1")]) },
    ]).map((w) => `${w.sheet}:${w.key}`);
    expect(keys).toEqual(["7:elevation:b.w2", "7:elevation:a.w1", "8:elevation:c.w1"]);
  });

  it("лист развёртки — только её примитивы и её видовой экран", () => {
    const p = page([item("elevation:a.w1", "M10 10L20 20"), item("elevation:a.w2", "M0 10L5 20"), item(undefined, "M0 0L9 9")]);
    const [w] = wallPages([{ index: 7, page: p }]);
    const [x0, y0, x1, y1] = w.box;
    const view = wallSheet(p, w).view!;
    expect(view.slice(1)).toEqual([y0, x1, y1]);
    expect(view[0]).toBeLessThan(x0);  // on the left, a margin for the mini map
    expect(wallSheet(p, w).items.map((i) => i.o)).toEqual(["elevation:a.w1"]);
    expect(wallSheet(p, w).groups).toBeUndefined();  // a wall has no lanes by group
  });

  it("a ceiling view gets its lanes by group, so the group eyes hide them", () => {
    const p = page([item("lane:a.ceiling.w1", "M0 0L9 0"), item("lane:a.ceiling.w2", "M0 2L9 2")]);
    const [w] = wallPages([{ index: 7, page: p }]);
    const line = (run: string, group: string) => ({ key: `lane:a.ceiling.${run}`, group, color: null, from: "ЩР", to: "К1", mark: "3x1.5", length: 1 });
    const ceiling = { key: w.key, plane: "ceiling" as const, lines: [line("w1", "QF1"), line("w2", "QF1"), line("w3", "QF2")] };
    expect(wallSheet(p, { ...w, ceiling }).groups).toEqual({
      QF1: ["lane:a.ceiling.w1", "lane:a.ceiling.w2"], QF2: ["lane:a.ceiling.w3"],
    });
  });
});

describe("wallRooms", () => {
  it("splits titles into room and wall", () => {
    expect(splitTitle("Санвузол 2 (пральня) — стіна 2")).toEqual(["Санвузол 2 (пральня)", "стіна 2"]);
    expect(splitTitle("w3")).toEqual(["", "w3"]);
  });

  it("groups walls by room in sheet order; a room met again later is a new group", () => {
    const rooms = wallRooms([
      { title: "Кухня — стена 1" }, { title: "Кухня — стена 2" }, { title: "Ванная — стена 1" }, { title: "Кухня — стена 3" },
    ]);
    expect(rooms).toEqual([
      { room: "Кухня", items: [{ index: 0, wall: "Стена 1" }, { index: 1, wall: "Стена 2" }] },
      { room: "Ванная", items: [{ index: 2, wall: "Стена 1" }] },
      { room: "Кухня", items: [{ index: 3, wall: "Стена 3" }] },
    ]);
  });

  it("под названием помещения имя — с большой буквы; имя без помещения не меняется", () => {
    expect(wallRooms([{ title: "Спальня — потолок" }, { title: "w3" }])).toEqual([
      { room: "Спальня", items: [{ index: 0, wall: "Потолок" }] },
      { room: "", items: [{ index: 1, wall: "w3" }] },
    ]);
  });
});

describe("ceiling pages", () => {
  it("a scale value belongs to its ceiling page", () => {
    expect(ownerOf("dim:bath.ceiling.x1450")).toBe("elevation:bath.ceiling");
    expect(ownerOf("elevation:bath.w3")).toBe("elevation:bath.w3");
    expect(ownerOf("wire:wire_1")).toBeNull();
    expect(isPlane("elevation:bath.ceiling") && isPlane("elevation:bath.floor")).toBe(true);
    expect(isPlane("elevation:bath.w3")).toBe(false);
  });
  it("the ceiling page takes its scale values into its box and drawing", () => {
    const items = [
      { k: "s", d: "M0 0L10 10", o: "elevation:bath.ceiling" },
      { k: "s", d: "M0 20L10 30", o: "dim:bath.ceiling.x1450" },
      { k: "s", d: "M50 50L60 60", o: "elevation:bath.w1" },
    ] as unknown as Item[];
    const page = { items } as unknown as Page;
    const [ceiling] = wallPages([{ index: 7, page }]);
    expect(ceiling.key).toBe("elevation:bath.ceiling");
    expect(ceiling.box[3]).toBeGreaterThanOrEqual(30);  // the scale is inside the page box
    expect(wallSheet(page, ceiling).items.map((it) => it.o)).toEqual(["elevation:bath.ceiling", "dim:bath.ceiling.x1450"]);
  });
  it("a line on a ceiling is drawn on its page and the page carries the lines for the side panel", () => {
    expect(ownerOf("lane:bath.ceiling.wire_3")).toBe("elevation:bath.ceiling");
    expect(ownerOf("vbox:bath.ceiling.box_2")).toBe("elevation:bath.ceiling");  // a box on the ceiling
    const items = [
      { k: "s", d: "M0 0L10 10", o: "elevation:bath.ceiling" },
      { k: "s", d: "M0 5L40 5", o: "lane:bath.ceiling.wire_3" },
      { k: "s", d: "M50 50L60 60", o: "elevation:bath.w1" },
    ] as unknown as Item[];
    const lines = { key: "elevation:bath.ceiling", plane: "ceiling", lines: [] };
    const page = { items, ceilings: [lines] } as unknown as Page;
    const [ceiling, wall] = wallPages([{ index: 7, page }]);
    expect(ceiling.ceiling).toBe(lines);
    expect(wall.ceiling).toBeUndefined();
    expect(ceiling.box[2]).toBeGreaterThanOrEqual(40);
    expect(wallSheet(page, ceiling).items.map((it) => it.o)).toContain("lane:bath.ceiling.wire_3");
  });
  it("fixing rows, spots and wall drops page with their ceiling view, its rows table with them", () => {
    expect(ownerOf("frow:bath.ceiling.Р1")).toBe("elevation:bath.ceiling");
    expect(ownerOf("fix:bath.floor.Р2.3")).toBe("elevation:bath.floor");
    expect(ownerOf("clamp:bath.w1.130")).toBeNull();  // a drop names its wall: the page knows its view
    expect(ownerOf("clamp:bath.w1.130", new Set(["elevation:bath.floor"]))).toBe("elevation:bath.floor");
    const items = [
      { k: "s", d: "M0 0L10 10", o: "elevation:bath.ceiling" },
      { k: "s", d: "M0 5L40 5", o: "frow:bath.ceiling.Р1" },
      { k: "f", d: "M2 5L3 5L3 6Z", o: "fix:bath.ceiling.Р1.1" },
      { k: "f", d: "M0 50L1 52L2 50Z", o: "clamp:bath.w1.130" },
      { k: "s", d: "M100 0L110 10", o: "elevation:hall.ceiling" },
      { k: "s", d: "M100 5L105 5", o: "frow:hall.ceiling.Р1" },
    ] as unknown as Item[];
    const table = (title: string, keys?: string[]) => ({ title, columns: [], rows: keys ? [{ cells: [], keys }] : [] });
    const tables = [table("Ряди — Санвузол", ["frow:bath.ceiling.Р1", "fix:bath.ceiling.Р1.1"]), table("Ряди — Хол", ["frow:hall.ceiling.Р1"]), table("Пам'ятка")];
    const page = { items, tables } as unknown as Page;
    const [bath, hall] = wallPages([{ index: 7, page }]);
    expect(bath.box[3]).toBeGreaterThanOrEqual(52);  // the drop is inside the view box
    const sheet = wallSheet(page, bath);
    expect(sheet.items.map((it) => it.o)).toEqual(["elevation:bath.ceiling", "frow:bath.ceiling.Р1", "fix:bath.ceiling.Р1.1", "clamp:bath.w1.130"]);
    expect(sheet.tables?.map((t) => t.title)).toEqual(["Ряди — Санвузол", "Пам'ятка"]);
    expect(wallSheet(page, hall).tables?.map((t) => t.title)).toEqual(["Ряди — Хол", "Пам'ятка"]);
  });
  it("a pinned line keeps its lane and the scale values measuring it; other pins keep everything", () => {
    const line = (run: string, dims?: string[]) => ({ key: `lane:bath.ceiling.${run}`, group: "QF1", color: null,
      from: "ЩР", to: "К1", mark: "3x1.5", length: 1000, ...(dims ? { dims } : {}) });
    const page = { items: [], ceilings: [{ key: "elevation:bath.ceiling", plane: "ceiling",
      lines: [line("w1", ["dim:bath.ceiling.x1450", "dim:bath.ceiling.y300"]), line("w2")] }] } as unknown as Page;
    expect(laneFocus(page, "lane:bath.ceiling.w1")).toEqual(new Set(["lane:bath.ceiling.w1", "dim:bath.ceiling.x1450", "dim:bath.ceiling.y300"]));
    expect(laneFocus(page, "lane:bath.ceiling.w2")).toEqual(new Set(["lane:bath.ceiling.w2"]));  // an .epd without dims
    expect(laneFocus(page, "wire:wire_1")).toBeNull();
    expect(laneFocus(page, "lane:hall.ceiling.w9")).toBeNull();
    expect(laneFocus(page, null)).toBeNull();
  });
});
