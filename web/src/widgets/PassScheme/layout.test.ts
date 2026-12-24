import { describe, expect, it } from "vitest";
import { doorPass, lowPass } from "./mock";
import { FLAT_RATIO, PX_MM, sleeveFace, wallCut } from "./layout";

describe("sleeveFace", () => {
  it("draws a sleeve to scale and every cable of a line, inside the inner circle", () => {
    const [big, small] = doorPass().items.map(sleeveFace);
    expect(big.r).toBeCloseTo(20 * PX_MM);
    expect(small.r).toBeCloseTo(12.5 * PX_MM);
    expect(big.glyphs).toHaveLength(6);  // five lines, one of two cables
    expect(big.glyphs.filter((g) => g.key === "wire:wire_5")).toHaveLength(2);
    for (const f of [big, small]) {
      for (const g of f.glyphs) {
        expect(g.w / g.h).toBeCloseTo(FLAT_RATIO);
        expect(Math.hypot(Math.abs(g.x) + g.w / 2, Math.abs(g.y) + g.h / 2)).toBeLessThanOrEqual(f.ri);
      }
    }
  });

  it("low-voltage cables are round, the last row centred", () => {
    const [f] = lowPass().items.map(sleeveFace);
    expect(f.glyphs.map((g) => g.shape)).toEqual(["round", "round"]);
    expect(f.glyphs[0].w).toBe(f.glyphs[0].h);
    expect(f.glyphs[0].x).toBeCloseTo(-f.glyphs[1].x);
  });

  it("an empty sleeve has no glyphs", () => {
    expect(sleeveFace({ d: 20, inner: 17.6, by_section: true, cables: [] }).glyphs).toEqual([]);
  });
});

describe("wallCut", () => {
  it("fits the wall and the sleeve ends into the width, the ends at least a few px", () => {
    const cut = wallCut(doorPass(), 240)!;
    expect(cut.sleeve[1] - cut.sleeve[0]).toBe(232);
    expect(cut.wall[0] - cut.sleeve[0]).toBeGreaterThanOrEqual(7);
    expect(cut.sleeve[1] - cut.wall[1]).toBeCloseTo(cut.wall[0] - cut.sleeve[0]);
    const thick = wallCut(doorPass({ wall_mm: 600 }), 240)!;
    expect(thick.wall[0] - thick.sleeve[0]).toBe(7);
  });

  it("no cut without the wall thickness", () => {
    expect(wallCut(lowPass(), 240)).toBeNull();
  });
});
