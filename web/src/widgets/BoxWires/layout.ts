// Geometry of the box wiring illustration (BoxWires), px: the box in the middle in the proportions
// of the real one (BoxData.mm: 150×110 is wider than tall; every box is square-cornered), big enough for what is
// inside it; the cables, cores and sleeves are not to scale. In the box,
// cables come in from its left and right edges (the feed first on the left, the rest to the
// shorter side), a cable is a grey sheath band whose cores leave it one under another, the
// joints — crimp sleeves — stand in one column in the middle. A core from the left reaches its
// sleeve from the left, one from the right — from the right, so no core crosses the column. Two
// cores of one side cross when the upper cable's goes to the lower sleeve: the order of the
// sleeves with the fewest such pairs is searched (every order up to PERMUTE sleeves), cables
// are moved between the sides while it helps, the cables of a side go by the mean place of their
// sleeves and the cores of a cable in the order of its sleeves. A sleeve of many ends is taller:
// they come in one under another, as their cables stand, in a bundle rather than into one
// point; it stands at the mean height of its ends. A spare core is a short tail with a cap. A
// line of several cables ("2x1.5+2x1.5", the cores and ends with `part`) is a sheath per cable:
// inside the layout a sheath is keyed `<cable>#<part>`, the geometry gives back the line and part.

import type { BoxCore, BoxData, CoreColor } from "@/shared/types";
import type { WireEnd, WireList } from "@/widgets/BoxScheme/wires";

const LABEL = 150;               // label column on each side
const SHEATH_OUT = 24;           // the sheath starts this far outside the box
const SHEATH_IN = 28;            // and goes this far into it
const LEAD = 18;                 // a core goes straight this long out of the sheath (the heat shrink sits here)
const CORE_PITCH = 6;
const CABLE_GAP = 16;            // between the sheaths of two cables
const CABLE_MIN = 36;            // a cable row at least: two lines of its label
const PAD = 24;                  // box edge to the first row
const INNER_W = 300;             // the box at least this wide: room for the cores to curve to the sleeves
const BOX_MM: [number, number] = [100, 100];  // an older build without the size: a square
export const SLEEVE_W = 40, SLEEVE_H = 12;
const NODE_PITCH = 36;           // a sleeve and its label above it, at least
const NODE_GAP = 26;             // between two sleeves: the label of the lower one and air
const LABEL_H = 16;              // the label above a sleeve
const ENTRY = 5;                 // between two ends coming into a sleeve from one side
const ROUNDS = 6;                // rounds of moving cables between the sides
const PERMUTE = 6;               // up to this many sleeves every order is tried
const SPARE = 22;                // length of a spare tail
const CUFF = [4, 14] as const;   // heat shrink along the lead, from the sheath

export type Side = "left" | "right";

export interface CoreGeom {
  cable: string;
  color: CoreColor;
  remark: CoreColor | null;
  node: number | null;           // index of the sleeve, null — spare or loose
  spare: boolean;
  start: [number, number];       // where it leaves the sheath
  end: [number, number];         // at the sleeve or the tip of the tail
  d: string;                     // SVG path
  cuff: [number, number, number] | null;  // heat shrink: x1, x2, y
}

export interface CableGeom {
  cable: string;                 // the sheath: the line key, `<line>#<part>` for a cable of a line of several
  line: string;                  // the line key (in.key or out[].key of the box)
  part: number | null;           // the cable of a line of several, from 1
  side: Side;
  y: number;                     // centre of the sheath
  sheath: { x: number; y: number; w: number; h: number };
  label: { x: number; y: number; anchor: "start" | "end" };
  cores: CoreGeom[];
}

export interface NodeGeom {
  x: number; y: number;          // centre of the sleeve
  rect: { x: number; y: number; w: number; h: number };
  label: { x: number; y: number };
}

export interface WiresLayout {
  w: number; h: number;
  box: { x: number; y: number; w: number; h: number };
  boxLabel: { x: number; y: number; anchor: "start" | "middle" };
  cables: CableGeom[];
  nodes: NodeGeom[];
}

const k = (cable: string, color: string) => `${cable}|${color}`;
const mean = (xs: number[]) => (xs.length ? xs.reduce((a, b) => a + b, 0) / xs.length : Infinity);

// The sheath of a core or an end: its line, and the cable in it when the line has several
const sheathOf = (cable: string, part: number | null | undefined) => (part == null ? cable : `${cable}#${part}`);

