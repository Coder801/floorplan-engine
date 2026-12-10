// Symbols on screen: a little larger than on the printed sheet (SYMBOL_GROW), and the places of a
// wall with several symbols (Stack). The sheet draws a stack of points from the wall into the room,
// one symbol after another, with one shared label past the last one (drawing/electrical.py,
// label_clusters); on the electrical views the screen shows only the symbol nearest the wall and
// a count. Symbols the sheet draws one over another (a sconce over the switch under it) are a
// place too. On hover, selection or a lit table row a place opens: the symbols slide out to their
// places, and if those overlap, apart in a row, each with a leader to where it stands (SheetView).
// Pure functions: the paths are moved by SheetView.

import { expand } from "@/shared/page";
import type { Box } from "@/shared/types";

type XY = [number, number];

interface Placed { o?: string; l: string; box: Box }

// Point and box symbols: what grows on screen. The panel keeps its true width
const SYMBOL_LAYERS = new Set(["E-SOCKET", "E-SWITCH", "E-LIGHT", "E-LED", "E-DATA", "W-BOX"]);
const SYMBOL_KINDS = /^(point|box):/;
export const isSymbol = (it: { o?: string; l: string }) =>
  !!it.o && SYMBOL_LAYERS.has(it.l) && SYMBOL_KINDS.test(it.o);

export const centerOf = (b: Box): XY => [(b[0] + b[2]) / 2, (b[1] + b[3]) / 2];

const union = (a: Box | undefined, b: Box): Box =>
  (a ? [Math.min(a[0], b[0]), Math.min(a[1], b[1]), Math.max(a[2], b[2]), Math.max(a[3], b[3])] : [...b]);

// Box of each object over its primitives that pass the filter
function boxesOf(items: readonly Placed[], keep: (it: Placed) => boolean): Map<string, Box> {
  const out = new Map<string, Box>();
  for (const it of items) if (it.o && keep(it)) out.set(it.o, union(out.get(it.o), it.box));
  return out;
}

// Centre of each symbol: it grows about it, so a symbol stays where it stands
export const symbolCenters = (items: readonly Placed[]): Map<string, XY> =>
  new Map([...boxesOf(items, isSymbol)].map(([o, b]) => [o, centerOf(b)]));

// A box grown f times about c
export const grownBox = ([x0, y0, x1, y1]: Box, [cx, cy]: XY, f: number): Box =>
  [cx + (x0 - cx) * f, cy + (y0 - cy) * f, cx + (x1 - cx) * f, cy + (y1 - cy) * f];

// How a point label grows on screen (TEXT_GROW): not about its own centre but about its point
// on the side of its symbols, so it grows away from them; the sheet sets labels close by the
// symbol (drawing/electrical.py), and a label grown about its centre covered a socket to its left
// or right. On screen the label keeps the sheet's gap to its symbols, grown with the text (gap):
// if the grown symbols come closer, it moves off them
export interface LabelGrowth { at: XY; shift: XY; gap: number }

export function labelGrowth(items: readonly Placed[], textGrow: number, symbolGrow: number): Map<string, LabelGrowth> {
  const symbols = boxesOf(items, isSymbol);
  const labels = boxesOf(items, (it) => !!it.o?.startsWith("label:"));
  const out = new Map<string, LabelGrowth>();
  for (const [label, box] of labels) {
    const own = expand(label).map((k) => symbols.get(k)).filter((b): b is Box => !!b);
    if (!own.length) continue;
    const near = own.reduce((a, b) => union(a, b));
    const grownSymbols = own.map((b) => grownBox(b, centerOf(b), symbolGrow)).reduce((a, b) => union(a, b));
    const [sx, sy] = centerOf(near);
    const at: XY = [Math.min(Math.max(sx, box[0]), box[2]), Math.min(Math.max(sy, box[1]), box[3])];
    const gap = Math.max(gapBetween(box, near), 0) * textGrow;
    const grown = grownBox(box, at, textGrow);
    const lack = gap - gapBetween(grown, grownSymbols);
    out.set(label, { at, gap, shift: lack > 1e-6 ? away(box, near, lack) : [0, 0] });
  }
  return out;
}

// Which way a label stands from its symbols: beside them (along x) or above or below (along y)
function sideOf(l: Box, s: Box): { across: boolean; sign: number } {
  const [lx, ly] = centerOf(l), [sx, sy] = centerOf(s);
  const across = Math.abs(lx - sx) >= Math.abs(ly - sy);
  return { across, sign: Math.sign(across ? lx - sx : ly - sy) || 1 };
}

// The gap from symbols s to label l on the side the label stands (negative if they overlap)
function gapBetween(l: Box, s: Box, { across, sign } = sideOf(l, s)): number {
  if (across) return sign > 0 ? l[0] - s[2] : s[0] - l[2];
  return sign > 0 ? l[1] - s[3] : s[1] - l[3];
}

