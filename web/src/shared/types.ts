// Types of the viewer API responses (service/viewer.py) and the .epd page (docs/epd-format.md)

export type RoomKind = "living" | "kitchen" | "wet" | "service" | "outdoor";
export type XY = [number, number];
export type XYZ = [number, number, number];
export type Box = [number, number, number, number];

export interface Stage {
  stage: string;
  status: string;
  builds?: boolean;
}

// Who a question is for: the studio (designer), the client, the installer
export type Audience = "studio" | "client" | "installer";

export interface Question {
  id: string;
  stage: string;
  severity: string;
  state: string;
  text: string;
  answer: "value" | "choice" | "text" | "groups";
  // Who is asked (decision 2026-11-11, installer — 2026-11-28): the client's and the installer's
  // answer only clarifies, the studio accepts it in a thread (docs/question-threads.md); an older
  // build has no audience — the studio's
  audience?: Audience;
  options?: string[];
  option_labels?: Record<string, string>;  // how an option reads for a person, in the project language
  also?: string[];
  assumption?: unknown;
  unit?: string;
  target?: string;
}

export interface Issue {
  severity: string;
  file: string;
  path: string;
  message: string;
}

export interface Report {
  questions: Question[];
  issues: Issue[];
}

export interface ProjectSummary {
  // Key of the project in addresses (/api/projects/{id}, #id): the id in the database (projects in
  // the database, docs/database.md), the folder name in the folder viewer
  id: string;
  name: string;  // folder name (slug): shown under the title
  title: string;
  built: number | null;
  stale: boolean;
  stages: Stage[];
  open_questions: number;
  waiting_answers?: number;  // client answers waiting for the studio; missing on an old server
  preview: boolean;  // out/preview.svg exists: the plan preview from the model
  // Services switched on for the project (electrical, plumbing, demolition; set in the admin):
  // the sections of the others are hidden (shared/domains.ts). Missing on an old server: all on
  services?: string[];
}

export interface Project extends ProjectSummary {
  // Missing on an old server: everything allowed, except answers (they write nothing there)
  // review: take a client answer into account or send it back (the studio)
  // note: put pins on sheets and write in notes (docs/notes-mode.md; the database viewer only)
  can?: { choose_variant: boolean; answer?: boolean; review?: boolean; note?: boolean };
  // Notes whose edit is in the model and waits for the redraw, of the caller's side (database only)
  notes_applied?: number;
  report: Report | null;
  answers: Record<string, unknown>;
  artifact: boolean;
  dxf: string | null;
  files: string[];
  sources: string[];
  parsed?: { file: string; note: string }[];
  model: string[];
  // Installation by tasks (the "Tasks" tab, GET /work): only in the database mode; missing or
  // false in the folder viewer
  work?: boolean;
}

export interface ManifestPage {
  index: number;
  name: string;
  format: string | null;
  size: XY;
  file: string;
  stage?: string;  // sheet topic; "points" is the print schedule, no tab; "elevations" and "plumbing_elevations" are the elevations of a section
}

export interface Manifest {
  version: number;  // .epd format version (version.ts, FORMAT_VERSION)
  pages: ManifestPage[];
  variants?: Variants;  // wiring variants: the chosen one and a summary of all (pipeline.variant_block)
  overview?: Overview;  // project overview for the "Overview" tab (overview.py)
}

// What can go on the backup bus (overview.panel.reserve, panel_data.reserve_data): groups of the
// model, they stay the same in every wiring variant; no key: no backup, or an older build
export interface OverviewReserve {
  limit_kw: number | null;  // power of the source; null: a generator of unknown power
  limit_assumed: boolean;
  // power — installed; steady, peak — share in the design peak (loads.backup_share): the steady
  // part and the largest occasional appliance, one at a time (older builds: power counts whole).
  // kind: light | sockets | heavy (older builds have none: no "lighting only" pick)
  items: { id: string; purpose: string; power: number; steady?: number; peak?: number;
           kind?: "light" | "sockets" | "heavy"; on: boolean }[];
}

