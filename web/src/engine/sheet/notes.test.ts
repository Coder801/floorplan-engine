import { describe, expect, it } from "vitest";
import { note } from "@/shared/testData";
import type { Box } from "@/shared/types";
import { DRAFT_PIN, draftPin, objectBoxes, pinAt, pinCentre, sheetPins } from "./notes";

// Base sheet: x' = 0.01·x + 10, y' = 300 − 0.01·y
const model: [number, number, number] = [0.01, 10, 300];

describe("pins on a sheet", () => {
  const items = [
    { o: "point:p1", l: "E-SOCKET", box: [20, 30, 24, 34] as Box },
    { o: "point:p1", l: "E-TEXT", box: [24, 30, 30, 32] as Box },
    { o: "wall:kitchen.w1", l: "A-WALL", box: [0, 0, 100, 4] as Box },
    { o: "wire:wire_1", l: "W-CABLE", box: [0, 0, 1, 1] as Box },
    { l: "A-TEXT", box: [0, 0, 1, 1] as Box },
  ];
  const all = (it: { l: string }) => it.l !== "E-TEXT";
  const boxes = objectBoxes(items, all, (o) => o.startsWith("point:") || o.startsWith("wall:"));

  it("boxes of the objects a tab shows, only of what takes a pin", () => {
    expect(boxes.get("point:p1")).toEqual([20, 30, 24, 34]);
    expect(boxes.has("wire:wire_1")).toBe(false);
  });

  it("a point's pin at the centre of its primitives; a wall's — at the click converted back", () => {
    const pins = sheetPins([
      note({ id: "a" }),
      note({ id: "b", number: 2, anchor: { key: "wall:kitchen.w1", sheet: "plan", at: { plan: [1000, 29800] }, present: true } }),
    ], model, boxes, false);
    expect(pins.map((p) => [p.id, p.at])).toEqual([["a", [22, 32]], ["b", [20, 2]]]);
  });

  it("the draft pin: where a note on its element stands, after the pins there; none off the tab", () => {
    const pins = sheetPins([note({ id: "a" })], model, boxes, false);
    const point = draftPin({ key: "point:p1", sheet: "electrical", at: { plan: [0, 0] } }, model, boxes, pins);
    expect(point).toMatchObject({ id: DRAFT_PIN, draft: true, at: [22, 32], slot: 1 });
    expect(draftPin({ key: "wall:kitchen.w1", sheet: "plan", at: { plan: [1000, 29800] } }, model, boxes, pins)?.at).toEqual([20, 2]);
    expect(draftPin({ key: "wall:kitchen.w1", sheet: "elevations", at: { wall: "kitchen.w1", x: 10, y: 10 } }, model, boxes, [])?.at).toEqual([50, 2]);
    expect(draftPin({ key: "point:p9", sheet: "plan", at: { plan: [0, 0] } }, model, boxes, pins)).toBeNull();
    expect(draftPin(null, model, boxes, pins)).toBeNull();
  });

  it("a wall note left on an elevation: at the server's plan point on the face, without it — the middle of the wall", () => {
    const at = { wall: "kitchen.w1", x: 100, y: 900 };
    const [withPlan] = sheetPins([note({ anchor: { key: "wall:kitchen.w1", sheet: "elevations", at: { ...at, plan: [3000, 29900] }, present: true } })],
                                 model, boxes, false);
    expect(withPlan.at).toEqual([40, 1]);
    const [without] = sheetPins([note({ anchor: { key: "wall:kitchen.w1", sheet: "elevations", at, present: true } })], model, boxes, false);
    expect(without.at).toEqual([50, 2]);
  });

  it("a tab without the element has no pin; a gone element (present false) — a grey pin at the plan click", () => {
    const pins = sheetPins([
      note({ id: "here-not", anchor: { key: "point:p1", sheet: "plan", at: { plan: [0, 0] }, present: true } }),
      note({ id: "gone", anchor: { key: "point:deleted", sheet: "electrical", at: { plan: [1000, 2000] }, present: false } }),
      note({ id: "gone-elev", anchor: { key: "point:deleted", sheet: "elevations", at: { wall: "kitchen.w1", x: 1, y: 1 }, present: false } }),
    ], model, new Map(), false);
    expect(pins.map((p) => [p.id, p.gone, p.at])).toEqual([["gone", true, [20, 280]]]);
    // gone even where the tab still draws the key (the latest build is newer than the loaded sheets)
    const [stale] = sheetPins([note({ anchor: { key: "point:p1", sheet: "electrical", at: { plan: [1000, 2000] }, present: false } })], model, boxes, false);
    expect(stale.gone).toBe(true);
  });

  it("closed and resolved are hidden unless asked; applied is marked; two on one point side by side", () => {
    const notes = [note({ id: "a" }), note({ id: "b", state: "applied" }), note({ id: "c", state: "resolved" })];
    expect(sheetPins(notes, model, boxes, false).map((p) => [p.id, p.applied, p.slot])).toEqual([["a", false, 0], ["b", true, 1]]);
    expect(sheetPins(notes, model, boxes, true).map((p) => [p.id, p.live])).toEqual([["a", true], ["b", true], ["c", false]]);
  });

  it("no plan, no pins", () => {
    expect(sheetPins([note()], null, boxes, true)).toEqual([]);
  });

  it("a pin is hit on its circle above the element, the last one on top", () => {
    const pins = sheetPins([note({ id: "a" }), note({ id: "b" })], model, boxes, false);
    const scale = 10;  // px per sheet mm
    const [cx, cy] = pinCentre(pins[0], scale);
    expect(pinAt(pins, cx, cy, scale)).toBe("a");
    const [bx, by] = pinCentre(pins[1], scale);
    expect(pinAt(pins, bx, by, scale)).toBe("b");
    expect(pinAt(pins, 22, 32 + 5, scale)).toBeNull();
  });
});
