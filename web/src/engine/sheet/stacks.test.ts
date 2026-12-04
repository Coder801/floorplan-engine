import { describe, expect, it } from "vitest";
import type { Box } from "@/shared/types";
import { grownBox, isSymbol, labelGrowth, labelPulls, openStacks, pointStacks, symbolCenters } from "./stacks";

// A socket symbol 4×2 mm centred at (x, y)
const socket = (id: string, x: number, y: number) => ({ o: `point:${id}`, l: "E-SOCKET", box: [x - 2, y - 1, x + 2, y + 1] as Box });
const sw = (id: string, x: number, y: number) => ({ o: `point:${id}`, l: "E-SWITCH", box: [x - 1.5, y - 1.5, x + 1.5, y + 1.5] as Box });
const label = (ids: string, x: number, y: number) => ({ o: `label:${ids}`, l: "E-TEXT", box: [x - 3, y - 1, x + 3, y + 1] as Box });

describe("socket stacks", () => {
  it("a stack from the wall into the room: the socket at the wall stays, the rest hide in it", () => {
    // The wall is above, the stack goes down, the label past the last socket
    const items = [socket("a", 100, 10), socket("b", 100, 13.4), socket("c", 100, 16.8), label("a,b,c", 100, 25)];
    const [st] = pointStacks(items);
    expect(st.anchor).toBe("point:a");
    expect(st.rest).toEqual(["point:b", "point:c"]);
    expect(st.shift["point:c"][0]).toBeCloseTo(0);
    expect(st.shift["point:c"][1]).toBeCloseTo(-6.8);
    expect(st.box).toEqual([98, 9, 102, 17.8]);
    expect(st.count).toEqual([102, 11]);  // the room is below: the lower corner
  });

  it("the label order does not matter: the socket at the wall is the farthest from the label", () => {
    const items = [socket("a", 100, 16.8), socket("b", 100, 13.4), socket("c", 100, 10), label("a,b,c", 100, 3)];
    const [st] = pointStacks(items);
    expect(st.anchor).toBe("point:a");
    expect(st.rest).toEqual(["point:b", "point:c"]);
  });

  it("sockets side by side along the wall are other places, not a stack", () => {
    // Both at the wall (x = 451), 6 mm apart along it; the label is to the left
    const items = [socket("a", 451, 193), socket("b", 451, 199), label("a,b", 444, 196)];
    expect(pointStacks(items)).toEqual([]);
  });

  it("switches stack too, apart from the socket of the same place", () => {
    // The outlet at the wall, three switches behind it, the label past the last one
    const items = [socket("o", 100, 10), sw("a", 100, 13.4), sw("b", 100, 18), sw("c", 100, 22.6), label("o,a,b,c", 100, 30)];
    const [st, ...more] = pointStacks(items);
    expect(more).toEqual([]);  // one socket is no stack
    expect(st.key).toBe("label:o,a,b,c|E-SWITCH");
    expect(st.anchor).toBe("point:a");
    expect(st.rest).toEqual(["point:b", "point:c"]);
  });

  it("the stacks of one place open together", () => {
    const items = [socket("a", 100, 10), socket("b", 100, 13.4), sw("c", 100, 17), sw("d", 100, 21), label("a,b,c,d", 100, 30)];
    const stacks = pointStacks(items);
    const both = new Set(["label:a,b,c,d|E-SOCKET", "label:a,b,c,d|E-SWITCH"]);
    expect(openStacks(stacks, null, ["point:d"])).toEqual(both);
    expect(openStacks(stacks, "label:a,b,c,d", [])).toEqual(both);
  });

  it("a switch in the frame is not a socket: one socket is no stack", () => {
    const items = [socket("a", 100, 10), { o: "point:sw", l: "E-SWITCH", box: [98, 12, 102, 14] as Box }, label("a,sw", 100, 20)];
    expect(pointStacks(items)).toEqual([]);
  });

  it("opens by the pointer, a socket under the cursor, selected or lit", () => {
    const items = [socket("a", 100, 10), socket("b", 100, 13.4), label("a,b", 100, 20)];
    const stacks = pointStacks(items);
    expect(openStacks(stacks, null, [null, null, null])).toEqual(new Set());
    const key = "label:a,b|E-SOCKET";
    expect(openStacks(stacks, "label:a,b", [])).toEqual(new Set([key]));
    expect(openStacks(stacks, null, ["point:a"])).toEqual(new Set([key]));
    expect(openStacks(stacks, null, [new Set(["point:b"])])).toEqual(new Set([key]));
    expect(openStacks(stacks, null, [new Set(["point:x"])])).toEqual(new Set());
  });
});

