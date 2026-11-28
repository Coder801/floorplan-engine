// Note pins on a wall elevation (docs/notes-mode.md, step 4), in mm of the wall: x from its left
// corner, y from the floor. A point's pin — at that point of this wall; a wall's pin left on an
// elevation — at its click; one left on the plan — at the click projected onto the wall's inner
// face (ElevWall.face), half way up (the plan has no height). A point note left on this wall
// whose point the latest build no longer has (anchor.present false) — a grey pin at the click.

import { alongFace, gone as isGone, noteLive, planAt, wallOf, type Note } from "@/shared/notes";
import type { Audience, XY } from "@/shared/types";

export interface WallPin {
  id: string;
  number: number;
  at: XY;              // wall mm
  point: string | null;  // the point key: the canvas puts the pin on its drawn symbol
  audience: Audience;
  gone: boolean;
  applied: boolean;
  live: boolean;
  slot: number;
}

export interface PinWall {
  key: string;                      // elevation:<room>.<wall>
  length: number;
  height: number;
  face?: [XY, XY];
  points: { key: string; x: number; y: number }[];
}

export function wallPins(notes: readonly Note[], wall: PinWall, showClosed: boolean): WallPin[] {
  const name = wallOf(wall.key);
  if (!name) return [];
  const points = new Map(wall.points.map((p) => [p.key, p] as const));
  const out: WallPin[] = [];
  const slots = new Map<string, number>();
  for (const n of notes) {
    const live = noteLive(n);
    if (!live && !showClosed) continue;
    const { key, at } = n.anchor;
    const here = "wall" in at && at.wall === name;
    let place: XY | null = null, point: string | null = null;
    const gone = isGone(n);
    const p = gone ? undefined : points.get(key);
    if (gone) { if (here && "x" in at) place = [at.x, at.y]; }
    else if (p) { place = [p.x, p.y]; point = key; }
    else if (key === `wall:${name}`) {
      const plan = planAt(at);
      if (here && "x" in at) place = [at.x, at.y];
      else if (plan && wall.face) {
        const x = alongFace(wall.face, plan);
        if (x !== null) place = [x, wall.height / 2];
      }
    }
    if (!place) continue;
    const spot = point ?? n.id;
    const slot = slots.get(spot) ?? 0;
    slots.set(spot, slot + 1);
    out.push({ id: n.id, number: n.number, at: place, point, audience: n.audience, gone, applied: n.state === "applied", live, slot });
  }
  return out;
}

// A click on the wall drawing: wall mm from the flat view px (screen = o + mm·scale, y up)
export const wallMm = (px: number, py: number, ox: number, oy: number, scale: number): XY =>
  [Math.round((px - ox) / scale), Math.round((oy - py) / scale)];