// What the master switch can cut (overview.panel.master, panel_data.master_data): groups of the
// model; on — cut now, or by the rule while there is no master switch yet; keep — a load that
// stays on by the rule (fridge, boiler, router…); active — the panel has the switch now
export interface OverviewMaster {
  active: boolean;
  items: { id: string; purpose: string; power: number; kind?: "light" | "sockets" | "heavy"; on: boolean; keep: boolean }[];
}

export interface Overview {
  object: { name: string; object: string; building: string; code: string; stage: string; organization: string };
  language: string;
  rooms: { id: string; name: string; area: number; wet: boolean }[];
  area: number;           // m²
  ceiling: { height: number; assumed: boolean };  // mm
  points?: { key: string; text: string; count: number; unit: string }[];
  panel?: {
    scheme: "economy" | "standard" | "premium"; phases?: number; input: string; input_assumed: boolean;
    devices: number; groups: number; modules: number; installed_w: number; calculated_w: number;
    reserve?: OverviewReserve;
    master?: OverviewMaster;
  };
  plumbing?: OverviewPlumbing;  // plumbing: fixtures, water, sewer (absent without plumbing.yaml)
}

export interface OverviewPlumbing {
  fixtures: { type: string; text: string; count: number }[];
  water: {
    distribution: "collector" | "tee"; hot: "riser" | "boiler" | null;
    cold_m: number; hot_m: number; outlets: number; input_assumed: boolean;  // m, along routes, without margin
  };
  sewer: { pipes: { d: number; m: number }[]; risers: number; bends: number; tees: number; errors: number };
  weak: number;  // plumbing weak spots
  // Plumbing estimate total (out/plumbing-estimate.*): goes into the project total together with electrical
  estimate?: { total: number; material?: number; work?: number; currency: string; unpriced: number };  // material, work: no key — an older build
}

// Wiring variants (docs/wiring-variants.md): mode, route, distribution, path, conduit;
// when the cable goes in, rough light and the extra options are alike in every variant
export type VariantMode = "economy" | "standard" | "proper";
export type VariantRoute = "ceiling" | "floor";
export type VariantDistribution = "boxes" | "loop";
export type VariantPath = "right" | "shortest";
export type VariantPlaster = "after" | "before";
// LED power supplies: at the strip (230 V from the room box) or in the panel (a 12 V line each)
export type VariantLedSupply = "room" | "board";
// Light: through junction boxes, or in a chain without boxes (panel → switch → lights)
export type VariantLightWiring = "boxes" | "chain";
// Besides the floor, where it always is: none, on the ceiling, on the ceiling and in the walls
export type VariantConduit = "none" | "ceiling" | "walls";
// A daisy chain point in conduit: the cable in and the cable out each in its own conduit, or both
// in one conduit of a larger diameter (one narrow chase)
export type VariantLoopConduit = "separate" | "shared";

export interface VariantSummary {
  key: string;            // «economy-floor-boxes»
  mode: VariantMode;
  route: VariantRoute;
  distribution: VariantDistribution;
  path?: VariantPath;     // no key: an older build, by the mode (optionsOf)
  conduit?: VariantConduit | boolean;  // boolean: an older build, yes or no on the ceiling
  plaster?: VariantPlaster;  // no key: an older build, after the plaster (optionsOf)
  rough_light?: boolean;  // lamp holders, bulbs and rough switches in the estimate
  panel_labels?: boolean;  // a sticker on each panel device; no key: an older build, yes
  insulation_test?: boolean;  // insulation test with a report; no key: an older build, yes
  protection_test?: boolean;  // RCD tripping and short-circuit current test with a report; no key: an older build, no
  led_supply?: VariantLedSupply;  // no key: an older build, at the strip (optionsOf)
  light_wiring?: VariantLightWiring;  // no key: an older build, through boxes (optionsOf)
  loop_conduit?: VariantLoopConduit;  // no key: an older build, separate conduits (optionsOf)
  total: number;          // estimate total
  material?: number;      // materials section; no key: an older build
  work?: number;          // rough and finish work; no key: an older build
  currency: string;
  unpriced: number;
  cable_m: number;
  devices: number;        // devices in the panel
  chases_m: number;
  conduit_m: number;      // conduit along routes
  edited: boolean;        // has manual route edits
}

