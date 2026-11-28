import { describe, expect, it } from "vitest";
import i18n from "./i18n";
import {
  alongFace, anchorKey, anchorTitle, filterNotes, gone, mine, noteLive, noteOrder, onSheet, redrawState, roundMm,
  planAt, toModel, toSheet, wallOf, type Model, type RedrawStatus,
} from "./notes";
import { note } from "./testData";

describe("what takes a note pin", () => {
  it("only points and walls; an elevation is its wall, a ceiling view and the rest — no", () => {
    expect(anchorKey("point:kitchen_socket_1")).toBe("point:kitchen_socket_1");
    expect(anchorKey("wall:kitchen.w2")).toBe("wall:kitchen.w2");
    expect(anchorKey("elevation:kitchen.w2")).toBe("wall:kitchen.w2");
    for (const o of ["elevation:kitchen.ceiling", "elevation:kitchen.floor", "wire:wire_3", "box:box_1", "device:QF1",
                     "board:board", "opening:d1", "room:kitchen", "label:a,b", "wall:kitchen", "point:", "", null, undefined]) {
      expect(anchorKey(o), String(o)).toBeNull();
    }
  });

  it("the wall of an elevation or wall key", () => {
    expect(wallOf("elevation:bath.w3")).toBe("bath.w3");
    expect(wallOf("wall:bath.w3")).toBe("bath.w3");
    expect(wallOf("elevation:bath.ceiling")).toBeNull();
    expect(wallOf("point:p1")).toBeNull();
  });
});

describe("sheet mm ↔ model mm", () => {
  // docs/epd-format.md: x' = k·x + tx, y' = ty − k·y (the model's Y goes up, the sheet's down)
  const model: Model = [0.02, 40, 250];
  it("there and back", () => {
    expect(toSheet(model, [1000, 2000])).toEqual([60, 210]);
    expect(toModel(model, [60, 210])).toEqual([1000, 2000]);
    const [x, y] = toModel(model, toSheet(model, [1234.5, -321]));
    expect(x).toBeCloseTo(1234.5); expect(y).toBeCloseTo(-321);
  });
  it("a click is sent in whole millimetres", () => {
    expect(roundMm([1000.4, 1999.6])).toEqual([1000, 2000]);
  });
  it("a plan point on a wall face: mm from the left corner, clamped to the wall", () => {
    const face: [[number, number], [number, number]] = [[0, 0], [3000, 0]];
    expect(alongFace(face, [1200, 150])).toBe(1200);
    expect(alongFace(face, [-50, 0])).toBe(0);
    expect(alongFace(face, [5000, 0])).toBe(3000);
    expect(alongFace([[0, 0], [0, 4000]], [100, 1000])).toBe(1000);
    expect(alongFace([[1, 1], [1, 1]], [0, 0])).toBeNull();
  });
});

describe("the notes list", () => {
  const a = note({ id: "a", number: 1 });
  const b = note({ id: "b", number: 2, state: "applied", anchor: { key: "wall:kitchen.w1", sheet: "elevations", at: { wall: "kitchen.w1", x: 100, y: 900 } } });
  const c = note({ id: "c", number: 3, state: "resolved", mine: false });
  const d = note({ id: "d", number: 4, waiting_for_you: true, anchor: { key: "point:p2", sheet: "plan", at: { plan: [0, 0] } } });

  it("live are open, checking and applied; resolved and closed are not", () => {
    expect([a, b, c].map(noteLive)).toEqual([true, true, false]);
    expect(noteLive({ state: "closed" })).toBe(false);
    expect(noteLive({ state: "checking" })).toBe(true);
  });

  it("filters: this sheet (an elevation — also its wall), open, mine", () => {
    const all = [a, b, c, d];
    expect(filterNotes(all, { here: true, open: false, mine: false }, { stage: "electrical", wall: null }).map((n) => n.id)).toEqual(["a", "c"]);
    expect(filterNotes(all, { here: true, open: false, mine: false }, { stage: "elevations", wall: "kitchen.w1" }).map((n) => n.id)).toEqual(["b"]);
    expect(filterNotes(all, { here: true, open: false, mine: false }, { stage: "elevations", wall: "kitchen.w2" })).toEqual([]);
    expect(filterNotes(all, { here: false, open: true, mine: false }, { stage: null, wall: null }).map((n) => n.id)).toEqual(["a", "b", "d"]);
    expect(filterNotes(all, { here: false, open: false, mine: true }, { stage: null, wall: null }).map((n) => n.id)).toEqual(["a", "b", "d"]);
    expect(onSheet(d, { stage: "plan", wall: null })).toBe(true);
  });

  it("mine and gone are the server's flags", () => {
    expect(mine(note())).toBe(true);
    expect(mine(note({ mine: false }))).toBe(false);
    expect(mine(note({ mine: undefined }))).toBe(false);
    expect(gone(note())).toBe(false);
    expect(gone(note({ anchor: { ...note().anchor, present: false } }))).toBe(true);
    expect(gone(note({ anchor: { ...note().anchor, present: undefined } }))).toBe(false);
  });

  it("the plan point of a click: on a plan sheet, or the server's on the wall face", () => {
    expect(planAt({ plan: [1, 2] })).toEqual([1, 2]);
    expect(planAt({ wall: "k.w1", x: 1, y: 2, plan: [3, 4] })).toEqual([3, 4]);
    expect(planAt({ wall: "k.w1", x: 1, y: 2 })).toBeNull();
  });

  it("live first, waiting for you first among them, then by number", () => {
    expect(noteOrder([c, b, a, d]).map((n) => n.id)).toEqual(["d", "a", "b", "c"]);
  });

  it("what a note is pinned on: the card title, else the point or the wall by id", async () => {
    await i18n.changeLanguage("ru");
    expect(anchorTitle("point:p1", { "point:p1": { title: "Розетка · Кухня" } })).toBe("Розетка · Кухня");
    expect(anchorTitle("point:p1")).toBe("Точка p1");
    expect(anchorTitle("wall:kitchen.w2", null)).toBe("Стена kitchen.w2");
  });
});

describe("the redraw", () => {
  const st = (over: Partial<RedrawStatus>): RedrawStatus => ({ state: "running", version: 14, build: null, error: null, applied: 1, ...over });
  it("waits while queued or running", () => {
    expect(redrawState(st({ state: "queued" }), 14)).toBe("waiting");
    expect(redrawState(st({ state: "running" }), 14)).toBe("waiting");
  });
  it("an outcome of an older version (a restarted server answers by the last build) is not the end", () => {
    expect(redrawState(st({ state: "built", version: 13 }), 14)).toBe("waiting");
    expect(redrawState(st({ state: "idle", version: null }), 14)).toBe("waiting");
  });
  it("built is done; insufficient and failed are failures; a newer version counts", () => {
    expect(redrawState(st({ state: "built" }), 14)).toBe("done");
    expect(redrawState(st({ state: "built", version: 15 }), 14)).toBe("done");
    expect(redrawState(st({ state: "failed", error: "x" }), 14)).toBe("failed");
    expect(redrawState(st({ state: "insufficient", error: "x" }), 14)).toBe("failed");
  });
});
