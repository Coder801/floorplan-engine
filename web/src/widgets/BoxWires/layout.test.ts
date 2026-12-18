import { describe, expect, it } from "vitest";
import type { BoxData } from "@/shared/types";
import { crossBox, lightBox, manyWires, smallBox, socketBox, twoGangBox } from "@/widgets/BoxScheme/mock";
import { readWires } from "@/widgets/BoxScheme/wires";
import { SLEEVE_H, SLEEVE_W, wiresLayout, type WiresLayout } from "./layout";

const layout = (box: BoxData) => wiresLayout(box, readWires(box)!);
// The sheath of a core or an end: a cable of a line of several is its own
const sheath = (e: { cable: string; part?: number | null }) => (e.part == null ? e.cable : `${e.cable}#${e.part}`);
type R = { x: number; y: number; w: number; h: number };
const apart = (a: R, b: R) => a.x + a.w <= b.x || b.x + b.w <= a.x || a.y + a.h <= b.y || b.y + b.h <= a.y;
// Pairs of cores that cross: each path as a polyline (the lead, then the curve in 24 steps), a
// pair counts once however often it crosses
type P = [number, number];
function polyline(d: string): P[] {
  const n = (d.match(/-?\d+(\.\d+)?(e-?\d+)?/g) ?? []).map(Number);
  if (!d.includes("C")) return [[n[0], n[1]], [n[2], n[1]]];
  const [x0, y0, x1, ax, ay, bx, by, xe, ye] = n;
  const pts: P[] = [[x0, y0], [x1, y0]];
  for (let i = 1; i <= 24; i++) {
    const t = i / 24, u = 1 - t;
    pts.push([u ** 3 * x1 + 3 * u * u * t * ax + 3 * u * t * t * bx + t ** 3 * xe, u ** 3 * y0 + 3 * u * u * t * ay + 3 * u * t * t * by + t ** 3 * ye]);
  }
  return pts;
}
const turn = (p: P, q: P, r: P) => Math.sign((q[0] - p[0]) * (r[1] - p[1]) - (q[1] - p[1]) * (r[0] - p[0]));
const cross = (a: P, b: P, c: P, d: P) => turn(a, b, c) * turn(a, b, d) < 0 && turn(c, d, a) * turn(c, d, b) < 0;
function crossings(g: WiresLayout): number {
  const ps = g.cables.flatMap((c) => c.cores).map((c) => polyline(c.d));
  let n = 0;
  ps.forEach((p, i) => ps.slice(i + 1).forEach((q) => {
    if (p.some((_, a) => a > 0 && q.some((_, b) => b > 0 && cross(p[a - 1], p[a], q[b - 1], q[b])))) n++;
  }));
  return n;
}

const BOXES = { light: lightBox(), small: smallBox(), twoGang: twoGangBox(), sockets: socketBox(), many: manyWires(), cross: crossBox() };

