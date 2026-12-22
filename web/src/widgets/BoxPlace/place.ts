// Geometry of the box place sketch (BoxPlace): the room outline fitted into a fixed box of px, Y
// turned down, the box square and the two dimension lines from the walls x_from (left edge) and
// y_from (bottom edge) to its centre. Pure numbers, no React: tested on their own

import type { BoxPlace } from "@/shared/types";

export const SKETCH_W = 252;   // px, the width of the hint less its padding
export const SKETCH_H = 168;   // px, at most
export const PAD = 20;         // px round the outline: the wall codes and the numbers fit there
export const MIN_BOX = 7;      // px, a box smaller than this would not be seen

export interface Sketch {
  w: number;
  h: number;
  outline: string;                                  // SVG points
  box: { x: number; y: number; s: number };         // top left corner and side, px
  centre: { x: number; y: number };
  left: number;                                     // px of the room's left edge (x = 0)
  bottom: number;                                   // px of its bottom edge (y = 0)
  xNum: Label;                                      // the X offset by its dimension line
  yNum: Label;                                      // the Y offset
}

// A number of a dimension: where it stands and which way it reads from there
export interface Label { x: number; y: number; anchor: "start" | "middle" | "end"; base: "auto" | "central" | "hanging" }

const NUM_W = 30;   // px, a four-digit number in the sketch font
const NUM_H = 12;

export function sketch(place: BoxPlace): Sketch {
  const xs = place.outline.map((p) => p[0]);
  const ys = place.outline.map((p) => p[1]);
  const maxX = Math.max(...xs, place.x, 1);
  const maxY = Math.max(...ys, place.y, 1);
  const k = Math.min((SKETCH_W - 2 * PAD) / maxX, (SKETCH_H - 2 * PAD) / maxY);
  const w = Math.round(maxX * k + 2 * PAD);
  const h = Math.round(maxY * k + 2 * PAD);
  const px = (x: number) => PAD + x * k;
  const py = (y: number) => h - PAD - y * k;
  const r = (v: number) => Math.round(v * 10) / 10;
  const s = Math.max(place.side * k, MIN_BOX);
  const cx = px(place.x), cy = py(place.y);
  return {
    w, h,
    outline: place.outline.map(([x, y]) => `${r(px(x))},${r(py(y))}`).join(" "),
    box: { x: r(cx - s / 2), y: r(cy - s / 2), s: r(s) },
    centre: { x: r(cx), y: r(cy) },
    left: r(px(0)),
    bottom: r(py(0)),
    ...labels(r(px(0)), r(py(0)), r(cx), r(cy), s / 2, maxX * k, maxY * k),
  };
}

// The X number stands over its line in the middle, under it when the box is at the top, beside
// the box when the line is too short for it; the Y number by its line on the side away from the
// nearer wall, over the box when the line is too short
function labels(left: number, bottom: number, cx: number, cy: number, half: number, w: number, h: number) {
  const top = bottom - h;
  const xNum: Label = cx - left - half < NUM_W
    ? { x: cx + half + 3, y: cy, anchor: "start", base: "central" }
    : { x: (left + cx - half) / 2, y: cy - top < NUM_H + 2 ? cy + 3 : cy - 3, anchor: "middle", base: cy - top < NUM_H + 2 ? "hanging" : "auto" };
  const right = cx - left > w / 2;
  const yNum: Label = bottom - cy - half < NUM_H
    ? { x: cx, y: cy - half - 3, anchor: "middle", base: "auto" }
    : { x: right ? cx - 3 : cx + 3, y: (bottom + cy + half) / 2, anchor: right ? "end" : "start", base: "central" };
  return { xNum, yNum };
}
