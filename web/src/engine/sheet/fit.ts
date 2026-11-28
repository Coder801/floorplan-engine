// Where the drawing is fitted on screen. The legend badge sits in the top-left corner over the
// canvas: when the whole-screen fit would put the drawing under it, the drawing takes the strip
// beside the legend or the strip below it, whichever shows it larger. A drawing rarely fills both
// directions, so one of the two usually costs nothing: a wide plan moves down, a tall one moves right.

export type Box = [number, number, number, number];  // x0, y0, x1, y1

// The legend on the canvas, px from the wrap's left and top edges to its right and bottom edges
export interface Corner { right: number; bottom: number }

// A rectangle of the screen, px
export interface Area { x: number; y: number; w: number; h: number }

export interface Placement { scale: number; ox: number; oy: number }

// Fit box (drawing mm) into an area, centred, with a margin of pad px; shrink < 1 leaves air
export function place([x0, y0, x1, y1]: Box, a: Area, pad: number, shrink = 1): Placement {
  const bw = Math.max(x1 - x0, 1e-6), bh = Math.max(y1 - y0, 1e-6);
  const scale = shrink * Math.max(Math.min((a.w - 2 * pad) / bw, (a.h - 2 * pad) / bh), 1e-6);
  return { scale, ox: a.x + a.w / 2 - ((x0 + x1) / 2) * scale, oy: a.y + a.h / 2 - ((y0 + y1) / 2) * scale };
}

// Does the placed box run under the legend?
export function underLegend([x0, y0, , ]: Box, p: Placement, legend: Corner): boolean {
  return p.ox + x0 * p.scale < legend.right && p.oy + y0 * p.scale < legend.bottom;
}

// The free area for box on a w × h screen with `right` px taken on the right (the zoom scale, the
// hint): the whole screen if the box clears the legend there, otherwise the larger-fitting strip
export function freeArea(box: Box, w: number, h: number, right: number, legend: Corner | null, pad: number): Area {
  const whole: Area = { x: 0, y: 0, w: w - right, h };
  if (!legend || !underLegend(box, place(box, whole, pad), legend)) return whole;
  const beside: Area = { x: legend.right, y: 0, w: w - right - legend.right, h };
  const below: Area = { x: 0, y: legend.bottom, w: w - right, h: h - legend.bottom };
  return place(box, beside, pad).scale >= place(box, below, pad).scale ? beside : below;
}