export interface Variants {
  active: string;         // key of the chosen one
  default: string;        // "as in project"
  conduit?: VariantConduit | null;  // what was chosen; null: "don't know", by the mode; none: an older build
  led?: boolean;          // the project has LED outputs: the LED supply is asked; none: an older build
  items: VariantSummary[];  // the modes and the chosen one, also if it is a set from the wizard
}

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

// One point of a frame: its kind (socket, switch, pass_switch, data, tv…), its posts and whether
// it is the point the hint is about
export interface BlockItem {
  type: string;
  posts: number;
  own: boolean;
}

// Frame on a wall: posts in all, mm from the wall start and the floor, key of the wall elevation
export interface PointBlock {
  posts: number;
  x: number;
  y: number;
  wall: string;
  items?: BlockItem[];  // every point of the frame, left to right; absent in older builds
}

// Cable of a junction box (wiring sheet): its key, the group, the cable mark and length, m
export interface BoxCable {
  key: string;            // wire:<id>
  group: string;
  mark: string;           // "3x1.5", as in the estimate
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
}

// Core insulation colour and what the core does: L phase, N neutral, PE earth, SW the switched
// phase of key `key` of a switch, T1 / T2 the travellers of pass switches
export type CoreColor = "brown" | "blue" | "yellow_green" | "black" | "grey";
export type CoreRole = "L" | "N" | "PE" | "SW" | "T1" | "T2";

// A core of a cable in the box; role null — the core is not needed (it is in spare); remark — it
// works not by its colour: its end gets heat shrink of this colour (a blue core as the switched
// phase — brown heat shrink)
export interface BoxCore {
  color: CoreColor;
  role: CoreRole | null;
  key?: number;
  remark?: CoreColor;
}

