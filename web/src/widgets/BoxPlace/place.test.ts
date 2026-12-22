import { describe, expect, it } from "vitest";
import { lPlace, place } from "./mock";
import { MIN_BOX, PAD, SKETCH_H, SKETCH_W, sketch } from "./place";

describe("sketch", () => {
  it("помещение вписано в подсказку, ось Y вниз, коробка — в своей точке", () => {
    const g = sketch(place());
    expect(g.w).toBeLessThanOrEqual(SKETCH_W);
    expect(g.h).toBeLessThanOrEqual(SKETCH_H);
    expect(g.left).toBe(PAD);
    expect(g.bottom).toBe(g.h - PAD);
    // 4000 × 3000 at k = 0.0267: the box 3750 from the left, 1350 up from the bottom
    expect(g.centre.x).toBeCloseTo(PAD + 3750 * (SKETCH_H - 2 * PAD) / 3000, 0);
    expect(g.centre.y).toBeCloseTo(g.h - PAD - 1350 * (SKETCH_H - 2 * PAD) / 3000, 0);
    expect(g.outline.split(" ")).toHaveLength(4);
  });

  it("длинное помещение упирается в высоту, коробка не меньше заметной", () => {
    const g = sketch(lPlace());
    expect(g.h).toBe(SKETCH_H);
    expect(g.box.s).toBeGreaterThanOrEqual(MIN_BOX);
    expect(g.box.x + g.box.s / 2).toBeCloseTo(g.centre.x, 0);
  });
});

describe("sketch labels", () => {
  it("коробка у правой стены: Y — слева от своей линии, X — над линией посередине", () => {
    const g = sketch(place());
    expect(g.yNum.anchor).toBe("end");
    expect(g.yNum.x).toBeLessThan(g.centre.x);
    expect(g.xNum.anchor).toBe("middle");
    expect(g.xNum.y).toBeLessThan(g.centre.y);
  });

  it("короткая линия X — число рядом с коробкой; коробка у нижней стены — Y над ней", () => {
    const g = sketch(place({ x: 150, y: 80 }));
    expect(g.xNum.anchor).toBe("start");
    expect(g.xNum.x).toBeGreaterThan(g.centre.x);
    expect(g.yNum.y).toBeLessThan(g.centre.y);
  });
});
