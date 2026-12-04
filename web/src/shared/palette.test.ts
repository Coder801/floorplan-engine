import { afterEach, describe, expect, it } from "vitest";
import { palette, screenColor, screenItemColor } from "./palette";

const light = { ...palette };
const dark = () => Object.assign(palette, { ink: "#d4d4d4", paper: "#121314", wallHatch: "#a3a8ae" });

afterEach(() => { Object.assign(palette, light); });

describe("screenColor", () => {
  it("in the light theme every colour is the sheet's own", () => {
    expect(screenColor("#000000")).toBe("#000000");
    expect(screenColor("#ffffff")).toBe("#ffffff");
  });

  it("in the dark theme black becomes ink, white paper, colours stay", () => {
    dark();
    expect(screenColor("#000000")).toBe("#d4d4d4");
    expect(screenColor("#ffffff")).toBe("#121314");
    expect(screenColor("#e53935")).toBe("#e53935");
  });
});

describe("screenItemColor", () => {
  const hatch = { c: "#ff7f00", l: "A-WALL", k: "s" };

  it("the wall hatch takes the theme's colour in the dark theme", () => {
    dark();
    expect(screenItemColor(hatch)).toBe("#a3a8ae");
  });

  it("the wall outline and fill, and coloured lines of other layers, are coloured as before", () => {
    dark();
    expect(screenItemColor({ c: "#000000", l: "A-WALL", k: "s" })).toBe("#d4d4d4");
    expect(screenItemColor({ c: "#ffffff", l: "A-WALL", k: "f" })).toBe("#121314");
    expect(screenItemColor({ c: "#ff7f00", l: "E-SOCKET", k: "s" })).toBe("#ff7f00");
  });

  it("in the light theme the hatch keeps the sheet's orange", () => {
    expect(screenItemColor(hatch)).toBe("#ff7f00");
  });
});
