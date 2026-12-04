// Drawing .epd primitives into a canvas by the format rules (docs/epd-format.md)

import { MIN_LINE_PX, PNG_DPI, PNG_LONG, PNG_SHORT } from "@/shared/consts";
import type { Box, Item, Page } from "@/shared/types";

export interface DrawItem extends Item {
  box: Box;
  path: Path2D;
}

// [colour, opacity, how much thicker, the path moved elsewhere (a socket of an opening stack)]
export type Look = (it: DrawItem) => [string, number, number, Path2D?];

// The screen shows only the drawing: the sheet viewport (view); old artifacts show the whole sheet
export const viewOf = (page: Page): Box => page.view || [0, 0, page.size[0], page.size[1]];

export function inView(page: Page, box: Box): boolean {
  if (!page.view) return true;
  const [x0, y0, x1, y1] = page.view;
  return box[2] >= x0 && box[0] <= x1 && box[3] >= y0 && box[1] <= y1;
}

// Layers the screen draws bolder (bold in paint): everything but the building (walls, openings,
// dimensions, sheet frame) and the furniture under it
export const boldLayer = (l: string) => !isBuilding(l) && l !== "F-FURN" && l !== "0";

// A layer of the building itself: walls, openings, dimensions (A-WALL, A-DOOR, A-DIMS…)
const isBuilding = (l: string) => l.startsWith("A-");

// A white fill of the sheet: the background under a label or inside a symbol, not the object itself
export const isBackdrop = (it: Item): boolean => it.k === "f" && /^#ffffff/i.test(it.c);

// A see-through fill (#rrggbbaa with alpha under ff): a tinted area, as the heated floor
export const isTint = (it: Item): boolean => it.k === "f" && it.c.length === 9 && !/ff$/i.test(it.c);

// Box a lies inside box b (with a tolerance, drawing units)
export const boxWithin = (a: Box, b: Box, tol = 0.3) =>
  a[0] >= b[0] - tol && a[1] >= b[1] - tol && a[2] <= b[2] + tol && a[3] <= b[3] + tol;

// Frames of cards: a line of an object around its own white backdrop (the floor heating zone
// card). Lit, such a frame is not thickened, or it would spread over the card's text. The building
// (A-… layers) has no cards: a wall piece is a white fill with its hatch over it (2026-12-03), the
// same shape, and growing it as a card would push the hatch out of the wall
export function cardFrames<T extends Item & { box: Box }>(items: readonly T[], tol = 0.3): Set<T> {
  const backs = items.filter((it) => it.o && isBackdrop(it) && !isBuilding(it.l));
  const near = (a: Box, b: Box) => a.every((v, i) => Math.abs(v - b[i]) <= tol);
  return new Set(items.filter((it) => it.k === "s" && it.o && backs.some((b) => b.o === it.o && near(b.box, it.box))));
}

// Stroke width of a line, drawing units: the sheet width, bolder on screen for engineering
// layers (bold), never thinner than the floor of its kind (minW, cableW, lineW — px / pxPerMm)
export function strokeWidth(it: Item, k: number, bold: number, minW: number, cableW: number, lineW: number): number {
  const eng = boldLayer(it.l);
  const floor = it.l.startsWith("W-CABLE") ? cableW : eng ? lineW : minW;
  return Math.max((it.w || 0) * k * (eng ? bold : 1), floor * k);
}

// Primitives in order; pxPerMm is for the minimum line width; cableMinPx keeps wiring lines on
// screen at least this thick (device px), lineMinPx — the other engineering lines; 0 in PNG.
// bold thickens the engineering lines on screen (SCREEN_BOLD); 1 in PNG, the printed sheet stays
// as built. A fill with w (screen labels, SheetView) is also outlined by w: semi-bold text
export function paint(ctx: CanvasRenderingContext2D, items: DrawItem[], pxPerMm: number, look: Look,
                      shown: (layer: string) => boolean, cableMinPx = 0, bold = 1, lineMinPx = 0) {
  ctx.lineCap = "round"; ctx.lineJoin = "round";
  const minW = MIN_LINE_PX / pxPerMm, cableW = Math.max(cableMinPx / pxPerMm, minW);
  const lineW = Math.max(lineMinPx / pxPerMm, minW);
  for (const it of items) {
    if (!shown(it.l)) continue;
    const [c, alpha, k, path] = look(it);
    ctx.globalAlpha = alpha;
    if (!alpha) continue;
    if (it.k === "f") {
      ctx.fillStyle = c; ctx.fill(path ?? it.path, "nonzero");
      if (it.w) { ctx.strokeStyle = c; ctx.lineWidth = it.w; ctx.stroke(path ?? it.path); }
    } else {
      ctx.strokeStyle = c;
      ctx.lineWidth = strokeWidth(it, k, bold, minW, cableW, lineW);
      ctx.stroke(path ?? it.path);
    }
  }
  ctx.globalAlpha = 1;
}

// Path bounds: d holds only absolute commands, numbers come in x y pairs
// Some part of a path is in the sheet viewport. The text of one layer comes as one primitive:
// the tables and legend round the viewport share a box over the whole sheet, which touches the
// viewport though no letter is in it (the floor heating sheet, 2026-11-18)
export function partInView(page: Page, d: string, box: Box = bbox(d)): boolean {
  if (!inView(page, box)) return false;
  const [x0, y0, x1, y1] = viewOf(page);
  if (box[0] >= x0 && box[1] >= y0 && box[2] <= x1 && box[3] <= y1) return true;
  return d.split(/(?=M)/i).some((part) => /\d/.test(part) && inView(page, bbox(part)));
}

export function bbox(d: string): Box {
  const nums = d.match(/-?\d*\.?\d+(?:e-?\d+)?/gi) || [];
  let x0 = Infinity, y0 = Infinity, x1 = -Infinity, y1 = -Infinity;
  for (let i = 0; i + 1 < nums.length; i += 2) {
    const x = +nums[i], y = +nums[i + 1];
    if (x < x0) x0 = x; if (x > x1) x1 = x; if (y < y0) y0 = y; if (y > y1) y1 = y;
  }
  return [x0, y0, x1, y1];
}

export const inBox = (b: Box, x: number, y: number, t: number) =>
  x >= b[0] - t && x <= b[2] + t && y >= b[1] - t && y <= b[3] + t;

// Sheet PNG for the album: the whole sheet with tables and title block, at most A3 at 150 dpi
export function downloadSheetPng(page: Page, filename: string) {
  const [pw, ph] = page.size;
  const k = Math.min(PNG_DPI / 25.4, PNG_LONG / Math.max(pw, ph), PNG_SHORT / Math.min(pw, ph));
  const out = document.createElement("canvas");
  out.width = Math.round(pw * k); out.height = Math.round(ph * k);
  const ctx = out.getContext("2d")!;
  ctx.setTransform(k, 0, 0, k, 0, 0);
  ctx.fillStyle = page.background || "#ffffff";
  ctx.fillRect(0, 0, pw, ph);
  const all = page.items.map((i) => ({ ...i, box: [0, 0, 0, 0] as DrawItem["box"], path: new Path2D(i.d) }));
  paint(ctx, all, k, (it) => [it.c, 1, 1], () => true);
  out.toBlob((blob) => {
    if (!blob) return;
    const a = document.createElement("a");
    a.href = URL.createObjectURL(blob); a.download = filename;
    document.body.append(a); a.click(); a.remove();
    setTimeout(() => URL.revokeObjectURL(a.href), 1000);
  }, "image/png");
}
