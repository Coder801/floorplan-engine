import type { Box, RoomKind, XY, XYZ } from "./common";
import type { PanelData } from "./panel";
import type { CeilingData, Elevation } from "./elevation";
import type { SpliceMethod } from "./prices";

// --- .epd page ---

export interface Item {
  k: "s" | "f";
  c: string;
  w?: number;
  l: string;
  o?: string;
  d: string;
}

// Legend for the viewer badge (key legend of the electrical, lighting and wiring pages): the
// icon is the same primitives as on the sheet (sheet mm), and what it means
export interface LegendEntry {
  key: string;     // symbol: socket, switch, board, led_strip…; wiring: wires_light, wires_sockets…
  text: string;
  items: Item[];
}

// One point of a frame: its kind (socket, switch, pass_switch, cross_switch, data, tv…), its posts
// and whether it is the point the hint is about
export interface BlockItem {
  type: string;
  posts: number;
  own: boolean;
  keys?: number;  // a switch with two keys; absent — one (and in builds before 2026-12-22)
}

// Frame on a wall: posts in all, mm from the wall start and the floor, key of the wall elevation
export interface PointBlock {
  posts: number;
  x: number;
  y: number;
  wall: string;
  length?: number;     // the wall, mm: the distance to its end; absent in builds before 2026-12-22
  items?: BlockItem[];  // every point of the frame, left to right; absent in older builds
}

// Cable of a junction box (wiring sheet): its key, the group, the cable mark and length, m
export interface BoxCable {
  key: string;            // wire:<id>
  group: string;
  mark: string;           // "3x1.5", as in the estimate; a line of several cables "2x1.5+2x1.5" (shared/cable.ts)
  length_m: number;
}

// Where the box is fed from: the panel, another box or a point (a loop); from_key: null — unknown
export interface BoxFeed extends BoxCable {
  from: string;           // name in the project language: "ЩР", "К3"
  from_key: string | null;  // board, box:<id>, point:<id>
}

// A cable out of the box: to a point (number on the electrical sheet) or to the next box
export interface BoxBranch extends BoxCable {
  to: string;             // name in the project language: "Вимикач, Коридор", "К2"
  to_key: string;         // point:<id> or box:<id>
  kind: "box" | "point";
  point_type: string | null;
  number: number | null;  // point number on the electrical sheet
}

// Junction box with its cables: the scheme of the pinned box hint (widgets/BoxScheme)
export interface BoxData {
  label: string;
  size: string;
  mm?: [number, number];    // outer size, mm: width, height (every box is square-cornered); absent in older builds
  in: BoxFeed | null;
  out: BoxBranch[];
  wires?: BoxWires | null;  // what core joins what; null — not worked out, absent in older builds
  place?: BoxPlace;         // where the box stands; absent in older builds and without a room view
}

// Where a junction box stands (key place of box, docs/epd-format.md), model
// mm: the centre x and y from the walls x_from (left) and y_from (bottom) as the fixing rows
// (FixingData), null — from the room's edge; the inner outline of the room from the same origin, Y up;
// wall — the wall code of a box on a wall, else null
export interface BoxPlace {
  room: string;
  surface: "ceiling" | "floor" | "wall";
  wall: string | null;
  x: number;
  y: number;
  x_from: string | null;
  y_from: string | null;
  outline: [number, number][];
  side: number;
}

// Core insulation colour and what the core does: L phase, N neutral, PE earth, SW the switched
// phase of key `key` of a switch, T1 / T2 the travellers of pass switches (into an intermediate
// switch when there is one), T1' / T2' the travellers out of the intermediate switch
export type CoreColor = "brown" | "blue" | "yellow_green" | "black" | "grey";
export type CoreRole = "L" | "N" | "PE" | "SW" | "T1" | "T2" | "T1'" | "T2'";

// A core of a cable in the box; role null — the core is not needed (it is in spare); remark — it
// works not by its colour: its end gets heat shrink of this colour (a blue core as the switched
// phase — brown heat shrink); part — the cable of a line of several ("2x1.5+2x1.5"), from 1;
// absent for a line of one cable. key of a traveller — the pair number with two intermediate
// switches and more
export interface BoxCore {
  color: CoreColor;
  role: CoreRole | null;
  key?: number;
  remark?: CoreColor;
  part?: number;
}

// One end in a joint or a spare one: the core of colour `color` of the cable `cable` (in.key or
// out[].key of BoxData); part — which cable of a line of several, as in BoxCore
export interface BoxCoreEnd {
  cable: string;
  color: CoreColor;
  part?: number;
}

