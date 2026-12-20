import { describe, expect, it } from "vitest";
import { parseCeiling, typedCeiling } from "./ceiling";

describe("parseCeiling", () => {
  it("принимает от 2000 до 4000 мм включительно", () => {
    expect(parseCeiling("2000")).toBe(2000);
    expect(parseCeiling("4000")).toBe(4000);
    expect(parseCeiling(" 2750 ")).toBe(2750);
    expect(parseCeiling("2750,5")).toBe(2750.5);
  });
  it("отклоняет вне границ, пустое и не число", () => {
    for (const bad of ["1999", "4001", "", "  ", "abc", "2,7"]) expect(parseCeiling(bad)).toBeNull();
  });
});

describe("typedCeiling", () => {
  it("понимает высоту, как её пишут: мм, см, м, с пробелом в тысячах", () => {
    for (const [text, mm] of [["2900", "2900"], ["2900 мм", "2900"], ["2900мм", "2900"], ["2 900", "2900"], ["2,9 м", "2900"],
      ["2.9", "2900"], ["2,9м.", "2900"], ["290 см", "2900"], ["290", "2900"], ["2.75 m", "2750"], ["3000 MM", "3000"]] as const) {
      expect(typedCeiling(text)).toBe(mm);
    }
  });
  it("не число или вне границ — null", () => {
    for (const bad of ["900", "5 м", "высокий", "2900 км", "", "около 2900"]) expect(typedCeiling(bad)).toBeNull();
  });
});
