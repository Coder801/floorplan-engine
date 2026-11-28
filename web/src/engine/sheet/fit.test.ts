import { describe, expect, it } from "vitest";
import { freeArea, place, underLegend, type Box } from "./fit";

const W = 1000, H = 600, PAD = 16;
const legend = { right: 312, bottom: 200 };

describe("place", () => {
  it("centres the box in the area at the largest scale that fits", () => {
    const p = place([0, 0, 100, 50], { x: 100, y: 0, w: 400, h: 300 }, 0);
    expect(p.scale).toBe(4);
    expect(p.ox + 50 * p.scale).toBe(300);  // the box centre is the area centre
    expect(p.oy + 25 * p.scale).toBe(150);
  });
});

describe("freeArea", () => {
  it("the whole screen without a legend or when the drawing clears it", () => {
    const whole = { x: 0, y: 0, w: W - 52, h: H };
    expect(freeArea([0, 0, 1000, 1000], W, H, 52, null, PAD)).toEqual(whole);
    // A tall narrow drawing in the middle never reaches the corner
    expect(freeArea([0, 0, 100, 1000], W, H, 52, { right: 200, bottom: 100 }, PAD)).toEqual(whole);
  });

  it("a wide drawing moves below the legend, a tall one beside it", () => {
    const wide: Box = [0, 0, 4000, 1000], tall: Box = [0, 0, 1000, 1400];
    expect(freeArea(wide, W, H, 52, legend, PAD)).toEqual({ x: 0, y: 200, w: W - 52, h: H - 200 });
    expect(freeArea(tall, W, H, 52, legend, PAD)).toEqual({ x: 312, y: 0, w: W - 52 - 312, h: H });
  });

  it("the chosen strip clears the legend", () => {
    for (const box of [[0, 0, 4000, 1000], [0, 0, 1000, 1400], [0, 0, 1000, 600]] as Box[]) {
      const p = place(box, freeArea(box, W, H, 52, legend, PAD), PAD);
      expect(underLegend(box, p, legend)).toBe(false);
    }
  });
});
