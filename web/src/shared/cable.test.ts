import { describe, expect, it } from "vitest";
import { cableMark, cableParts } from "./cable";

describe("cable marks", () => {
  it("one cable: × and a decimal comma, a mark without sizes as it is", () => {
    expect(cableMark("3x1.5")).toBe("3×1,5");
    expect(cableMark("3x2.5")).toBe("3×2,5");
    expect(cableMark("UTP 4x2x0.5")).toBe("UTP 4×2x0.5");
    expect(cableMark("RG-6")).toBe("RG-6");
  });

  it("a line of several cables: the same ones by count, different ones joined", () => {
    expect(cableParts("2x1.5+2x1.5")).toEqual(["2x1.5", "2x1.5"]);
    expect(cableMark("2x1.5+2x1.5")).toBe("2×(2×1,5)");
    expect(cableMark("3x1.5+2x1.5")).toBe("3×1,5 + 2×1,5");
  });
});