// A joint of the box: one crimp sleeve. switch — point:<id> whose key `key` (SW) or travellers
// (T1, T2: pass switch A of the pair) it is; assumed — which key switches what is an assumption
export interface BoxJoint {
  role: CoreRole;
  key?: number;
  switch?: string;
  assumed?: boolean;
  ends: BoxCoreEnd[];
}

// What the build cannot lay out in the box, by code (docs/epd-format.md, key wires):
// switched_elsewhere (the switch and its light are in different boxes), no_light, cross_needed —
// of the switch `switch`; spare_key — its key `key`;
// unswitched, many_switches, too_few_cores — of the point `point`
export interface BoxWiresWarning {
  code: string;
  switch?: string;
  point?: string;
  key?: number;
}

// The joints of a junction box by core (key wires of box, docs/epd-format.md): the cores of each
// cable, the joints, the cores left unjoined (insulate in the box) and the warnings
export interface BoxWires {
  cores: Record<string, BoxCore[]>;
  joints: BoxJoint[];
  spare: BoxCoreEnd[];
  warnings: BoxWiresWarning[];
}

// One joint in a flush box, per conductor (only the joined ones, in the order L, N, PE): the
// incoming cable is always in it, out lists the cables of SpliceData.out that join it too
export interface SpliceJoint {
  conductor: "L" | "N" | "PE";
  wires: number;          // wires in the joint
  out: string[];          // wire:<id> of SpliceData.out joined here
  taps: number;           // taps to the devices of the point
  clamps: string[];       // Wago 221 models: "412" | "413" | "415", two for more than five wires; crimp: []
  sleeves: number;        // crimp sleeves: 1 with crimp, 0 with wago
}

// Flush box of a point where wires are joined (switches of lights in a chain: looped sockets have
// none, their jumpers go through the double terminals): how, the cables in and out (as in BoxData)
// and the joints. A cable of out that is not in the joint of a
// conductor runs on from the device terminals (the switched wire, travellers)
export interface SpliceData {
  method: SpliceMethod;      // the studio setting in its price list
  deep_mm: number;           // the flush box is at least this deep
  in: BoxFeed | null;
  out: BoxBranch[];
  devices: number;           // devices of the point (taps)
  joints: SpliceJoint[];
}

// A line in a sleeve of a cable pass: the shape of each of its cables, no sizes (the studio cable
// sizes are internal, the drawing draws cables to no scale)
export interface SleeveCable {
  key: string;                       // wire:<id>
  group: string;
  mark: string;
  shapes: ("flat" | "round")[];      // power flat, low voltage round
}

// One sleeve of a pass: outer and inner Ø, mm, and its cables
export interface SleeveItem {
  d: number;
  inner: number;
  by_section: boolean;               // a cable without studio sizes, alone in the sleeve of its conduit
  cables: SleeveCable[];
}

// Cable pass (pass:<id>): its sleeves for the drawing in the hint (PassScheme)
export interface PassSleeves {
  circuit: "power" | "low";
  wall_mm: number;                   // 0 — unknown
  wall_assumed: boolean;
  out_mm: number;                    // a sleeve sticks out this far on each side
  items: SleeveItem[];
}

export interface ObjectCard {
  title: string;
  rows: [string, string][];
  block?: PointBlock;  // absent in builds made before it appeared
  box?: BoxData;       // junction box (box:<id>): its cables; absent in older builds
  splice?: SpliceData; // point (point:<id>) whose flush box joins wires; absent in older builds
  sleeves?: PassSleeves; // cable pass (pass:<id>): its sleeves and cables; absent in older builds
  brief?: ObjectCard;  // wiring line or box: the short card, its title names the row of the stack chooser (PickList)
  fixing?: FixingData; // fixing row, spot or wall drop on a ceiling (floor) view of the elevations; absent in older builds
}

// Binding of a fixing on a ceiling (floor) view (key fixing, docs/epd-format.md: the rough-in
// sheets merged into the ceiling views of the elevations), model mm. A row (frow:) and a spot
// (fix:) are on the ceiling or the floor: the row axis is
// offset from a wall across the row, the first spot from a wall along it; x and y are counted
// from the walls x_from (left) and y_from (bottom), null — from the room's edge. axis: "h" (along
// X) or "v" (along Y); the format names them "x" | "y"; null — a slanted piece. A spot adds its
// place and what stands there. A wall drop (clamp:, surface "wall") holds the clamps or clips by
// height on one wall
export interface FixingData {
  room: string;
  surface: "ceiling" | "floor" | "wall";
  // a row and a spot
  row?: string;              // "Р3"
  axis?: string | null;
  offset?: number;
  first?: number;
  step?: number | null;      // null — a row of one spot
  count?: number;            // a row: spots; a wall drop: fixings at each height
  x_from?: string | null;
  y_from?: string | null;
  // a spot
  spot?: string;             // "Р3.2"
  x?: number;                // a spot: from x_from; a wall drop: from the start of the wall
  y?: number;
  items?: string[];          // estimate item of each fixing: cable_pad, conduit_clip.20…
  lines?: string[];          // ids of the lines held here
  stacks?: string[][];       // the lines on each pad (bare cable)
  // a wall drop
  wall?: string;             // wall code "1.A"
  elevation?: string;        // elevation:<room>.<wall>
  heights?: number[];        // from the floor, top down
  item?: string;             // dowel_clamp or conduit_clip
}

