import { describe, expect, it } from "vitest";
import type { Box } from "@/shared/types";
import { grownBox, inPlace, isSymbol, labelGrowth, labelPulls, leaderEnd, nearestMember, openStacks, pointStacks, symbolCenters, type Stack } from "./stacks";

// A socket symbol 4×2 mm centred at (x, y)
const socket = (id: string, x: number, y: number) => ({ o: `point:${id}`, l: "E-SOCKET", box: [x - 2, y - 1, x + 2, y + 1] as Box });
const sw = (id: string, x: number, y: number) => ({ o: `point:${id}`, l: "E-SWITCH", box: [x - 1.5, y - 1.5, x + 1.5, y + 1.5] as Box });
// A sconce: a half circle at the wall, 4×2 mm; a pass switch with its keys, 7×5.7 mm
const sconce = (id: string, x: number, y: number) => ({ o: `point:${id}`, l: "E-LIGHT", box: [x - 2, y - 1, x + 2, y + 1] as Box });
const wide = (id: string, x: number, y: number) => ({ o: `point:${id}`, l: "E-SWITCH", box: [x - 3.5, y - 2.85, x + 3.5, y + 2.85] as Box });
const label = (ids: string, x: number, y: number) => ({ o: `label:${ids}`, l: "E-TEXT", box: [x - 3, y - 1, x + 3, y + 1] as Box });

