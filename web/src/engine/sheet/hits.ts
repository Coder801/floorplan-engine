// What lies under the pointer on a sheet (SheetView): every primitive within the hit tolerance
// gives a hit, and one object may give several (a cable and its length label). The object the
// pointer shows is the smallest one hit, as before; if it is a line (a cable on the wiring sheet,
// a lane on a ceiling view, a pipe), all the lines under the pointer are offered, closest first:
// in a stack on a pad, a shared conduit or a bundle of lanes the first one hid the others
// (store.pick, widgets/PickList). Only the lines drawn on the same line as the closest one are
// offered (decision 2026-12-21): a stack on a pad or a shared conduit is one line on the sheet,
// its cables lie exactly one on another, and the lanes beside it are other lines; a bundle of a
// dozen lanes offered them all. A symbol keeps the pointer to itself: cables end at it.

// Tolerances, screen px, from the closest: the tier of a hit is the first one that catches it
export const HIT_TIERS_PX = [1, 2, 4] as const;

export interface Hit {
  o: string;
  tier: number;   // index in HIT_TIERS_PX; a symbol or a filled area under the pointer is 0
  area: number;   // its box with the tolerance, sheet mm²
  order: number;  // its place in the drawing: keeps the order stable
  dist?: number;  // a line: from the pointer to it, sheet mm (SheetView, by the stroke width)
}

// Lines this much farther from the pointer than the closest one are still on its line, sheet mm:
// the cables of a stack are drawn one on another, the next lane is LANE_MM (1.5 mm) away
export const SAME_LINE_MM = 0.2;

// Lines that lie side by side or on top of each other: the chooser lists them
export const isRoute = (o: string) => /^(wire|lane|pipe):/.test(o);

const better = (a: Hit, b: Hit) => a.tier - b.tier || a.area - b.area || a.order - b.order;

// One hit per object (its best), closest first, then smaller, then in drawing order
export function rankHits(hits: Hit[]): Hit[] {
  const best = new Map<string, Hit>();
  for (const h of hits) {
    const was = best.get(h.o);
    if (!was || better(h, was) < 0) best.set(h.o, h);
  }
  return [...best.values()].sort(better);
}

// The objects the pointer offers: none, one (the smallest hit, the earliest of equal ones), or —
// when that one is a line — the lines on the line closest to the pointer (dist), closest first;
// lines without dist are all offered
export function candidates(hits: Hit[]): string[] {
  if (!hits.length) return [];
  let win = hits[0];
  for (const h of hits) if (h.area < win.area || (h.area === win.area && h.order < win.order)) win = h;
  if (!isRoute(win.o)) return [win.o];
  const routes = hits.filter((h) => isRoute(h.o));
  const near = Math.min(...routes.map((h) => h.dist ?? Infinity));
  const same = routes.filter((h) => h.dist === undefined || h.dist <= near + SAME_LINE_MM);
  return rankHits(same).map((h) => h.o);
}
