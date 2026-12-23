import { describe, expect, it } from "vitest";
import type { Item, Page } from "@/shared/types";
import { buildDrawing, DRAWING_STAGES, drawingLayers, isLabel, layerGroup, layerRows, layerShown, objectLayers, shiftOf, stageOfObject } from "./drawing";

const item = (l: string, d: string, o?: string): Item => ({ k: "s", c: "#000000", l, d, o });

// A 100×100 sheet with a 10…90 viewport; model is the model offset on the sheet
const page = (name: string, tx: number, items: Item[], extra: Partial<Page> = {}): Page => ({
  name, format: "A4", size: [100, 100], background: "#ffffff", items,
  view: [10 + tx, 10, 90 + tx, 90], model: [0.02, tx, 100], ...extra,
});

describe("shiftOf", () => {
  it("переводит лист на лист через общую модель", () => {
    const a = page("a", 0, []), b = page("b", 30, []);
    expect(shiftOf(b, a)).toEqual({ f: 1, dx: -30, dy: 0 });
    expect(shiftOf(a, a)).toEqual({ f: 1, dx: 0, dy: 0 });
  });

  it("учитывает разный масштаб листов", () => {
    const a = page("a", 0, [], { model: [0.02, 0, 100] });
    const b = page("b", 0, [], { model: [0.01, 10, 50] });
    const s = shiftOf(b, a);
    // model point (1000, 1000): (20, 40) on b, (20, 80) on a
    expect(s.f * 20 + s.dx).toBeCloseTo(20);
    expect(s.f * 40 + s.dy).toBeCloseTo(80);
  });
});

describe("buildDrawing", () => {
  const plan = page("plan", 0, [
    item("A-WALL", "M20 20L80 20"), item("A-DIMS", "M20 15L80 15", "dimension:w1"),
    item("A-SHEET", "M0 0L100 0"), item("A-TEXT", "M95 95L99 99"),  // frame and text outside the view
  ], { objects: { "dimension:w1": { title: "Размер", rows: [] } } });
  const elec = page("electrical", 30, [
    item("A-WALL", "M50 20L110 20"), item("E-SOCKET", "M60 30L62 30", "point:s1"),
  ], { objects: { "point:s1": { title: "Розетка", rows: [] } } });
  const d = buildDrawing([plan, elec]);

  it("берёт слой с первого листа, где он есть, и не повторяет копии", () => {
    expect(d.items.map((i) => i.l)).toEqual(["A-WALL", "A-DIMS", "E-SOCKET"]);
  });

  it("переносит примитивы чужого листа на base", () => {
    const socket = d.items.find((i) => i.l === "E-SOCKET")!;
    expect(socket.box).toEqual([30, 30, 32, 30]);
    expect(d.view).toEqual([10, 10, 90, 90]);
  });

  it("помнит свои слои каждого листа — набор вкладки", () => {
    expect([...d.own.get(plan)!].sort()).toEqual(["A-DIMS", "A-WALL"]);
    expect([...d.own.get(elec)!].sort()).toEqual(["A-WALL", "E-SOCKET"]);
    expect([...drawingLayers(d).keys()]).toEqual(["A-WALL", "A-DIMS", "E-SOCKET"]);
  });

  it("собирает карточки всех листов", () => {
    expect(Object.keys(d.objects).sort()).toEqual(["dimension:w1", "point:s1"]);
  });

  it("линии размеров из слоя 0 — в слое размеров", () => {
    const one = buildDrawing([page("p", 0, [item("0", "M20 15L80 15", "dimension:w1"), item("0", "M20 20L30 20")])]);
    expect(one.items.map((i) => i.l)).toEqual(["A-DIMS", "0"]);
  });

  it("лист без model — чертёж из одного листа", () => {
    const panel = page("panel", 0, [item("E-PANEL", "M20 20L30 30")], { model: undefined });
    const one = buildDrawing([panel, elec]);
    expect(one.pages).toEqual([panel]);
  });
});

describe("DRAWING_STAGES", () => {
  it("тёплый пол и сантехника — листы общего чертежа, щит и развёртки — свои", () => {
    expect(["plan", "electrical", "wiring", "plumbing", "floor_heating"].every((st) => DRAWING_STAGES.has(st))).toBe(true);
    expect(["panel", "elevations", "points"].some((st) => DRAWING_STAGES.has(st))).toBe(false);
  });
});

describe("objectLayers", () => {
  it("слой объекта — первый не текстовый: 3D прячет объект вместе с ним", () => {
    const d = buildDrawing([page("p", 0, [
      item("E-TEXT", "M20 20L22 20", "point:s1"), item("E-SOCKET", "M20 30L22 30", "point:s1"),
      item("W-CABLE", "M20 40L60 40", "wire:w1"),
    ])]);
    expect(Object.fromEntries(objectLayers(d))).toEqual({ "point:s1": "E-SOCKET", "wire:w1": "W-CABLE" });
  });
});