// A move of label l by d farther from symbols s (negative d: towards them)
function away(l: Box, s: Box, d: number): XY {
  const { across, sign } = sideOf(l, s);
  return across ? [sign * d, 0] : [0, sign * d];
}

// How far a point label moves towards its symbols that a view shows. A shared label stands past
// all its points (a socket, then the internet socket beside it, then the label); a view that hides
// some of them (the sockets view hides the comms layer) left a gap where they were. The label
// comes to the shown ones and keeps its gap (labelGrowth) to them. items are as on screen (grown)
export function labelPulls(items: readonly Placed[], shown: (layer: string) => boolean,
                           gaps: ReadonlyMap<string, number>): Map<string, XY> {
  const all = boxesOf(items, isSymbol);
  const seen = boxesOf(items, (it) => isSymbol(it) && shown(it.l));
  const labels = boxesOf(items, (it) => !!it.o?.startsWith("label:"));
  const out = new Map<string, XY>();
  for (const [label, l] of labels) {
    const keys = expand(label).filter((k) => all.has(k));
    const shownKeys = keys.filter((k) => seen.has(k));
    if (!shownKeys.length || shownKeys.length === keys.length) continue;
    const v = shownKeys.map((k) => seen.get(k)!).reduce((p, q) => union(p, q));
    const pull = gapBetween(l, v) - (gaps.get(label) ?? 0);
    if (pull > 1e-6) out.set(label, away(l, v, -pull));
  }
  return out;
}

// Point symbols that make places: sockets, switches, lights (a sconce on the wall), LED outputs,
// internet and TV sockets
export const STACK_LAYERS = ["E-SOCKET", "E-SWITCH", "E-LIGHT", "E-LED", "E-DATA"] as const;
export const SPREAD_GAP = 1;  // sheet mm between the symbols of an open place laid out apart

// A place of a wall with several symbols. Two kinds, joined when they share a symbol:
// - a stack: the sheet draws the symbols from the wall into the room, one after another, with
//   one shared label past the last one; on the electrical views it closes into the symbol at the
//   wall with a count (close), on the other sheets it stays as drawn (a line runs to each);
// - a crowd: symbols whose boxes overlap on screen (a sconce over the switch under it, a socket
//   beside them a few mm along the wall). One under another cannot be pointed at.
// Open (hover, selection, a lit table row), a place whose symbols overlap lays them out apart in
// a row (spread): a stack along its axis from the wall, a crowd along the wall; each keeps its
// place across the row, a leader runs from where it stands on the sheet (SheetCanvas)
export interface Stack {
  key: string;                  // the place: place:a,b,c over its symbols
  labels: string[];             // labels of its symbols (label:a,b,c): one under the cursor opens it
  members: string[];            // its symbols
  anchor: string;               // the symbol shown while the place is closed (the one at the wall)
  rest: string[];               // hidden in the anchor while closed; none: the place does not close
  shift: Record<string, XY>;    // closed: from a symbol of rest to the anchor
  spread: Record<string, XY>;   // open: from its place on the sheet to its place in the row; none: they do not overlap
  push: Record<string, XY>;     // open: a label past the row moves on with it
  boxes: Record<string, Box>;   // each symbol where it stands on the sheet (as on screen)
  count: XY;                    // where the count stands: a corner of the anchor (stack) or of the place
  box: Box;                     // all its symbols, closed and open: the pointer inside keeps it open
}

interface Row { anchor: string; label: string; u: XY; members: string[] }

const overlaps = (a: Box, b: Box) => Math.min(a[2], b[2]) - Math.max(a[0], b[0]) > 1e-6
  && Math.min(a[3], b[3]) - Math.max(a[1], b[1]) > 1e-6;

// Half the extent of a box along a unit direction
const halfAlong = (b: Box, [ux, uy]: XY) => (Math.abs(ux) * (b[2] - b[0]) + Math.abs(uy) * (b[3] - b[1])) / 2;

const dot = ([x, y]: XY, [ux, uy]: XY) => x * ux + y * uy;