export interface TableRow {
  cells: string[];
  keys?: string[];
  color?: string;
  section?: boolean;
  hint?: string;          // row note: an "i" icon in the estimate, a tooltip on a held side table row
  group?: string;         // QF group of a row of "Groups": the row has an eye (filter3d)
  marker?: "square";      // icon without colour: a panel device not on a group line
  scope?: WorkScope;      // estimate work row: what its price covers (the row unfolds)
}

// Work scope of an estimate row, in the project language (electrical/work_scope.py): operations
// inside the price and the handover result
export interface WorkScope {
  includes: string[];
  result: string;
}

export interface SideTable {
  title: string;
  columns: string[];
  align: string[];
  rows: TableRow[];
  total?: string[];
  notes?: string[];
}

export interface SceneWire {
  group: string;
  color: string;
  route: "ceiling" | "floor";
  from: string;
  to: string;
  room?: string;  // target room, for the filter
  pts: XYZ[];
}

export interface ScenePoint {
  pos: XYZ;
  inward: XY | null;
  type: string;
  room?: string;
  group: string | null;
  color: string;
  posts?: XYZ[];  // mechanism on a wall: centres of its posts in the frame; none: built before it appeared
  keys?: number;  // a switch with two keys
}

export interface Scene {
  ceiling: number;
  assumed: { ceiling: boolean; openings: string[] };
  floors: { key: string; rings: XY[][]; kind?: RoomKind }[];  // no kind: built before it appeared
  slab?: XY[][];  // outer rings of the floor slab; none: built before it appeared
  walls: { key: string; polys: XY[][][]; z: [number, number]; normals: XY[] }[];
  wires: Record<string, SceneWire>;
  points: Record<string, ScenePoint>;
  boxes: Record<string, { pos: XYZ; inward: XY | null; label: string; room?: string; group: string }>;
  board?: { pos: XYZ; inward: XY | null };
  // Plumbing (epd/plumbing.plumbing_scene): pipes by height, supplies on the wall, risers
  pipes?: Record<string, ScenePipe>;
  fixtures?: Record<string, { key: string; kind: PipeKind; color: string; pos: XYZ; inward: XY; room?: string }>;
  risers?: { key: string; pos: XY; r: number; z: [number, number]; room?: string }[];
  // Floor heating (epd/heating_scene.py): zone id → its 3D; none: no zones or built before it appeared
  heating?: Record<string, SceneHeating>;
}

// A floor heating zone in 3D: the sheet's zone lifted by height (model mm)
export interface SceneHeating {
  key: string;          // heating:<id>
  room: string;
  thermostat: string;   // id of its controller point
  area: XY[][][];       // heated area: polygons (outer ring and holes)
  cable: XYZ[];         // the serpentine in the screed
  lead: XYZ[];          // cold lead: from the controller down to the floor and to the serpentine
  sensor: XYZ[];        // floor sensor conduit, the same way
  feed: { wires: string[]; boxes: string[] };  // lines and boxes from the panel to the controller
  colors: { tint: string; frame: string; cable: string; lead: string; sensor: string };
}

export type PipeKind = "cold" | "hot" | "sewer";

export interface ScenePipe {
  key: string;      // pipe:<id>
  kind: PipeKind;
  d: number;        // Ø, mm
  color: string;
  room?: string;
  pts: XYZ[];
}

export interface Page {
  name: string;
  format: string | null;
  size: XY;
  background: string;
  items: Item[];
  view?: Box;
  model?: [number, number, number];
  stage?: string;
  tables?: SideTable[];
  objects?: Record<string, ObjectCard>;
  chains?: Record<string, string[]>;
  areas?: Record<string, XY[][]>;
  floors?: Record<string, XY[][]>;  // plan sheet: room and zone floors, filled on hover (engine/sheet/floors.ts)
  groups?: Record<string, string[]>;
  scene?: Scene;
  panel?: PanelData;
  estimate?: SideTable;  // the estimate is on the wiring page ("Estimate" tab, side.estimate_side_table)
  elevations?: Elevation[];
  ceilings?: CeilingData[];  // ceiling (floor) views of these sheets with their lines, for the side panel
  legend?: LegendEntry[];  // the legend is a badge on the drawing (widgets/Legend)
}