// One end in a joint or a spare one: the core of colour `color` of the cable `cable` (in.key or
// out[].key of BoxData)
export interface BoxCoreEnd {
  cable: string;
  color: CoreColor;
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

// Flush box of a point where wires are joined (switches of lights in a chain; decision
// 2026-11-25: looped sockets have none, their jumpers go through the double terminals): how, the
// cables in and out (as in BoxData) and the joints. A cable of out that is not in the joint of a
// conductor runs on from the device terminals (the switched wire, travellers)
export interface SpliceData {
  method: SpliceMethod;      // the studio setting in its price list
  deep_mm: number;           // the flush box is at least this deep
  in: BoxFeed | null;
  out: BoxBranch[];
  devices: number;           // devices of the point (taps)
  joints: SpliceJoint[];
}

export interface ObjectCard {
  title: string;
  rows: [string, string][];
  block?: PointBlock;  // absent in builds made before it appeared
  box?: BoxData;       // junction box (box:<id>): its cables; absent in older builds
  splice?: SpliceData; // point (point:<id>) whose flush box joins wires; absent in older builds
  brief?: ObjectCard;  // wiring line or box: the short card of the simple interface mode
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

export interface Scene {
  ceiling: number;
  assumed: { ceiling: boolean; openings: string[] };
  floors: { key: string; rings: XY[][]; kind?: RoomKind }[];  // no kind: built before it appeared
  slab?: XY[][];  // outer rings of the floor slab; none: built before it appeared
  walls: { key: string; polys: XY[][][]; z: [number, number]; normals: XY[] }[];
  wires: Record<string, SceneWire>;
  points: Record<string, { pos: XYZ; inward: XY | null; type: string; room?: string; group: string | null; color: string }>;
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

// --- Panel front view (key panel of the "Panel" sheet page) ---

export interface PanelModel {
  id: string;           // «generic.breaker»
  brand: string;
  series: string;
  modules: number;
  width: number;        // mm
  height: number;       // mm
  style: string;        // how to draw: breaker, diff, rcd, relay, spd, changeover, ats, input, feed
  body: string;
  lever: string;
  accent?: string;
}

// Panel enclosure from the catalogue (panel_catalog.Enclosure): a real panel, mm
export interface PanelEnclosure {
  id: string;           // "hager.VS212PD"; an on-site one is "fitted.7x12"
  brand: string;
  series: string;
  article: string;      // article; empty for an on-site enclosure
  title: string;        // «Hager Golf VS212PD»
  rows: number;
  per_row: number;      // modules per rail
  width: number;
  height: number;
  depth: number;
  pitch: number;        // rail step
  body: string;
}

export interface PanelDevice {
  id: string;           // QS1, KV1, QF4…
  key: string;          // device:QF4, like the table row keys
  kind: string;
  label: string;        // on the device: "C16 30 мА"
  title: string;
  name?: string;        // full name, no abbreviations, with the poles: "Дифференциальный автомат 1P+N" (absent in old .epd)
  about?: string;       // what it does, one sentence in plain words (absent in old .epd)
  model: PanelModel;
  group?: string;
  feeds?: string[];     // groups under a shared RCD or behind the master switch contactor
  assumed?: boolean;
  reserve?: boolean;
  master?: boolean;     // behind the master switch contactor (a contactor itself: master and its bus)
  row?: number;         // enclosure rail from the top, from 0
  phase?: string;       // three phases: L1, L2, L3 or 3P (all three)
}

export interface PanelGroup {
  purpose: string;
  purpose_assumed: boolean;
  cable: string;
  cable_assumed?: boolean;  // cable type not in the model: by the point kinds (absent in old .epd)
  power: number;        // W
  current: number;      // A
  assumed: boolean;
  loads: number;
  color: string | null;
  split_of: string | null;  // a line of an overloaded group split on the panel (QF8.2)
  phase?: string;       // three phases: L1, L2, L3 or 3P
}

// Device stickers (key panel.stickers, sheets/stickers.py): sizes in mm, text as curves
export interface PanelSticker {
  id: string;           // QF12
  row: number;          // rail
  title: string;        // full purpose
  icon: string;         // key in icons
  number: string;       // SVG paths of the text, in sticker mm
  name: string;
  short_id: string;     // the line number alone: 12; QS1 stays QS1
  short_number: string;  // its SVG path
  color: string;        // group colour; a device without a group is neutral
  on_color: string;     // number on that colour
}

export interface PanelStickers {
  width: number;
  height: number;
  pad: number;
  rule_y: number;
  band: string;         // SVG path of the band under the number, colour stickers
  icon: { x: number; y: number; size: number; stroke: number };
  items: PanelSticker[];
  icons: Record<string, string[]>;  // SVG paths in a 24-unit box
}

// Battery box at a hybrid inverter (key panel.dc): battery breaker, solar strings
export interface PanelDc {
  enclosure: PanelEnclosure;
  devices: PanelDevice[];
  battery: { voltage: number; voltage_assumed: boolean; capacity: number | null; power: number;
             power_assumed: boolean; current: number; rating: number; cable: number };
  pv_strings: number;
  texts: { title: string; battery: string; pv: string; kwh?: string };  // kwh is missing in an old .epd
}

// 12 V line from an LED supply in the LED box to its output (key panel.led.lines); length,
// cable and drop come from the wiring and are missing without it
export interface PanelLedLine {
  device: string;       // G1
  point: string;        // LED output id
  title?: string;       // what it lights — room: "Підсвітка кухні — Зал-вітальня" (absent in an older .epd)
  group: string;        // breaker that feeds the supply
  color: string | null; // group colour
  metres: number;       // strip, m
  metres_assumed: boolean;  // strip not described: the default length
  power: number;        // W
  power_assumed: boolean;
  supply: number;       // supply rating, W
  current: number;      // strip current at 12 V, A
  length?: number;      // line, m
  cable?: string;       // "2x2.5"
  drop?: number;        // voltage drop, %
  drop_ok?: boolean;
}

// LED supplies box under the panel (key panel.led, led_supply "board"): a supply per LED output
export interface PanelLed {
  enclosure: PanelEnclosure;
  devices: PanelDevice[];
  voltage: number;
  drop_max: number;     // %
  lines: PanelLedLine[];  // in device order
  texts: { title: string; strip: string; from: string };  // strip "лента {m} м", from "питание от {g}"
}

export interface PanelData {
  name: string;
  phases: number;
  phase_loads?: Record<string, number>;  // three phases: installed power by phase, W
  scheme: "economy" | "standard" | "premium";
  input: { label: string; assumed: boolean };
  enclosure?: PanelEnclosure | null;  // missing means an on-site enclosure (old .epd)
  devices: PanelDevice[];
  groups: Record<string, PanelGroup>;
  totals: { installed: number; demand: number; calculated: number; current: number; modules: number };
  warnings: { severity: string; text: string; group: string | null }[];
  stickers?: PanelStickers;  // an older .epd has none
  texts: { title: string; grid: string; reserve: string; master?: string };
  // to is where LOAD arrives (the QS3 output breaker or the switch directly), switch is the ATS
  // KM1 or the switch SA1: from QS3 into its input II
  external?: { id: string; kind: string; title: string; to: string; switch?: string; feed: string | null };
  dc?: PanelDc;
  led?: PanelLed;       // an older .epd has none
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
  // x1: a horizontal piece at height y0 from x to x1 — the turn past an opening (older .epd: none)
  chases: { x: number; y0: number; y1: number; wide: boolean; low: boolean; x1?: number }[];
  // Fixings on the cable drops (older .epd: none); n is how many clips or pads stand there in one line
  fixings?: { x: number; y: number; n?: number }[];
  // Cables along the wall from the ceiling (floor) to their point (older .epd: none), line key wire:<id>
  // x1: the turn past an opening, horizontal at height y0 from the drop at x to the point at x1;
  // r: its bend radius on the cable axis, mm (none: a cable without sizes, a sharp corner)
  cables?: { key: string; x: number; y0: number; y1: number; x1?: number; r?: number; color: string | null }[];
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

// Studio price page (GET /api/prices, pipeline.price_page): electrical works and materials, the
// studio price (the studio price list, kept in the database) and, for works, the market spread (market.yaml)
export interface MarketQuote { source: string; price: number; text: string }
export interface MarketSpread {
  n: number; min: number; q1: number; median: number; q3: number; max: number;
  basis: string;              // what is compared: wall material, unit
  quotes: MarketQuote[];      // by price, cheapest first
}
// How wires are joined in the flush boxes of switches (the studio's price list, key splice):
// Wago 221 clamps or crimp sleeves with heat shrink
export type SpliceMethod = "wago" | "crimp";
export interface PriceRow {
  key: string;                // estimate item key: work.* or a material; with a parameter — cable.3x1.5
  kind?: "work" | "material"; // missing on an older server: works only
  section: "rough" | "finish" | "material_rough" | "material_finish";
  unit: string;
  name: { ru: string; uk: string };
  hint: { ru: string; uk: string } | null;
  price: number | null;       // studio price; null — none in the studio price list
  market: MarketSpread | null;
}
// Period of market prices: "YYYY" or "YYYY-MM"; no dated sources — empty strings
export interface MarketPeriod { start: string; end: string; dated: number; undated: number }
export interface MarketSource {
  id: string; name: string; url: string; date: string;
  kind: "company" | "master" | "platform" | "review"; note: string;
}
export interface PricePage {
  file: string;
  exists: boolean;
  currency: string;
  date: string;
  note: string;
  splice?: SpliceMethod;   // missing on an older server: "wago"
  rows: PriceRow[];
  stale?: string[];        // finish materials the list still prices: ignored, dropped on the next save
  market: { region: string; collected: string; currency: string; period: MarketPeriod; sources: MarketSource[] } | null;
  issues: string[];
  editable: boolean;
}

// Installation by tasks: GET /api/projects/{key}/work and the answer of every write
// (docs/service-api.md, "Просмотр: монтаж по задачам"). Money is numbers, the page formats it
export type WorkStatus = "proposed" | "todo" | "in_progress" | "review" | "returned" | "accepted";
export type WorkPlanState = "draft" | "proposed" | "approved" | "closed";
export type WorkDomain = "electrical" | "plumbing" | "other";
export type WorkPhotoRule = "required" | "optional" | "none";
export type WorkRight = "work_do" | "work_accept" | "work_manage";
export type WorkCan = Record<WorkRight, boolean>;
export interface WorkPerson { id: string; name: string }
// The studio acted for the client (decision 2026-11-12): how the client confirmed it
export type WorkChannel = "phone" | "telegram" | "other";
export interface WorkOnBehalf { channel: WorkChannel; note: string }

export interface WorkLine {
  id: string;
  key: string;
  kind: "work" | "material";
  title: string;
  unit: string;
  plan_qty: number;
  fact_qty: number | null;  // null: as planned
  price: number | null;     // null: no price ("price to be agreed")
  sum: number | null;       // (fact_qty ?? plan_qty) × price; null without a price
}

export interface WorkPhoto {
  id: string;
  url: string;
  file_name: string;
  content_type: string;
  size: number;
  caption: string;
  author: string;           // an access code: "код: <label>"
  user_id: string | null;   // null: uploaded with an access code (only the studio deletes it)
  created_at: string | null;
}

// kind status: a status change; return: sent back with a comment (status "returned")
export interface WorkComment {
  id: string;
  kind: "comment" | "status" | "return";
  status: WorkStatus | null;
  text: string;
  author: string;
  user_id: string | null;
  on_behalf: WorkOnBehalf | null;  // the studio did it for the client, with the client's channel
  created_at: string | null;
}

export interface WorkPayment { id: string; amount: number; paid_on: string; note: string; created_at: string | null }

export interface WorkTask {
  id: string;
  key: string | null;         // electrical.cable; null for a task the studio added
  domain: WorkDomain;
  position: number;
  title: string;              // project language
  description: string;
  status: WorkStatus;
  extra: boolean;             // extra work outside the approved plan
  photo: WorkPhotoRule;
  result: string[];           // acceptance criterion, project language
  checked: number[];          // ticked points of result, ascending (PATCH …/checks)
  after: string[];            // ids or keys of tasks of the plan it goes after
  waiting: { id: string; title: string }[];  // tasks before it not accepted yet
  assignee: WorkPerson | null;
  materials_included: boolean;
  money_editable: boolean;    // prices, own lines and materials_included may change
  lines: WorkLine[];
  work_total: number;
  material_total: number;
  total: number;
  paid: number;
  settled: boolean;           // paid ≥ total
  unpriced: number;           // lines without a price
  photos: WorkPhoto[];
  comments: WorkComment[];
  payments: WorkPayment[];
}

export interface WorkTotals {
  work: number; material: number; total: number; paid: number;
  tasks: number; accepted: number; settled: number; unpriced: number;
}

export interface WorkPlan {
  id: string;
  state: WorkPlanState;
  currency: string;               // of the estimates: "грн"
  model_version: number | null;   // the model the plan was made and approved from
  created_at: string | null;
  approved_at: string | null;
  approved_by: string | null;
  approved_on_behalf: WorkOnBehalf | null;  // approved by the studio for the client
  closed_at: string | null;
  totals: WorkTotals;
}

export interface WorkState {
  plan: WorkPlan | null;          // null: no plan yet
  tasks: WorkTask[];
  draft_available: boolean;       // the latest build has a work_plan draft
  model_version: number | null;   // the latest model version of the project
  assignees: WorkPerson[];        // only for work_manage
  can: WorkCan;
}

// --- Product feedback (POST /api/feedback, decision 2026-11-12) ----------------------------------
// About the service itself, not about a work task. Sent as multipart; the context is a JSON string

export type FeedbackKind = "bug" | "idea" | "other";

// Where the user was when writing: attached by the page itself, not typed
export interface FeedbackContext {
  sheet: string | null;   // the open tab: a sheet name, "overview", "estimate", "work", a wall
  path: string;           // the address after the host: /#kv42
  version: string;        // the product version and build (shared/version.ts)
  viewport: string;       // "1440×900@2"
  user_agent: string;
}

export interface FeedbackBody {
  kind: FeedbackKind;
  text: string;
  context: FeedbackContext;
  project?: string | null;  // the project key, if a project is open
  photos?: File[];          // screenshots, up to FEEDBACK_PHOTOS
}

// --- Team and access of a studio (GET /api/studio/access, docs/service-api.md) ---------------
// Times are ISO strings. A project member's expires is null for an open-ended term

export type StudioRole = "owner" | "designer" | "installer";
export type ProjectGuestRole = "client" | "installer";
export type AccessCodeRole = "viewer" | "client_code";
export type InviteState = "active" | "accepted" | "revoked" | "expired";
export type AccessDays = 7 | 30 | 90 | null;   // null — open-ended

export interface AccessUser { id: string; name: string; email: string | null; phone: string | null }
export interface StudioMember { user: AccessUser; role: StudioRole; since: string }
export interface StudioInvite {
  id: string;
  role: StudioRole | ProjectGuestRole;
  email: string | null;
  project: { id: string; name: string } | null;   // null — an invite to the studio
  access_days: number | null;                     // the term after accepting; null — open-ended
  created: string;
  expires: string;                                // the link itself
  by: string | null;
  state: InviteState;
}
export interface ProjectGuest { user: AccessUser; role: ProjectGuestRole; since: string; expires: string | null; state: "active" | "expired" }
export interface ProjectCode {
  id: string; label: string; role: AccessCodeRole; created: string; expires: string;
  state: "active" | "revoked" | "expired";
  code: string | null;                            // the code text while active
}
export interface AccessProject { id: string; name: string; slug: string; members: ProjectGuest[]; codes: ProjectCode[] }
export interface StudioAccess {
  studio: { id: string; name: string };
  me: { id: string; role: StudioRole };
  members: StudioMember[];
  invites: StudioInvite[];
  projects: AccessProject[];
}

// --- Revisions of a project (GET /api/projects/{key}/revisions, docs/service-api.md, «Просмотр:
// редакции»): named points the studio fixes; the database viewer only (the folder one answers 404)

export interface Revision {
  number: number;
  name: string;                  // "v2"
  label: string | null;          // in the project language, written by the server: not translated
  created_at: string;
  author: { kind: "system" | "user" | "operator"; name: string };
  version: number;               // model version
  current: boolean;              // it is the latest model version: nothing changed since
  built: boolean;                // it has a build with sheets
  built_at: string | null;
  artifact: boolean;             // as Project.artifact, dxf and files, but of that build
  dxf: string | null;
  files: string[];
}

export interface RevisionList {
  revisions: Revision[];         // v1 first
  latest_version: number | null;
  fixed: boolean;                // the latest model version is a revision already
  can_fix: boolean;              // the caller has the right review
}
