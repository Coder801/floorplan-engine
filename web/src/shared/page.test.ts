import { describe, expect, it } from "vitest";
import { briefCard, colorKey, filteredKeys, groupColors, objectColors, inRings, PageIndex, rowPicked, rowSelection } from "./page";
import type { Page, TableRow, XY } from "./types";

const square = (a: number, b: number): XY[] => [[a, a], [b, a], [b, b], [a, b], [a, a]];

describe("выделение строкой таблицы", () => {
  const chains = { "point:a": ["wire:w1", "box:b", "point:a"] };
  it("объекты строки с их линиями целиком", () => {
    expect(rowSelection(null, ["point:a", "point:c"], chains)).toEqual(new Set(["point:a", "wire:w1", "box:b", "point:c"]));
  });
  it("повторный клик снимает выделение, другая строка — заменяет", () => {
    const picked = rowSelection(null, ["point:a"], chains);
    expect(rowSelection(picked, ["point:a"], chains)).toBeNull();
    expect(rowSelection(picked, ["point:c"], chains)).toEqual(new Set(["point:c"]));
  });
  it("трасса на листе подсвечивает строку своей группы, чужие — нет", () => {
    const route = new Set(["wire:w1", "box:b", "point:a"]);
    expect(rowPicked(route, ["point:a", "point:x", "wire:w1", "wire:w9"])).toBe(true);
    expect(rowPicked(route, ["point:y", "wire:w2"])).toBe(false);
    expect(rowPicked(null, ["point:a"])).toBe(false);
    expect(rowPicked(route, undefined)).toBe(false);
  });
});

describe("скрытые группы", () => {
  const groups = { QF1: ["wire:w1", "point:a"], QF2: ["box:b"] };
  it("объекты скрытых групп; без фильтра и на листе без групп — ничего", () => {
    expect(filteredKeys(groups, new Set(["QF2"]))).toEqual(new Set(["wire:w1", "point:a"]));
    expect(filteredKeys(groups, null).size).toBe(0);
    expect(filteredKeys(undefined, new Set()).size).toBe(0);
  });
});

describe("wall areas", () => {
  it("counts a point inside the outer ring and outside a hole", () => {
    const rings = [square(0, 10), square(4, 6)];
    expect(inRings(rings, 2, 2)).toBe(true);
    expect(inRings(rings, 5, 5)).toBe(false);
    expect(inRings(rings, 12, 5)).toBe(false);
  });

  it("finds the wall under a point between hatch strokes", () => {
    const page = { areas: { "wall:a.w1": [square(0, 10)] }, objects: { "wall:a.w1": { title: "", rows: [] } } };
    const index = new PageIndex(page as unknown as Page);
    expect(index.areaAt(5, 5)).toBe("wall:a.w1");
    expect(index.areaAt(20, 5)).toBeNull();
  });

  it("has no areas on a sheet without the key", () => {
    expect(new PageIndex({} as Page).areaAt(5, 5)).toBeNull();
  });
});

