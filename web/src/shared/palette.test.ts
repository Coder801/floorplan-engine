import { afterEach, describe, expect, it } from "vitest";
import { palette, screenColor, screenItemColor, sheetColor } from "./palette";

const light = { ...palette };
const dark = () => Object.assign(palette, {
  ink: "#d4d4d4", paper: "#121314", wallHatch: "#a3a8ae", sheetCable: "#b9c0c9", sheetBox: "#b9c0c9", sheetSymbol: "#7a8089",
});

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

describe("the Families palette by theme", () => {
  it("a symbol or group colour of the print takes the lighter tone of the theme", () => {
    expect(screenColor("#2f63ad")).toBe("#2f63ad");  // light: the print colour itself
    palette.tones = "dark";
    expect(screenColor("#2f63ad")).toBe("#7ea7e0");
    expect(screenColor("#A06A12")).toBe("#d9a650");
    expect(screenColor("#2f63ad80")).toBe("#7ea7e080");  // the alpha of the sheet stays
    palette.tones = "blueprint";
    expect(screenColor("#2f63ad")).toBe("#9cc0f0");
    expect(screenColor("#e53935")).toBe("#e53935");  // not of the palette: as it is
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

describe("sheetColor", () => {
  const cable = { c: "#f28e2b", l: "W-CABLE-LIGHT", k: "s" };

  it("a cable, its label and the legend sample take the theme's cable ink, whatever the sheet says", () => {
    expect(sheetColor(cable)).toBe("#34465a");
    dark();
    expect(sheetColor(cable)).toBe("#b9c0c9");
    expect(sheetColor({ c: "#34465a", l: "W-CABLE-SOCKET-RCD-FLOOR", k: "f" })).toBe("#b9c0c9");
    expect(sheetColor({ c: "#4e79a7", l: "W-TEXT", k: "s" })).toBe("#b9c0c9");
  });

  it("a box takes the box ink, its white inside and a label backdrop stay paper", () => {
    dark();
    expect(sheetColor({ c: "#ff0000", l: "W-BOX", k: "s" })).toBe("#b9c0c9");
    expect(sheetColor({ c: "#ffffff", l: "W-BOX", k: "f" })).toBe("#121314");
    expect(sheetColor({ c: "#ffffff", l: "W-CABLE-LIGHT", k: "f" })).toBe("#121314");
  });

  it("point symbols are muted on the wiring tab only", () => {
    const socket = { c: "#ff0000", l: "E-SOCKET", k: "s" };
    expect(sheetColor(socket, "wiring")).toBe("#8a9099");
    expect(sheetColor(socket, "electrical")).toBe("#ff0000");
    // coloured lines (store.cableColors): the points keep their colours on the wiring tab too
    expect(sheetColor(socket, "wiring", true)).toBe("#ff0000");
    dark();
    expect(sheetColor(socket, "wiring")).toBe("#7a8089");
  });

  it("the rough-in sheet: fixing marks and row labels take the cable ink, the axes keep their grey", () => {
    dark();
    expect(sheetColor({ c: "#34465a", l: "R-FIX", k: "s" }, "fixings")).toBe("#b9c0c9");
    expect(sheetColor({ c: "#34465a", l: "R-MARK", k: "f" }, "fixings")).toBe("#b9c0c9");
    expect(sheetColor({ c: "#34465a", l: "R-COORD", k: "s" }, "fixings")).toBe("#b9c0c9");
    expect(sheetColor({ c: "#8a9099", l: "R-ROW", k: "s" }, "fixings")).toBe("#8a9099");
  });

  it("a layer without a token keeps the sheet colour, as screenItemColor", () => {
    dark();
    expect(sheetColor({ c: "#000000", l: "A-WALL", k: "s" }, "wiring")).toBe("#d4d4d4");
    expect(sheetColor({ c: "#ff7f00", l: "A-WALL", k: "s" }, "wiring")).toBe("#a3a8ae");
    expect(sheetColor({ c: "#3f6fb5", l: "A-TEXT", k: "f" }, "wiring")).toBe("#3f6fb5");
  });
});