describe("layerShown", () => {
  const own = new Set(["A-WALL"]);
  it("свой слой виден, пока не выключен; чужой — если включён", () => {
    expect(layerShown(own, new Set(), new Set(), "A-WALL")).toBe(true);
    expect(layerShown(own, new Set(["A-WALL"]), new Set(), "A-WALL")).toBe(false);
    expect(layerShown(own, new Set(), new Set(), "A-DIMS")).toBe(false);
    expect(layerShown(own, new Set(), new Set(["A-DIMS"]), "A-DIMS")).toBe(true);
  });

  it("кабель виден, пока не выключена ни одна его строка", () => {
    const l = "W-CABLE-SOCKET-RCD-FLOOR", cables = new Set([l]);
    expect(layerRows(l)).toEqual(["W-CABLE-SOCKET", "W-CABLE-RCD", "W-CABLE-FLOOR"]);
    expect(layerShown(cables, new Set(), new Set(), l)).toBe(true);
    for (const row of layerRows(l)) expect(layerShown(cables, new Set([row]), new Set(), l)).toBe(false);
    expect(layerShown(cables, new Set(["W-CABLE-LIGHT", "W-CABLE-NORCD"]), new Set(), l)).toBe(true);
  });

  it("кабель с другого листа включается своим видом", () => {
    const l = "W-CABLE-LIGHT";
    expect(layerShown(own, new Set(), new Set(), l)).toBe(false);
    expect(layerShown(own, new Set(), new Set(["W-CABLE-LIGHT"]), l)).toBe(true);
    expect(layerShown(own, new Set(["W-CABLE-NORCD"]), new Set(["W-CABLE-LIGHT"]), l)).toBe(false);
  });

  it("старый .epd и слаботочка: только свои строки", () => {
    expect(layerRows("W-CABLE")).toEqual(["W-CABLE-CEILING"]);
    expect(layerRows("W-CABLE-FLOOR")).toEqual(["W-CABLE-FLOOR"]);
    expect(layerRows("W-CABLE-LOW")).toEqual(["W-CABLE-LOW", "W-CABLE-CEILING"]);
    expect(layerRows("A-WALL")).toEqual(["A-WALL"]);
  });
});

describe("layerGroup", () => {
  it("раскладывает строки «Слоёв» по разделам", () => {
    expect(["E-SOCKET", "E-SWITCH", "E-LIGHT", "E-DATA", "E-LED", "E-BOARD"].map(layerGroup)).toEqual(Array(6).fill("points"));
    expect(["W-CABLE-SOCKET", "W-CABLE-RCD", "W-CABLE-FLOOR", "W-BOX", "E-LINK"].map(layerGroup)).toEqual(Array(5).fill("cables"));
    expect(["E-TEXT", "W-TEXT", "L-TEXT", "A-TEXT", "P-TEXT", "A-DIMS"].map(layerGroup)).toEqual(Array(6).fill("labels"));
    expect(layerGroup("L-LED")).toBe("points");
    expect(["A-WALL", "A-DOOR", "A-WIND"].map(layerGroup)).toEqual(Array(3).fill("building"));
    expect(["P-COLD", "P-FIXT"].map(layerGroup)).toEqual(["plumbing", "plumbing"]);
    expect(["E-FLOORHEAT", "E-FLOORHEAT-LEAD", "E-FLOORHEAT-SENSOR", "E-FLOORHEAT-ZONE"].map(layerGroup)).toEqual(Array(4).fill("heating"));
    expect(layerGroup("E-FLOORHEAT-TEXT")).toBe("labels");
    expect(layerGroup("F-FURN")).toBe("furniture");
    expect(layerGroup("0")).toBe("other");
    expect(layerGroup("M-FIX")).toBe("fixings");  // rows, spots and wall drops on a ceiling view
  });
});

describe("isLabel", () => {
  const item = (k: "f" | "s", l: string): Item => ({ k, l, c: "#000000", d: "M0 0L1 1" });
  it("is a filled string on a labels layer", () => {
    expect(isLabel(item("f", "A-DIMS"))).toBe(true);
    expect(isLabel(item("f", "A-TEXT"))).toBe(true);
    expect(isLabel(item("f", "E-TEXT"))).toBe(true);
  });
  it("is not a line or a fill elsewhere", () => {
    expect(isLabel(item("s", "A-DIMS"))).toBe(false);
    expect(isLabel(item("f", "E-SOCKET"))).toBe(false);
    expect(isLabel(item("f", "M-FIX"))).toBe(false);  // a row number stays the size of its mark
    expect(isLabel(item("f", "A-SHEET"))).toBe(false);
  });
});

describe("stageOfObject", () => {
  const plan = page("plan", 0, [item("A-WALL", "M20 20L80 20", "room:hall")], { stage: "plan", objects: { "room:hall": { title: "Коридор", rows: [] } } });
  const elec = page("electrical", 0, [item("E-SOCKET", "M60 30L62 30", "point:s1")], {
    stage: "electrical", objects: { "point:s1": { title: "Розетка", rows: [] }, "device:QF1": { title: "Автомат", rows: [] } },
  });
  const wiring = page("wiring", 0, [item("W-CABLE", "M20 30L60 30", "wire:w1"), item("E-SOCKET", "M60 30L62 30", "point:s1")], { stage: "wiring" });
  const d = buildDrawing([plan, elec, wiring]);

  it("лист, который рисует объект первым", () => {
    expect(stageOfObject(d, "point:s1")).toBe("electrical");
    expect(stageOfObject(d, "wire:w1")).toBe("wiring");
    expect(stageOfObject(d, "room:hall")).toBe("plan");
  });

  it("без рисунка — лист с карточкой, иначе нет листа", () => {
    expect(stageOfObject(d, "device:QF1")).toBe("electrical");
    expect(stageOfObject(d, "box:b9")).toBeNull();
  });
});