// Places of the sheet over its symbols of the layers (items as on screen, of the shown layers).
// close: stacks close (the electrical views); then a stack is a place even if nothing overlaps
export function pointStacks(items: readonly Placed[], { close = true, layers = STACK_LAYERS as readonly string[] } = {}): Stack[] {
  const symbols = boxesOf(items, (it) => layers.includes(it.l) && !!it.o?.startsWith("point:"));
  const labels = boxesOf(items, (it) => !!it.o?.startsWith("label:"));
  const rows = [...labels].flatMap(([label, box]) => rowOf(symbols, label, box));
  // Places: symbols joined by a stack or by overlapping boxes (sweep along x)
  const parent = new Map([...symbols.keys()].map((k) => [k, k]));
  const root = (k: string): string => { const p = parent.get(k)!; return p === k ? k : root(p); };
  const join = (a: string, b: string) => { const ra = root(a), rb = root(b); if (ra !== rb) parent.set(rb, ra); };
  for (const r of rows) for (const k of r.members) join(r.anchor, k);
  const keys = [...symbols.keys()].sort((a, b) => symbols.get(a)![0] - symbols.get(b)![0]);
  const crowded = new Set<string>();
  for (let i = 0; i < keys.length; i++) {
    const a = symbols.get(keys[i])!;
    for (let j = i + 1; j < keys.length && symbols.get(keys[j])![0] < a[2]; j++) {
      if (!overlaps(a, symbols.get(keys[j])!)) continue;
      join(keys[i], keys[j]);
      crowded.add(keys[i]); crowded.add(keys[j]);
    }
  }
  const groups = new Map<string, string[]>();
  for (const k of symbols.keys()) groups.set(root(k), [...(groups.get(root(k)) ?? []), k]);
  const out: Stack[] = [];
  for (const members of groups.values()) {
    if (members.length < 2) continue;
    const row = rows.filter((r) => members.includes(r.anchor)).sort((a, b) => b.members.length - a.members.length)[0];
    const overlapping = members.some((k) => crowded.has(k));
    const closes = close && !!row;
    if (!closes && !overlapping) continue;
    out.push(placeOf(members.sort(), symbols, labels, row, closes, overlapping));
  }
  return out;
}

// The stack of a shared label: the label stands past the symbol farthest from the wall, so the
// symbol at the wall is the one farthest from the label; the stack is the symbols on the line from
// it to the label, each a step farther than the one at the wall. Symbols side by side along the
// wall stay apart: they are other places; a symbol at the same spot as the one at the wall is not
// behind it but over it (a crowd). The axis is the stack's own, from the wall to its last symbol
function rowOf(symbols: Map<string, Box>, label: string, labelBox: Box): Row[] {
  if (!label.includes(",")) return [];
  const own = expand(label).filter((k) => symbols.has(k));
  if (own.length < 2) return [];
  const [lx, ly] = centerOf(labelBox);
  const at = (k: string) => centerOf(symbols.get(k)!);
  const far = (k: string) => Math.hypot(at(k)[0] - lx, at(k)[1] - ly);
  const anchor = own.reduce((a, b) => (far(b) > far(a) + 1e-6 ? b : a));
  const [ax, ay] = at(anchor), len = far(anchor);
  if (len < 1e-6) return [];
  const toLabel: XY = [(lx - ax) / len, (ly - ay) / len];
  const ab = symbols.get(anchor)!;
  const tol = Math.min(ab[2] - ab[0], ab[3] - ab[1]) / 2;
  const rel = (k: string): XY => [at(k)[0] - ax, at(k)[1] - ay];
  const members = own.filter((k) => k !== anchor && Math.abs(rel(k)[0] * toLabel[1] - rel(k)[1] * toLabel[0]) <= tol
    && dot(rel(k), toLabel) >= tol);
  if (!members.length) return [];
  const last = members.reduce((a, b) => (dot(rel(b), toLabel) > dot(rel(a), toLabel) ? b : a));
  const [dx, dy] = rel(last), d = Math.hypot(dx, dy);
  return [{ anchor, label, u: [dx / d, dy / d], members }];
}