export function wiresLayout(box: BoxData, wires: WireList): WiresLayout {
  // The cores by sheath, in the order of the cables of a line
  const cores: Record<string, BoxCore[]> = {};
  const lineOf = new Map<string, { line: string; part: number | null }>();
  for (const [cable, own] of Object.entries(box.wires?.cores ?? {})) {
    for (const c of [...own].sort((a, b) => (a.part ?? 0) - (b.part ?? 0))) {
      const s = sheathOf(cable, c.part);
      (cores[s] ??= []).push(c);
      lineOf.set(s, { line: cable, part: c.part ?? null });
    }
  }
  const toSheath = (e: WireEnd): WireEnd => {
    const s = sheathOf(e.cable, e.part);
    if (!lineOf.has(s)) lineOf.set(s, { line: e.cable, part: e.part });
    return { ...e, cable: s };
  };
  const list: WireList = { ...wires, nodes: wires.nodes.map((n) => ({ ...n, ends: n.ends.map(toSheath) })), spare: wires.spare.map(toSheath) };
  const sheathsOf = (line: string) => {
    const own = [...lineOf].filter(([, v]) => v.line === line).map(([s]) => s);
    return own.length ? own : [line];
  };
  // Which sleeve each core goes to
  const target = new Map<string, number>();
  list.nodes.forEach((n, i) => n.ends.forEach((e) => target.set(k(e.cable, e.color), i)));
  const spare = new Set(list.spare.map((e) => k(e.cable, e.color)));
  // Cables in the order of the card: the feed, then the cables out; a cable the joints name but the
  // card does not list is drawn too, after them
  const keys = [...(box.in ? [box.in.key] : []), ...box.out.map((c) => c.key)].flatMap(sheathsOf);
  for (const n of list.nodes) for (const e of n.ends) if (!keys.includes(e.cable)) keys.push(e.cable);
  for (const e of list.spare) if (!keys.includes(e.cable)) keys.push(e.cable);
  // The cores of a cable; an end whose core the cable does not list is drawn as one more core
  const coresOf = (cable: string): BoxCore[] => {
    const own = cores[cable] ?? [];
    const named = [...list.nodes.flatMap((n) => n.ends), ...list.spare]
      .filter((e) => e.cable === cable && !own.some((c) => c.color === e.color))
      .map((e): BoxCore => ({ color: e.color, role: null }));
    return [...own, ...named.filter((c, i) => named.findIndex((o) => o.color === c.color) === i)];
  };
  // Cores of a cable top to bottom in the order of the heights `at` of their sleeves, spare and
  // loose ones last
  const coreOrder = (cable: string, own: BoxCore[], at: number[]) => own
    .map((c, i) => {
      const n = target.get(k(cable, c.color));
      return { c, i, r: n == null ? Infinity : at[n] };
    })
    .sort(byRank).map((x) => x.c);

  // Sides: the feed on the left, the rest in the order of their sleeves, each to the shorter side:
  // cables to the same sleeves end up next to each other
  const band = (n: number) => Math.max(n, 1) * CORE_PITCH + 4;
  const rowH = (n: number) => Math.max(CABLE_MIN, band(n) + CABLE_GAP);
  const sides: Record<Side, string[]> = { left: [], right: [] };
  const height = { left: 0, right: 0 };
  const sideOf = new Map<string, Side>();
  const rank = (cable: string, at: (i: number) => number) =>
    mean(coresOf(cable).map((c) => target.get(k(cable, c.color))).filter((x): x is number => x != null).map(at));
  const byRank = <T extends { i: number; r: number }>(a: T, b: T) => (a.r === b.r ? 0 : a.r < b.r ? -1 : 1) || a.i - b.i;
  keys.map((c, i) => ({ c, i, r: i === 0 && box.in ? -Infinity : rank(c, (n) => n) })).sort(byRank).forEach(({ c, i }) => {
    const side: Side = i === 0 && box.in ? "left" : height.right <= height.left ? "right" : "left";
    sides[side].push(c);
    sideOf.set(c, side);
    height[side] += rowH(coresOf(c).length);
  });
  // A sleeve is as tall as the ends of its fuller side need: they come in at different heights
  const nodeH = list.nodes.map((n) => {
    const at = (side: Side) => n.ends.filter((e) => sideOf.get(e.cable) === side).length;
    return Math.max(SLEEVE_H, Math.max(at("left"), at("right")) * ENTRY + 4);
  });

  const nodesH = nodeH.reduce((sum, h) => sum + h + NODE_GAP, 0);
  const inner = Math.max(height.left, height.right, nodesH, NODE_PITCH);
  // The box: the smallest of the real proportions that holds the content (INNER_W × inner + PAD
  // at both ends)
  const needH = inner + 2 * PAD;
  const [mw, mh] = box.mm ?? BOX_MM;
  const fit = Math.max(INNER_W / mw, needH / mh);
  const bw = fit * mw;
  const h = fit * mh;
  const w = bw + 2 * LABEL;
  const boxR = { x: LABEL, y: 0, w: bw, h };
  const cx = w / 2;
  const oy = (h - inner) / 2;  // the content is centred in the box

  // Heights of the cores leaving the sheaths, for the sleeve heights `at`: the cables of a side
  // stacked in their order, the cores of a cable in the order of their sleeves
  const coreYs = (at: number[]) => {
    const ys = new Map<string, number>();
    for (const side of ["left", "right"] as Side[]) {
      let y0 = oy + (inner - height[side]) / 2;
      for (const cable of sides[side]) {
        const own = coresOf(cable), rh = rowH(own.length), bh = band(own.length), y = y0 + rh / 2;
        y0 += rh;
        coreOrder(cable, own, at).forEach((c, i) => ys.set(k(cable, c.color), y - bh / 2 + 2 + (i + 0.5) * CORE_PITCH));
      }
    }
    return ys;
  };
  // Sleeves as near the mean height of their ends as they can stand: in that order, pushed apart
  // (a label above each), kept in the box
  const place = (want: number[], order: number[]) => {
    const idx = order.map((i) => ({ i, r: Number.isFinite(want[i]) ? want[i] : oy + inner / 2 }));
    const y = new Array<number>(want.length);
    const sep = (a: number, b: number) => nodeH[a] / 2 + NODE_GAP + nodeH[b] / 2;
    idx.forEach(({ i, r }, j) => {
      const low = j ? y[idx[j - 1].i] + sep(idx[j - 1].i, i) : oy + LABEL_H + nodeH[i] / 2;
      y[i] = Math.max(r, low);
    });
    for (let j = idx.length - 1; j >= 0; j--) {
      const i = idx[j].i;
      const high = j < idx.length - 1 ? y[idx[j + 1].i] - sep(i, idx[j + 1].i) : oy + inner - nodeH[i] / 2;
      y[i] = Math.min(y[i], high);
    }
    return y;
  };
  // Order. A core of an upper cable going to a lower sleeve than a core of a lower cable of the
  // same side crosses it: count such pairs for an order of the sleeves (pos — the place of each),
  // the cables of a side sorted by the mean place of their sleeves (the feed stays on top)
  const sleevesOf = new Map(keys.map((c) => [c, coresOf(c).map((x) => target.get(k(c, x.color))).filter((x): x is number => x != null)]));
  const sortSides = (pos: number[]) => {
    for (const side of ["left", "right"] as Side[]) {
      const fixed = side === "left" && box.in ? sides.left.slice(0, 1) : [];
      const rest = sides[side].slice(fixed.length).map((c, i) => ({ c, i, r: rank(c, (n) => pos[n]) })).sort(byRank).map((x) => x.c);
      sides[side] = [...fixed, ...rest];
    }
  };
  const cost = (pos: number[]) => {
    sortSides(pos);
    let n = 0;
    for (const side of ["left", "right"] as Side[]) {
      const ts = sides[side].map((c) => sleevesOf.get(c)!);
      for (let i = 0; i < ts.length; i++) for (let j = i + 1; j < ts.length; j++) {
        for (const x of ts[i]) for (const y of ts[j]) if (pos[x] > pos[y]) n++;
      }
    }
    return n;
  };
  const posOf = (order: number[]) => order.reduce((pos, n, i) => { pos[n] = i; return pos; }, new Array<number>(order.length));
  // The best order of the sleeves: every one when there are few, else the build's improved by
  // swapping neighbours; the build's order wins a tie
  const bestOrder = (): { order: number[]; cost: number } => {
    let best = { order: list.nodes.map((_, i) => i), cost: Infinity };
    best.cost = cost(posOf(best.order));
    if (list.nodes.length <= PERMUTE) {
      for (const order of permutations(best.order)) {
        const c = cost(posOf(order));
        if (c < best.cost) best = { order, cost: c };
      }
      return best;
    }
    for (let changed = true; changed;) {
      changed = false;
      for (let i = 0; i + 1 < best.order.length; i++) {
        const order = [...best.order];
        [order[i], order[i + 1]] = [order[i + 1], order[i]];
        const c = cost(posOf(order));
        if (c < best.cost) { best = { order, cost: c }; changed = true; }
      }
    }
    return best;
  };
  let best = bestOrder();
  // Then move cables between the sides, a pair at a time, while it crosses less and the sides
  // stay as even
  const spread = Math.max(...keys.map((c) => rowH(coresOf(c).length)));
  for (let round = 0; round < ROUNDS; round++) {
    let moved = false;
    for (const a of sides.left.slice(box.in ? 1 : 0)) for (const b of [...sides.right]) {
      const ha = rowH(coresOf(a).length), hb = rowH(coresOf(b).length);
      if (Math.abs(height.left - ha + hb - (height.right - hb + ha)) > spread) continue;
      const swap = () => {
        sides.left[sides.left.indexOf(a)] = b; sides.right[sides.right.indexOf(b)] = a;
        sideOf.set(a, "right"); sideOf.set(b, "left");
      };
      swap();
      const c = cost(posOf(best.order));
      if (c < best.cost) {
        height.left += hb - ha; height.right += ha - hb;
        best = { order: best.order, cost: c }; moved = true;
        break;
      }
      sides.left[sides.left.indexOf(b)] = a; sides.right[sides.right.indexOf(a)] = b;
      sideOf.set(a, "left"); sideOf.set(b, "right");
    }
    if (!moved) break;
    best = bestOrder();
  }
  const pos = posOf(best.order);
  sortSides(pos);
  // Sleeves at the mean height of their ends, in that order
  const ys = coreYs(pos);
  const nodeY = place(list.nodes.map((n) => mean(n.ends.map((e) => ys.get(k(e.cable, e.color))!))), best.order);
  const nodes: NodeGeom[] = list.nodes.map((_, i) => {
    const y = nodeY[i], h = nodeH[i];
    return {
      x: cx, y,
      rect: { x: cx - SLEEVE_W / 2, y: y - h / 2, w: SLEEVE_W, h },
      label: { x: cx, y: y - h / 2 - 4 },
    };
  });

  // Where the ends of a side enter a sleeve: spread over its height, in the order of the cores
  const entries = new Map<string, [number, number]>();
  const cables: CableGeom[] = [];
  for (const side of ["left", "right"] as Side[]) {
    const dir = side === "left" ? 1 : -1;
    let y0 = oy + (inner - height[side]) / 2;
    const placed: CableGeom[] = [];
    for (const cable of sides[side]) {
      const own = coresOf(cable);
      const rh = rowH(own.length), y = y0 + rh / 2;
      y0 += rh;
      const bh = band(own.length);
      const edge = side === "left" ? LABEL : w - LABEL;
      const sorted = coreOrder(cable, own, nodeY);
      const x0 = edge + dir * SHEATH_IN;
      const geoms = sorted.map((c, i): CoreGeom => {
        const cy = y - bh / 2 + 2 + (i + 0.5) * CORE_PITCH;
        const node = target.get(k(cable, c.color)) ?? null;
        const isSpare = spare.has(k(cable, c.color));
        const remark = c.remark ?? null;
        const cuff: CoreGeom["cuff"] = remark ? [x0 + dir * CUFF[0], x0 + dir * CUFF[1], cy] : null;
        if (node == null) {
          const xe = x0 + dir * SPARE;
          return { cable, color: c.color, remark, node, spare: isSpare, start: [x0, cy], end: [xe, cy], d: `M${x0} ${cy}H${xe}`, cuff };
        }
        return { cable, color: c.color, remark, node, spare: false, start: [x0, cy], end: [0, 0], d: "", cuff };
      });
      placed.push({
        cable, line: lineOf.get(cable)?.line ?? cable, part: lineOf.get(cable)?.part ?? null, side, y,
        sheath: { x: side === "left" ? edge - SHEATH_OUT : edge - SHEATH_IN, y: y - bh / 2, w: SHEATH_OUT + SHEATH_IN, h: bh },
        label: { x: edge - dir * (SHEATH_OUT + 6), y, anchor: side === "left" ? "end" : "start" },
        cores: geoms,
      });
    }
    // The ends of this side at each sleeve, top to bottom in the order they arrive
    const bySleeve = new Map<number, CoreGeom[]>();
    for (const g of placed.flatMap((c) => c.cores)) {
      if (g.node == null) continue;
      bySleeve.set(g.node, [...(bySleeve.get(g.node) ?? []), g]);
    }
    for (const [i, gs] of bySleeve) {
      const n = nodes[i], xe = n.x - dir * SLEEVE_W / 2, span = n.rect.h - 4;
      gs.forEach((g, j) => entries.set(k(g.cable, g.color), [xe, n.y + (gs.length > 1 ? -span / 2 + (j * span) / (gs.length - 1) : 0)]));
    }
    for (const c of placed) {
      for (const g of c.cores) {
        if (g.node == null) continue;
        const [xe, ye] = entries.get(k(g.cable, g.color))!;
        const [x0, y] = g.start, x1 = x0 + dir * LEAD, mid = (x1 + xe) / 2;
        g.end = [xe, ye];
        g.d = `M${x0} ${y}H${x1}C${mid} ${y} ${mid} ${ye} ${xe} ${ye}`;
      }
    }
    cables.push(...placed);
  }
  const boxLabel = { x: LABEL + 6, y: 14, anchor: "start" as const };
  return { w, h, box: boxR, boxLabel, cables, nodes };
}

// Every order of the items, the given one first
function* permutations(items: number[]): Generator<number[]> {
  if (items.length <= 1) { yield items; return; }
  for (let i = 0; i < items.length; i++) {
    const rest = [...items.slice(0, i), ...items.slice(i + 1)];
    for (const p of permutations(rest)) yield [items[i], ...p];
  }
}
