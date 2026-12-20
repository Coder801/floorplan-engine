// What lies under the pointer on a sheet (SheetView): every primitive within the hit tolerance
// gives a hit, and one object may give several (a cable and its length label). The object the
// pointer shows is the smallest one hit, as before; if it is a line (a cable on the wiring sheet,
// a lane on a ceiling view, a pipe), all the lines under the pointer are offered, closest first:
// in a stack on a pad, a shared conduit or a bundle of lanes the first one hid the others
// (store.pick, widgets/PickList). A symbol keeps the pointer to itself: cables end at it.

// Tolerances, screen px, from the closest: the tier of a hit is the first one that catches it
export const HIT_TIERS_PX = [1, 2, 4] as const;

export interface Hit {
  o: string;
  tier: number;   // index in HIT_TIERS_PX; a symbol or a filled area under the pointer is 0
  area: number;   // its box with the tolerance, sheet mm²
  order: number;  // its place in the drawing: keeps the order stable
}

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
// when that one is a line — every line hit, closest first
export function candidates(hits: Hit[]): string[] {
  if (!hits.length) return [];
  let win = hits[0];
  for (const h of hits) if (h.area < win.area || (h.area === win.area && h.order < win.order)) win = h;
  if (!isRoute(win.o)) return [win.o];
  return rankHits(hits.filter((h) => isRoute(h.o))).map((h) => h.o);
}