function placeOf(members: string[], symbols: Map<string, Box>, labels: Map<string, Box>,
                 row: Row | undefined, closes: boolean, overlapping: boolean): Stack {
  const at = (k: string) => centerOf(symbols.get(k)!);
  // The row: a stack along its axis from the symbol at the wall; a crowd along the wall — the long
  // side of a half-circle symbol (a socket, a sconce) lies on it; without one, along the wider spread
  const u: XY = row?.u ?? alongWall(members.map((k) => symbols.get(k)!));
  const anchor = row?.anchor ?? members.reduce((a, b) => (area(symbols.get(b)!) > area(symbols.get(a)!) + 1e-6 ? b : a));
  const spread: Record<string, XY> = {};
  const push: Record<string, XY> = {};
  if (overlapping) {
    const order = [...members].sort((a, b) => (row && a === anchor ? -1 : row && b === anchor ? 1 : dot(at(a), u) - dot(at(b), u)));
    const sizes = order.map((k) => halfAlong(symbols.get(k)!, u));
    const total = sizes.reduce((s, h) => s + 2 * h, 0) + SPREAD_GAP * (order.length - 1);
    const ends = members.map((k) => dot(at(k), u));
    const sheetEnd = Math.max(...members.map((k) => dot(at(k), u) + halfAlong(symbols.get(k)!, u)));
    // A stack keeps the symbol at the wall where it is; a crowd lays out about its middle
    let pos = row ? dot(at(anchor), u) - sizes[0] : (Math.min(...ends) + Math.max(...ends)) / 2 - total / 2;
    order.forEach((k, i) => {
      const d = pos + sizes[i] - dot(at(k), u);
      if (Math.abs(d) > 1e-6) spread[k] = [u[0] * d, u[1] * d];
      pos += 2 * sizes[i] + SPREAD_GAP;
    });
    const beyond = pos - SPREAD_GAP - sheetEnd;
    if (row && beyond > 1e-6) push[row.label] = [u[0] * beyond, u[1] * beyond];
  }
  const rest = closes ? members.filter((k) => k !== anchor) : [];
  const [ax, ay] = at(anchor);
  const shift = Object.fromEntries(rest.map((k) => [k, [ax - at(k)[0], ay - at(k)[1]] as XY]));
  let box = members.map((k) => symbols.get(k)!).reduce((a, b) => union(a, b));
  const sheetBox = box;
  for (const [k, [dx, dy]] of Object.entries(spread)) {
    const b = symbols.get(k)!;
    box = union(box, [b[0] + dx, b[1] + dy, b[2] + dx, b[3] + dy]);
  }
  // The count: on a closed stack, the corner of the anchor towards the room (the stack goes there;
  // along the wall, the upper or left one); on a crowd, the upper left corner of the place (the
  // upper right one of a symbol holds its joint mark, splices.ts)
  const ab = symbols.get(anchor)!;
  const count: XY = closes && row
    ? [row.u[0] < -0.3 ? ab[0] : ab[2], row.u[1] > 0.3 ? ab[3] : ab[1]]
    : [sheetBox[0], sheetBox[1]];
  const own = new Set(members);
  const placeLabels = [...labels.keys()].filter((l) => expand(l).some((k) => own.has(k)));
  return { key: `place:${members.map((k) => k.slice(6)).join(",")}`, labels: placeLabels, members, anchor, rest,
           shift, spread, push, boxes: Object.fromEntries(members.map((k) => [k, symbols.get(k)!])), count, box };
}

const area = (b: Box) => (b[2] - b[0]) * (b[3] - b[1]);

function alongWall(boxes: Box[]): XY {
  const flat = boxes.map((b) => [b[2] - b[0], b[3] - b[1]]).filter(([w, h]) => Math.max(w, h) > 1.3 * Math.min(w, h));
  if (flat.length) {
    const wide = flat.filter(([w, h]) => w > h).length;
    return wide * 2 >= flat.length ? [1, 0] : [0, 1];
  }
  const cs = boxes.map(centerOf);
  const span = (i: 0 | 1) => Math.max(...cs.map((c) => c[i])) - Math.min(...cs.map((c) => c[i]));
  return span(0) >= span(1) ? [1, 0] : [0, 1];
}

// Where the leader of a symbol moved to c (its box half-sizes hw, hh) from its place p meets
// its box; null when p is inside it
export function leaderEnd(p: XY, c: XY, hw: number, hh: number): XY | null {
  const dx = c[0] - p[0], dy = c[1] - p[1];
  const t = Math.min(dx ? hw / Math.abs(dx) : Infinity, dy ? hh / Math.abs(dy) : Infinity);
  if (!(t < 1)) return null;
  return [c[0] - dx * t, c[1] - dy * t];
}

// The pointer is in the area of an open place: its symbols where they stood and where they stand
// apart, the gaps between them and the way between both, with a margin (pad, sheet mm). While
// it is there the place stays open, wherever exactly the pointer is
export const inPlace = (st: Stack, x: number, y: number, pad: number): boolean =>
  x >= st.box[0] - pad && x <= st.box[2] + pad && y >= st.box[1] - pad && y <= st.box[3] + pad;

// The symbol of an open place nearest to the pointer (by the edge of its box where it stands open):
// in a gap between symbols the hover stays on one of them instead of going out and back
export function nearestMember(st: Stack, x: number, y: number): string {
  const gap = (k: string) => {
    const [dx, dy] = st.spread[k] ?? [0, 0], b = st.boxes[k];
    return Math.hypot(Math.max(b[0] + dx - x, 0, x - b[2] - dx), Math.max(b[1] + dy - y, 0, y - b[3] - dy));
  };
  return st.members.reduce((a, b) => (gap(b) < gap(a) - 1e-9 ? b : a));
}

// Places to open: the pointer holds one (its key), or a symbol of the place (or its label) is
// under the cursor, selected or lit by a table row
export function openStacks(stacks: readonly Stack[], held: string | null,
                           marked: readonly (ReadonlySet<string> | string | null | undefined)[]): Set<string> {
  const has = (k: string) => marked.some((m) => (typeof m === "string" ? m === k : !!m?.has(k)));
  return new Set(stacks.filter((s) => s.key === held || s.labels.some(has) || s.members.some(has)).map((s) => s.key));
}
