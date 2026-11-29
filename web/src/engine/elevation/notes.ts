// Note pins on a wall elevation (docs/notes-mode.md, step 4), in mm of the wall: x from its left
// corner, y from the floor. A point's pin — at that point of this wall; a wall's pin left on an
// elevation — at its click; one left on the plan — at the click projected onto the wall's inner
// face (ElevWall.face), half way up (the plan has no height). A point note left on this wall
// whose point the latest build no longer has (anchor.present false) — a grey pin at the click.
// The draft of the open composer panel stands the same way (wallDraft).

import { alongFace, gone as isGone, noteLive, planAt, wallOf, type Note, type NoteAnchor } from "@/shared/notes";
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
    const gone = isGone(n);
    const { place, point } = wallPlace(n.anchor, gone, wall, name, points);
    if (!place) continue;
    const spot = point ?? n.id;
    const slot = slots.get(spot) ?? 0;
    slots.set(spot, slot + 1);
    out.push({ id: n.id, number: n.number, at: place, point, audience: n.audience, gone, applied: n.state === "applied", live, slot });
  }
  return out;
}

// Where a note on this wall stands (wall mm) and on which point's symbol
function wallPlace({ key, at }: NoteAnchor, gone: boolean, wall: PinWall, name: string,
                   points: Map<string, PinWall["points"][number]>): { place: XY | null; point: string | null } {
  const here = "wall" in at && at.wall === name;
  const p = gone ? undefined : points.get(key);
  if (gone) return { place: here && "x" in at ? [at.x, at.y] : null, point: null };
  if (p) return { place: [p.x, p.y], point: key };
  if (key !== `wall:${name}`) return { place: null, point: null };
  if (here && "x" in at) return { place: [at.x, at.y], point: null };
  const plan = planAt(at);
  const x = plan && wall.face ? alongFace(wall.face, plan) : null;
  return { place: x !== null ? [x, wall.height / 2] : null, point: null };
}

// The draft of the open composer panel on this wall: where a note on its element would stand;
// null if the element is not on this wall
export function wallDraft(draft: NoteAnchor | null, wall: PinWall): { at: XY; point: string | null } | null {
  const name = wallOf(wall.key);
  if (!draft || !name) return null;
  const { place, point } = wallPlace(draft, false, wall, name, new Map(wall.points.map((p) => [p.key, p] as const)));
  return place ? { at: place, point } : null;
}

// A click on the wall drawing: wall mm from the flat view px (screen = o + mm·scale, y up)
export const wallMm = (px: number, py: number, ox: number, oy: number, scale: number): XY =>
  [Math.round((px - ox) / scale), Math.round((oy - py) / scale)];