describe("stacks", () => {
  it("a stack from the wall into the room: the socket at the wall stays, the rest hide in it", () => {
    // The wall is above, the stack goes down, the label past the last socket
    const items = [socket("a", 100, 10), socket("b", 100, 13.4), socket("c", 100, 16.8), label("a,b,c", 100, 25)];
    const [st] = pointStacks(items);
    expect(st.key).toBe("place:a,b,c");
    expect(st.anchor).toBe("point:a");
    expect(st.rest).toEqual(["point:b", "point:c"]);
    expect(st.shift["point:c"][0]).toBeCloseTo(0);
    expect(st.shift["point:c"][1]).toBeCloseTo(-6.8);
    expect(st.spread).toEqual({});  // apart on the sheet: they open to their places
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

  it("sockets and switches of one place are one stack", () => {
    // The outlet at the wall, three switches behind it, the label past the last one
    const items = [socket("o", 100, 10), sw("a", 100, 13.4), sw("b", 100, 18), sw("c", 100, 22.6), label("o,a,b,c", 100, 30)];
    const stacks = pointStacks(items);
    expect(stacks).toHaveLength(1);
    expect(stacks[0].anchor).toBe("point:o");
    expect(stacks[0].rest).toEqual(["point:a", "point:b", "point:c"]);
  });

  it("a sconce and the switch under it are one stack", () => {
    const items = [sconce("l", 100, 10), sw("s", 100, 13.4), label("l,s", 100, 20)];
    const [st, ...more] = pointStacks(items);
    expect(more).toEqual([]);
    expect(st.members).toEqual(["point:l", "point:s"]);
    expect(st.anchor).toBe("point:l");
    expect(st.rest).toEqual(["point:s"]);
    expect(st.labels).toEqual(["label:l,s"]);
  });

  it("LED outputs and internet sockets are symbols of a place too; layers limit them", () => {
    const items = [{ o: "point:led", l: "E-LED", box: [98, 9, 102, 11] as Box }, sw("s", 100, 13.4), label("led,s", 100, 20)];
    expect(pointStacks(items)[0].members).toEqual(["point:led", "point:s"]);
    expect(pointStacks(items, { layers: ["E-SWITCH"] })).toEqual([]);
  });

  it("opens by the pointer, a symbol or its label under the cursor, selected or lit", () => {
    const items = [socket("a", 100, 10), socket("b", 100, 13.4), label("a,b", 100, 20)];
    const stacks = pointStacks(items);
    const key = "place:a,b";
    expect(openStacks(stacks, null, [null, null, null])).toEqual(new Set());
    expect(openStacks(stacks, key, [])).toEqual(new Set([key]));
    expect(openStacks(stacks, null, ["point:a"])).toEqual(new Set([key]));
    expect(openStacks(stacks, null, ["label:a,b"])).toEqual(new Set([key]));
    expect(openStacks(stacks, null, [new Set(["point:b"])])).toEqual(new Set([key]));
    expect(openStacks(stacks, null, [new Set(["point:x"])])).toEqual(new Set());
  });
});

// The row a place opens into: no two symbols overlap
const apart = (st: Stack) => {
  const boxes = st.members.map((k) => {
    const [dx, dy] = st.spread[k] ?? [0, 0], b = st.boxes[k];
    return [b[0] + dx, b[1] + dy, b[2] + dx, b[3] + dy];
  });
  return boxes.every((a, i) => boxes.every((b, j) => i === j
    || Math.min(a[2], b[2]) - Math.max(a[0], b[0]) <= 1e-6 || Math.min(a[3], b[3]) - Math.max(a[1], b[1]) <= 1e-6));
};

describe("places with symbols one over another", () => {
  // vavilovykh-11, the bedroom: the wall above, a sconce over the pass switch, the socket 0.8 m
  // along; their label below, too far off the line to make a stack
  const crowd = [sconce("l", 420.4, 143.3), wide("s", 420.7, 144.3), socket("o", 423.9, 143.3), label("l,s,o", 416, 151)];

  it("symbols one over another are a place: it does not close, it opens apart along the wall", () => {
    for (const close of [true, false]) {
      const [st, ...more] = pointStacks(crowd, { close });
      expect(more).toEqual([]);
      expect(st.members).toEqual(["point:l", "point:o", "point:s"]);
      expect(st.rest).toEqual([]);
      expect(st.labels).toEqual(["label:l,s,o"]);
      // Along the wall (x), in their order on it, each keeps its height
      expect(Object.values(st.spread).every(([, dy]) => dy === 0)).toBe(true);
      const x = (k: string) => (st.boxes[k][0] + st.boxes[k][2]) / 2 + (st.spread[k]?.[0] ?? 0);
      expect(x("point:l")).toBeLessThan(x("point:s"));
      expect(x("point:s")).toBeLessThan(x("point:o"));
      expect(apart(st)).toBe(true);
      // The upper left corner of the place: the switch's left edge and top
      expect(st.count[0]).toBeCloseTo(417.2);
      expect(st.count[1]).toBeCloseTo(141.45);
    }
  });

  it("a switch at the spot of the sconce is over it, not behind it: a crowd, along the wall", () => {
    // vavilovykh-11, the bedroom: the sconce and two switches a few cm apart along the wall above,
    // the shared label off to the side below: on its line, but not a step farther from the wall
    const items = [sconce("l", 340.4, 143.3), wide("p", 340.3, 144.3), wide("s", 342.3, 142.8), label("l,p,s", 346.3, 150.7)];
    const [st] = pointStacks(items);
    expect(st.rest).toEqual([]);
    expect(Object.values(st.spread).every(([, dy]) => dy === 0)).toBe(true);
    expect(apart(st)).toBe(true);
  });

  it("a stack whose symbols overlap opens apart from the wall; its label moves on past the row", () => {
    // vavilovykh-11-216: the wall below, the sconce at it, then the socket and the switch, the label above
    const items = [sconce("l", 283, 248.7), socket("o", 283, 246.3), wide("s", 283, 245.3), label("l,o,s", 283, 239)];
    const [st] = pointStacks(items);
    expect(st.anchor).toBe("point:l");
    expect(st.rest).toEqual(["point:o", "point:s"]);
    expect(st.spread["point:l"]).toBeUndefined();  // the symbol at the wall stays
    expect(Object.values(st.spread).every(([dx, dy]) => dx === 0 && dy < 0)).toBe(true);
    expect(apart(st)).toBe(true);
    expect(st.push["label:l,o,s"][1]).toBeLessThan(0);
  });

  it("on the lighting and wiring sheets a stack apart on the sheet is no place, one over another is", () => {
    expect(pointStacks([socket("a", 100, 10), socket("b", 100, 13.4), label("a,b", 100, 20)], { close: false })).toEqual([]);
    const [st] = pointStacks([sconce("l", 100, 10), wide("s", 100, 11), label("l,s", 100, 20)], { close: false });
    expect(st.rest).toEqual([]);
    expect(apart(st)).toBe(true);
  });

  it("two sconces at one place, side by side into the room, open to their places", () => {
    // nahirna-16, the living room: the wall on the left, the label to the right
    const items = [
      { o: "point:a", l: "E-LIGHT", box: [437.9, 408.6, 439.9, 412.6] as Box },
      { o: "point:b", l: "E-LIGHT", box: [440.3, 408.6, 442.3, 412.6] as Box },
      label("a,b", 456, 410.6),
    ];
    const [st] = pointStacks(items);
    expect(st.anchor).toBe("point:a");
    expect(st.rest).toEqual(["point:b"]);
    expect(st.spread).toEqual({});
  });

  it("the area of an open place holds the pointer: its symbols, the gaps between them, the way from the sheet", () => {
    const [st] = pointStacks(crowd);
    const x = (k: string) => (st.boxes[k][0] + st.boxes[k][2]) / 2 + (st.spread[k]?.[0] ?? 0);
    const y = 143.3;
    // In the gap between the sconce and the switch laid out apart: in the area, the hover on the nearer one
    const gapX = (st.boxes["point:l"][2] + st.spread["point:l"][0] + st.boxes["point:s"][0] + st.spread["point:s"][0]) / 2;
    expect(inPlace(st, gapX, y, 0.5)).toBe(true);
    expect(["point:l", "point:s"]).toContain(nearestMember(st, gapX, y));
    expect(nearestMember(st, x("point:l"), y)).toBe("point:l");
    expect(nearestMember(st, x("point:o") + 1, y)).toBe("point:o");
    // Where the sconce stood on the sheet: still in the area
    expect(inPlace(st, 420.4, y, 0.5)).toBe(true);
    // Just past the edge: in with the margin, out without it; far off: out
    expect(inPlace(st, st.box[2] + 0.3, y, 0.5)).toBe(true);
    expect(inPlace(st, st.box[2] + 0.3, y, 0)).toBe(false);
    expect(inPlace(st, st.box[0], st.box[1] - 5, 0.5)).toBe(false);
  });

  it("a leader runs from the place on the sheet to the edge of the moved symbol", () => {
    expect(leaderEnd([0, 0], [10, 0], 2, 1)).toEqual([8, 0]);
    expect(leaderEnd([0, 0], [0, -6], 2, 1)).toEqual([0, -5]);
    expect(leaderEnd([9, 0], [10, 0], 2, 1)).toBeNull();  // the place is under the symbol itself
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