describe("wiresLayout", () => {
  for (const [name, box] of Object.entries(BOXES)) {
    it(`${name}: every end at its sleeve, every core drawn, nothing overlaps`, () => {
      const g = layout(box), list = readWires(box)!;
      // Sleeves with their labels (16 px above) do not overlap and stay in the box
      const sleeves = g.nodes.map((n) => ({ ...n.rect, y: n.rect.y - 16, h: n.rect.h + 16 }));
      sleeves.forEach((a, i) => sleeves.slice(i + 1).forEach((b) => expect(apart(a, b)).toBe(true)));
      for (const n of g.nodes) {
        expect(n.rect.y - 16).toBeGreaterThanOrEqual(g.box.y);
        expect(n.rect.y + n.rect.h).toBeLessThanOrEqual(g.box.y + g.box.h);
      }
      // Sheaths of a side do not overlap; labels and sheaths stay inside the picture
      for (const side of ["left", "right"]) {
        const s = g.cables.filter((c) => c.side === side).map((c) => c.sheath);
        s.forEach((a, i) => s.slice(i + 1).forEach((b) => expect(apart(a, b)).toBe(true)));
      }
      for (const c of g.cables) {
        expect(c.sheath.y).toBeGreaterThanOrEqual(0);
        expect(c.sheath.y + c.sheath.h).toBeLessThanOrEqual(g.h);
        expect(c.label.x).toBeGreaterThan(0);
        expect(c.label.x).toBeLessThan(g.w);
      }
      // Each end of a joint is a core of its cable that ends at the side of its sleeve
      const cores = g.cables.flatMap((c) => c.cores);
      list.nodes.forEach((n, i) => {
        for (const e of n.ends) {
          const c = cores.find((x) => x.cable === sheath(e) && x.color === e.color)!;
          expect(c, `${e.cable} ${e.color}`).toBeDefined();
          expect(c.node).toBe(i);
          const r = g.nodes[i].rect;
          expect([r.x, r.x + SLEEVE_W]).toContain(c.end[0]);
          expect(c.end[1]).toBeGreaterThanOrEqual(r.y);
          expect(c.end[1]).toBeLessThanOrEqual(r.y + r.h);
          // From the left a core reaches the left end of its sleeve, from the right — the right one
          const side = g.cables.find((x) => x.cable === sheath(e))!.side;
          expect(c.end[0]).toBe(side === "left" ? r.x : r.x + SLEEVE_W);
        }
      });
      // Every listed core is drawn, the spare ones as tails with no sleeve
      for (const [cable, own] of Object.entries(box.wires!.cores)) {
        for (const core of own) expect(cores.some((x) => x.cable === sheath({ cable, part: core.part }) && x.color === core.color)).toBe(true);
      }
      for (const e of list.spare) expect(cores.find((x) => x.cable === sheath(e) && x.color === e.color)).toMatchObject({ node: null, spare: true });
    });
  }

  it("a line of two cables: a sheath per cable, each with its line and number, two cores each", () => {
    const g = layout(crossBox());
    const cross = g.cables.filter((c) => c.line === "wire:wire_4");
    expect(cross.map((c) => [c.cable, c.part])).toEqual([["wire:wire_4#1", 1], ["wire:wire_4#2", 2]]);
    for (const c of cross) expect(c.cores.map((x) => x.color)).toEqual(expect.arrayContaining(["brown", "blue"]));
    expect(cross.every((c) => c.cores.length === 2)).toBe(true);
    expect(g.cables.find((c) => c.line === "wire:wire_1")).toMatchObject({ cable: "wire:wire_1", part: null });
  });

  it("the feed comes in on the left at the top, ten cables split between the sides", () => {
    const g = layout(manyWires());
    const left = g.cables.filter((c) => c.side === "left");
    expect(left[0].cable).toBe("wire:wire_1");
    expect(left[0].y).toBe(Math.min(...left.map((c) => c.y)));
    expect(g.cables).toHaveLength(11);
    expect(Math.abs(left.length - (11 - left.length))).toBeLessThanOrEqual(1);
  });

  it("ten cables: fewer crossings — sleeves and cables ordered by where their cores go, cores of a sleeve in a bundle", () => {
    // 56 with the sleeves in the order of the build and the cables by the mean sleeve number
    expect(crossings(layout(manyWires()))).toBeLessThanOrEqual(46);
    expect(crossings(layout(twoGangBox()))).toBeLessThanOrEqual(4);
    // A sleeve of many ends is taller: the ends come in at different heights, top to bottom as
    // their cables stand
    const g = layout(manyWires()), list = readWires(manyWires())!;
    const pe = list.nodes.findIndex((n) => n.role === "PE");
    expect(g.nodes[pe].rect.h).toBeGreaterThan(SLEEVE_H);
    for (const side of ["left", "right"]) {
      const ends = g.cables.filter((c) => c.side === side).flatMap((c) => c.cores).filter((c) => c.node === pe);
      expect(ends.map((c) => c.end[1])).toEqual(ends.map((c) => c.end[1]).sort((a, b) => a - b));
      expect(new Set(ends.map((c) => c.end[1])).size).toBe(ends.length);
    }
  });

  it("the cores of a cable leave it in the order of their sleeves; heat shrink on the marked one", () => {
    const g = layout(lightBox());
    for (const c of g.cables) {
      const ys = c.cores.filter((x) => x.node != null).map((x) => g.nodes[x.node!].y);
      expect(ys).toEqual([...ys].sort((a, b) => a - b));
    }
    const marked = g.cables.flatMap((c) => c.cores).filter((x) => x.cuff);
    expect(marked).toMatchObject([{ cable: "wire:wire_2", color: "blue", remark: "brown" }]);
  });

  it("the box keeps the proportions of the real one and holds its content", () => {
    for (const box of [lightBox(), lightBox({ size: "150×110", mm: [150, 110] }), manyWires()]) {
      const g = layout(box), [w, h] = box.mm!;
      expect(g.box.w / g.box.h).toBeCloseTo(w / h, 6);
      expect(g.w).toBeCloseTo(g.box.w + 2 * g.box.x, 6);
      for (const c of g.cables) {
        expect(c.sheath.y).toBeGreaterThanOrEqual(g.box.y);
        expect(c.sheath.y + c.sheath.h).toBeLessThanOrEqual(g.box.y + g.box.h);
      }
    }
    // An older build without the size: a square
    const old = layout(lightBox({ mm: undefined }));
    expect(old.box.w).toBeCloseTo(old.box.h, 6);
  });

  it("a small 80×80 box is a square too: sleeves and cores stay inside", () => {
    const g = layout(smallBox());
    expect(g.box.w).toBeCloseTo(g.box.h, 6);
    const inside = (x: number, y: number) =>
      x >= g.box.x && x <= g.box.x + g.box.w && y >= g.box.y && y <= g.box.y + g.box.h;
    for (const c of g.cables) for (const core of c.cores) expect(inside(...core.end)).toBe(true);
    for (const n of g.nodes) expect(inside(n.x, n.y)).toBe(true);
    expect(g.boxLabel.anchor).toBe("start");
  });
});