describe("what is selected on a sheet", () => {
  const other = {
    "wall:a.w1": { title: "", rows: [] }, "opening:d": { title: "", rows: [] },
    "room:a": { title: "", rows: [] }, "dimension:a.w1": { title: "", rows: [] },
    "wire:w1": { title: "", rows: [] },
  };
  const onStage = (stage: string) =>
    new PageIndex({ stage, objects: { "point:p": { title: "", rows: [] } } } as unknown as Page, other);

  it.each(["electrical", "lighting", "wiring", "floor_heating", "fixings"])("%s: electrics only, the building is a backdrop", (stage) => {
    const index = onStage(stage);
    for (const o of ["wall:a.w1", "opening:d", "room:a", "dimension:a.w1"]) expect(index.interactive(o)).toBe(false);
    expect(index.interactive("point:p")).toBe(true);
    expect(index.interactive("wire:w1")).toBe(true);  // a layer of another electrics sheet
  });

  it.each(["plan", "floor_heating"])("%s: furniture is selected", (stage) => {
    const index = new PageIndex({ stage, objects: { "furniture:sofa": { title: "", rows: [] } } } as unknown as Page);
    expect(index.interactive("furniture:sofa")).toBe(true);
  });

  it("elevations: the wall drawing is a backdrop, not selected by the cursor", () => {
    const index = new PageIndex({ stage: "elevations", objects: { "elevation:a.w1": { title: "", rows: [] } } } as unknown as Page);
    expect(index.interactive("elevation:a.w1")).toBe(false);
    expect(index.interactive("point:p")).toBe(false);  // not on this sheet; its own points stay as they are
  });

  it("wiring: a point gets the card of its line; a point with joints its own, the line stays its chain", () => {
    const wire = { title: "QF2: К1 → Розетка", rows: [] };
    const joint = { title: "Розетка · № 3", rows: [], splice: { method: "wago", deep_mm: 60, in: null, out: [], devices: 1, joints: [] } } as const;
    const index = new PageIndex({
      stage: "wiring", objects: { "wire:w1": wire, "wire:w2": wire, "point:j": joint },
      chains: { "point:a": ["wire:w1", "point:a"], "point:j": ["wire:w1", "point:j", "wire:w2"] },
    } as unknown as Page);
    expect(index.card("point:a")).toBe(wire);
    expect(index.card("point:j")).toBe(joint);
    expect(index.interactive("point:j")).toBe(true);
    expect(index.chainOf("point:j")).toEqual(new Set(["point:j", "wire:w1", "wire:w2"]));
  });

  it("keeps the building selectable on other sheets", () => {
    expect(onStage("plumbing").interactive("wall:a.w1")).toBe(true);
    expect(onStage("plan").interactive("dimension:a.w1")).toBe(true);
  });
});

describe("card of the simple mode", () => {
  const rows: [string, string][] = [["Автомат (группа)", "QF1"], ["Кабель", "3x1.5"]];
  it("a line shows its short card", () => {
    const brief = { title: "ЩР → К1", rows: [["Трасса", "по потолку"]] as [string, string][] };
    expect(briefCard("wire:w1", { title: "QF1: ЩР → К1", rows, brief })).toBe(brief);
  });
  it("a line of an old build: the title only", () => {
    expect(briefCard("box:b1", { title: "Коробка К1", rows })).toEqual({ title: "Коробка К1", rows: [] });
  });
  it("other objects keep their card", () => {
    const card = { title: "Розетка", rows };
    expect(briefCard("point:s1", card)).toBe(card);
  });
});

describe("цвета групп для схем вне холста", () => {
  it("из строк таблиц с группой и цветом, первая встреченная выигрывает", () => {
    const table = (rows: TableRow[]) => ({ title: "Группы", columns: [], align: [], rows });
    const pages = [
      { tables: [table([{ cells: ["QF1"], group: "QF1", color: "#f28e2b" }, { cells: ["Итого"] }])] },
      { tables: [table([{ cells: ["QF1"], group: "QF1", color: "#000000" }, { cells: ["QF2"], group: "QF2", color: "#d4a72c" }])] },
      {},
    ] as Page[];
    expect(groupColors(pages)).toEqual({ QF1: "#f28e2b", QF2: "#d4a72c" });
  });
});

describe("цвета линий проводки по группам", () => {
  it("объекты page.groups берут цвет своей группы, группа без цвета пропускается", () => {
    const table = { title: "Группы", columns: [], align: [], rows: [{ cells: ["QF1"], group: "QF1", color: "#f28e2b" }] };
    const pages = [
      { tables: [table], groups: { QF1: ["wire:w1", "box:b1"], QF9: ["wire:w9"] } },
    ] as unknown as Page[];
    const colors = objectColors(pages);
    expect(colors.get("wire:w1")).toBe("#f28e2b");
    expect(colors.get("box:b1")).toBe("#f28e2b");
    expect(colors.has("wire:w9")).toBe(false);
  });

  it("подпись длины идёт с цветом своей линии", () => {
    expect(colorKey("wire_len:wire_3")).toBe("wire:wire_3");
    expect(colorKey("box:b1")).toBe("box:b1");
  });
});
