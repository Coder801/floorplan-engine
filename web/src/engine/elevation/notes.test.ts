import { describe, expect, it } from "vitest";
import { note } from "@/shared/testData";
import { wallDraft, wallMm, wallPins, type PinWall } from "./notes";

const wall: PinWall = {
  key: "elevation:kitchen.w1", length: 3600, height: 2700, face: [[0, 0], [3600, 0]],
  points: [{ key: "point:p1", x: 400, y: 300 }],
};

describe("pins on an elevation", () => {
  it("a point of this wall — at the point; a wall note — at its click in wall mm", () => {
    const pins = wallPins([
      note({ id: "a" }),
      note({ id: "b", anchor: { key: "wall:kitchen.w1", sheet: "elevations", at: { wall: "kitchen.w1", x: 1200, y: 900, plan: [1200, 0] }, present: true } }),
    ], wall, false);
    expect(pins.map((p) => [p.id, p.at, p.point])).toEqual([["a", [400, 300], "point:p1"], ["b", [1200, 900], null]]);
  });

  it("a wall note left on the plan: the click projected onto the face, half way up", () => {
    const n = note({ anchor: { key: "wall:kitchen.w1", sheet: "plan", at: { plan: [1500, 120] }, present: true } });
    expect(wallPins([n], wall, false)[0].at).toEqual([1500, 1350]);
    expect(wallPins([n], { ...wall, face: undefined }, false)).toEqual([]);
  });

  it("another wall's notes are not here; a point gone from the build (present false) — grey at the click", () => {
    const pins = wallPins([
      note({ id: "other", anchor: { key: "wall:kitchen.w2", sheet: "elevations", at: { wall: "kitchen.w2", x: 1, y: 1 }, present: true } }),
      note({ id: "moved", anchor: { key: "point:elsewhere", sheet: "elevations", at: { wall: "kitchen.w1", x: 5, y: 5 }, present: true } }),
      note({ id: "gone", anchor: { key: "point:p1", sheet: "elevations", at: { wall: "kitchen.w1", x: 700, y: 1100 }, present: false } }),
    ], wall, false);
    expect(pins.map((p) => [p.id, p.gone, p.at])).toEqual([["gone", true, [700, 1100]]]);
  });

  it("the draft on this wall: its point, its click, a plan click on the face; another wall — none", () => {
    expect(wallDraft({ key: "point:p1", sheet: "electrical", at: { plan: [0, 0] } }, wall)).toEqual({ at: [400, 300], point: "point:p1" });
    expect(wallDraft({ key: "wall:kitchen.w1", sheet: "elevations", at: { wall: "kitchen.w1", x: 1200, y: 900 } }, wall)).toEqual({ at: [1200, 900], point: null });
    expect(wallDraft({ key: "wall:kitchen.w1", sheet: "plan", at: { plan: [1500, 0] } }, wall)).toEqual({ at: [1500, 1350], point: null });
    expect(wallDraft({ key: "wall:kitchen.w2", sheet: "plan", at: { plan: [1500, 0] } }, wall)).toBeNull();
    expect(wallDraft(null, wall)).toBeNull();
  });

  it("closed hidden unless asked; a ceiling view has no pins", () => {
    expect(wallPins([note({ state: "closed" })], wall, false)).toEqual([]);
    expect(wallPins([note({ state: "closed" })], wall, true)).toHaveLength(1);
    expect(wallPins([note()], { ...wall, key: "elevation:kitchen.ceiling" }, true)).toEqual([]);
  });

  it("a click in wall mm from the flat view: x from the left corner, y up from the floor", () => {
    expect(wallMm(140, 470, 100, 500, 0.1)).toEqual([400, 300]);
  });
});
