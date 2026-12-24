// Layout of the pass drawing (PassScheme): the sleeves face-on to scale by their Ø, the cables in
// each as glyphs in a grid inside the inner circle (no sizes come with the card: a flat cable is a
// rounded bar, a round one a circle, both to no scale), and the cut through the wall with the
// sleeve sticking out on both sides

import type { PassSleeves, SleeveItem } from "@/shared/types";

export const PX_MM = 1.6;          // px per mm of a sleeve face-on: a Ø40 is 64 px
export const FLAT_RATIO = 2.1;     // width to thickness of a flat cable glyph
const FILL = 0.7;                  // the cable grid takes this share of the inner Ø (inside the inscribed square)
const CELL = 0.88;                 // a glyph takes this share of its grid cell
const FLAT_MAX = 22;               // px: a lone cable in a wide sleeve does not grow past this
const ROUND_MAX = 11;

export interface Glyph {
  key: string;                     // wire:<id>
  group: string;
  shape: "flat" | "round";
  x: number;                       // centre, px from the sleeve centre
  y: number;
  w: number;
  h: number;
}

export interface SleeveFace {
  r: number;                       // outer radius, px
  ri: number;                      // inner radius, px
  glyphs: Glyph[];
}

// The cables of a sleeve one glyph per cable (a line of two cables — two glyphs), in rows of
// a near-square grid centred in the inner circle
export function sleeveFace(item: SleeveItem): SleeveFace {
  const r = (item.d / 2) * PX_MM, ri = (item.inner / 2) * PX_MM;
  const parts = item.cables.flatMap((c) => c.shapes.map((shape) => ({ key: c.key, group: c.group, shape })));
  const n = parts.length;
  if (!n) return { r, ri, glyphs: [] };
  const cols = Math.ceil(Math.sqrt(n)), rows = Math.ceil(n / cols);
  const side = 2 * ri * FILL;
  const cw = side / cols, ch = side / rows;
  const flat = parts.some((p) => p.shape === "flat");
  // One glyph size for all cables of the sleeve: the widest that fits its cell
  const fw = Math.min(cw * CELL, ch * CELL * FLAT_RATIO, FLAT_MAX);
  const rd = Math.min(cw * CELL, ch * CELL, ROUND_MAX, flat ? fw / FLAT_RATIO * 1.4 : ROUND_MAX);
  const glyphs = parts.map((p, i) => {
    const row = Math.floor(i / cols);
    const inRow = row === rows - 1 ? n - row * cols : cols;  // the last row centred
    const col = i - row * cols;
    const x = (col - (inRow - 1) / 2) * cw, y = (row - (rows - 1) / 2) * ch;
    return p.shape === "flat"
      ? { ...p, x, y, w: fw, h: fw / FLAT_RATIO }
      : { ...p, x, y, w: rd, h: rd };
  });
  return { r, ri, glyphs };
}

// The cut through the wall: the wall band and the sleeve through it, fitted into width px. The
// ends that stick out are drawn at least END_MIN px, so a thick wall keeps them visible
export const CUT_H = 56;           // px: height of the wall piece in the cut
const END_MIN = 7;
const CUT_PAD = 4;

export interface WallCut {
  wall: [number, number];          // x of the wall faces, px
  sleeve: [number, number];        // x of the sleeve ends, px
  width: number;
}

export function wallCut(pass: PassSleeves, width: number): WallCut | null {
  if (pass.wall_mm <= 0) return null;
  const k = (width - 2 * CUT_PAD) / (pass.wall_mm + 2 * pass.out_mm);
  const end = Math.max(pass.out_mm * k, END_MIN);
  const wallW = width - 2 * CUT_PAD - 2 * end;
  const x0 = CUT_PAD + end;
  return { wall: [x0, x0 + wallW], sleeve: [CUT_PAD, width - CUT_PAD], width };
}