describe("symbols on screen", () => {
  it("points and boxes grow about their centre, the panel and labels do not", () => {
    expect(isSymbol({ o: "point:a", l: "E-SOCKET" })).toBe(true);
    expect(isSymbol({ o: "box:b1", l: "W-BOX" })).toBe(true);
    expect(isSymbol({ o: "board:board", l: "E-BOARD" })).toBe(false);
    expect(isSymbol({ o: "label:a", l: "E-TEXT" })).toBe(false);
    expect(isSymbol({ o: "led_strip:s", l: "E-LED" })).toBe(false);
    const c = symbolCenters([socket("a", 10, 20), { o: "point:a", l: "E-SOCKET", box: [8, 21, 12, 23] }]).get("point:a")!;
    expect(c).toEqual([10, 21]);
    expect(grownBox([8, 19, 12, 23], c, 1.25)).toEqual([7.5, 18.5, 12.5, 23.5]);
  });
});

describe("labelGrowth", () => {
  const sym = (o: string, box: Box) => ({ o, l: "E-SOCKET", box });
  const lab = (o: string, box: Box) => ({ o, l: "E-TEXT", box });

  it("a label right of its socket grows from its left edge, away from the socket", () => {
    const g = labelGrowth([sym("point:s1", [0, 0, 4, 4]), lab("label:s1", [5, 1, 15, 3])], 1.6, 1.25).get("label:s1")!;
    expect(g.at).toEqual([5, 2]);
    expect(grownBox([5, 1, 15, 3], g.at, 1.6)[0]).toBe(5);
  });

  it("a label left of its socket grows from its right edge", () => {
    const g = labelGrowth([sym("point:s1", [20, 0, 24, 4]), lab("label:s1", [5, 1, 19, 3])], 1.6, 1.25).get("label:s1")!;
    expect(g.at).toEqual([19, 2]);
  });

  it("a label under its socket grows downwards about the socket's axis", () => {
    const g = labelGrowth([sym("point:s1", [8, 0, 12, 4]), lab("label:s1", [5, 5, 15, 7])], 1.6, 1.25).get("label:s1")!;
    expect(g.at).toEqual([10, 5]);
  });

  it("the label keeps the sheet gap, grown with the text, off the grown socket", () => {
    // The sheet's gap 0.1 is 0.16 on screen; the socket grows 1.25x about its centre, its right edge
    // goes from 4 to 4.5 over the label's left edge 4.1: the label moves by 0.4 + 0.16
    const g = labelGrowth([sym("point:s1", [0, 0, 4, 4]), lab("label:s1", [4.1, 1, 14, 3])], 1.6, 1.25).get("label:s1")!;
    expect(g.gap).toBeCloseTo(0.16);
    expect(g.shift[0]).toBeCloseTo(0.56);
    expect(g.shift[1]).toBe(0);
  });

  it("a shared label holds all its points; a label without a symbol on the sheet is left alone", () => {
    const items = [sym("point:a", [0, 0, 4, 4]), sym("point:b", [0, 6, 4, 10]), lab("label:a,b", [6, 4, 16, 6]), lab("label:x", [30, 0, 40, 2])];
    const g = labelGrowth(items, 1.6, 1.25);
    expect(g.get("label:a,b")!.at).toEqual([6, 5]);
    expect(g.has("label:x")).toBe(false);
  });
});

describe("labelPulls", () => {
  // A socket at the wall, the internet socket beside it, the shared label past them (the sheet's gap 2)
  const items = [
    { o: "point:s", l: "E-SOCKET", box: [0, 0, 2, 4] as Box },
    { o: "point:d", l: "E-DATA", box: [2.5, 0, 4.5, 4] as Box },
    { o: "label:s,d", l: "E-TEXT", box: [6.5, 1, 16, 3] as Box },
  ];
  const gaps = new Map([["label:s,d", 2]]);  // the gap on screen (labelGrowth)

  it("the sockets view hides the internet socket: the label comes to the socket, keeping its gap", () => {
    const pulls = labelPulls(items, (l) => l !== "E-DATA", gaps);
    expect(pulls.get("label:s,d")![0]).toBeCloseTo(-2.5);
    expect(pulls.get("label:s,d")![1]).toBe(0);
  });

  it("every point shown, or none: the label stays", () => {
    expect(labelPulls(items, () => true, gaps).size).toBe(0);
    expect(labelPulls(items, (l) => l === "E-TEXT", gaps).size).toBe(0);
  });

  it("a label under its symbols moves up", () => {
    const below = [
      { o: "point:s", l: "E-SOCKET", box: [0, 0, 4, 2] as Box },
      { o: "point:d", l: "E-DATA", box: [0, 2.5, 4, 4.5] as Box },
      { o: "label:s,d", l: "E-TEXT", box: [-2, 6.5, 6, 8.5] as Box },
    ];
    expect(labelPulls(below, (l) => l !== "E-DATA", gaps).get("label:s,d")).toEqual([0, -2.5]);
  });
});
