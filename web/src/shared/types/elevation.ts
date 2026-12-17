import type { XY } from "./common";
import type { PipeKind } from "./page";

// Elevations as data (key elevations of the "Elevations" pages, elevations.elevation_data):
// wall mm, x from the left corner (view from inside), y from the floor
export interface ElevPoint {
  id: string;
  key: string;            // point:<id>, as on the electrical and wiring sheets
  n: number;              // number on the electrical sheet
  type: string;
  name: string;
  x: number;
  y: number;
  posts: number;
  slot?: number;          // points at one spot share a frame: centre shift from the block centre, in posts
  block?: number;         // posts in that frame in all
  group: string | null;
  color: string | null;   // group colour, like the wiring lines
  from: string | null;    // where the wiring line comes from: box "К3" or the panel
}

export interface ElevBox {
  id: string;
  key: string;            // box:<id>
  label: string;
  x: number;
  y: number;
  size: number;
  group: string | null;
  color: string | null;
  from: string | null;
}

// What is on the wall, for the elevation and the neighbouring wall at a corner (ElevSide)
// Water outlet or drain on the wall: key is the fixture (fixture:<id>), name the fixture in words
export interface ElevWater {
  fixture: string; key: string; name: string; n: number; kind: PipeKind;
  x: number; y: number; d: number; assumed: boolean;
}

export interface ElevWall {
  key: string;            // elevation:<room>.<wall>
  length: number;
  openings: { kind: string; x0: number; x1: number; y0: number; y1: number; assumed: boolean; hinge?: "start" | "end" }[];
  // x1: a piece from (x, y0) to (x1, y1) — horizontal (y0 = y1), the turn past an opening, or at
  // 45°, the entry into a wall light (older .epd: none)
  chases: { x: number; y0: number; y1: number; wide: boolean; low: boolean; x1?: number }[];
  // Fixings on the cable drops (older .epd: none); n is how many clips or pads stand there in one line
  fixings?: { x: number; y: number; n?: number }[];
  // Cables along the wall from the ceiling (floor) to their point (older .epd: none), line key wire:<id>
  // x1: from the foot of the drop (x, y0) to the point (x1, y1): horizontal (y0 = y1), the turn past
  // an opening, or at 45°, the entry into a wall light; r: the turn's bend radius on the cable
  // axis, mm (none: a cable without sizes, a sharp corner; a 45° entry has none)
  // lane: the first line of a shared conduit (wire:<id>); cables with one lane at one x are drawn
  // as one line (none: a cable of its own)
  cables?: { key: string; x: number; y0: number; y1: number; x1?: number; r?: number; color: string | null; lane?: string }[];
  boxes: ElevBox[];
  points: ElevPoint[];
  board?: { key: string; name: string; x: number; y: number; width: number; height: number };
  // Plumbing water outlets and drains: n is the fixture number on the "Plumbing" sheet
  water?: ElevWater[];
}

// A line on a room's ceiling (floor) view (key ceilings of the "Elevations" pages,
// ceilings.ceiling_data, decision 2026-11-17): key is its lanes on the view
// (lane:<room>.<plane>.<run>); ends as on the sheets (from, to) and by id (source, target:
// board, media, a box or a point id — the side panel chains a group by them); length inside
// the room with its walls, mm; transit: no end in the room. Older .epd: no source, target,
// transit (the panel chains by names)
export interface CeilingLine {
  key: string;
  group: string;
  color: string | null;
  from: string;
  to: string;
  source?: string;
  target?: string;
  transit?: boolean;
  mark: string;
  length: number;
  dims?: string[];  // scale values that measure the line (dim:<room>.<plane>.x1450)
}

export interface CeilingData {
  key: string;              // elevation:<room>.ceiling | .floor
  plane: "ceiling" | "floor";
  lines: CeilingLine[];
}

// Neighbouring wall at a corner: the inner angle (90 means visible together with the elevation) and what is on it
export interface ElevSide extends ElevWall {
  turn: number;
}

export interface Elevation extends ElevWall {
  title: string;
  behind: string;
  height: number;
  height_assumed: boolean;
  top: number;
  back: { id: string; n: number; type: string; x: number; y: number; posts: number; slot?: number; block?: number }[];
  face?: [XY, XY];        // inner face on the plan (model mm): starts at the left corner
  left?: ElevSide;        // neighbour at the left corner (previous in the walk)
  right?: ElevSide;       // neighbour at the right corner (next)
}
