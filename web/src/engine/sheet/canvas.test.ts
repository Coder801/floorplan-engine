import { describe, expect, it } from "vitest";
import { ofRow, onView } from "./canvas";

describe("objects of a ceiling view", () => {
  it("lanes, boxes and fixings are pinned by a click, not selected", () => {
    expect(["lane:k.ceiling.w1", "vbox:k.ceiling.box_1", "frow:k.ceiling.Р3", "fix:k.ceiling.Р3.2", "clamp:k.w1.130"].every(onView)).toBe(true);
    expect(["wire:w1", "box:box_1", "point:s1"].some(onView)).toBe(false);
  });
  it("a fixing row lights its own spots", () => {
    expect(ofRow("frow:k.ceiling.Р3", "fix:k.ceiling.Р3.2")).toBe(true);
    expect(ofRow("frow:k.ceiling.Р3", "fix:k.ceiling.Р31.2")).toBe(false);
    expect(ofRow("frow:k.ceiling.Р3", "fix:k.floor.Р3.2")).toBe(false);
    expect(ofRow("fix:k.ceiling.Р3.1", "fix:k.ceiling.Р3.2")).toBe(false);
    expect(ofRow(null, "fix:k.ceiling.Р3.2")).toBe(false);
  });
});
