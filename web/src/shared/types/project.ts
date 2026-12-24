// Projects of the viewer API (service/viewer.py): list, project, report and questions, manifest,
// overview and wiring variants

import type { XY } from "./common";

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
  // Who is asked (installer — 2026-11-28): the client's and the installer's
  // answer only clarifies, the studio accepts it in a thread (docs/question-threads.md); an older
  // build has no audience — the studio's
  audience?: Audience;
  options?: string[];
  option_labels?: Record<string, string>;  // how an option reads for a person, in the project language
  also?: string[];
  assumption?: unknown;
  unit?: string;
  target?: string;
  // The element of the drawing the question is about: point:<id> or
  // wall:<room>.<wall>, the key of a note's anchor and of the page objects; missing — none
  object?: string;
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

// "Мой ремонт" intake (docs/my-renovation-launch.md): the user uploads files, the operator parses
// them. queued — waiting, in_progress — the operator works on it, needs_input — more files are
// asked (intake_reason), ready — published; null — the old flow (a studio project): as before
export type IntakeStatus = "queued" | "in_progress" | "ready" | "needs_input";
// Plan of the project's space (docs/free-plan.md)
export type Plan = "free" | "pro";

export interface ProjectSummary {
  // Key of the project in addresses (/api/projects/{id}, #id): the id in the database (projects in
  // the database, docs/database.md), the folder name in the folder viewer
  id: string;
  name: string;  // folder name (slug): shown under the title
  title: string;
  built: number | null;
  // A build of the latest model version is queued or running (the database service builds in the
  // background after an edit); missing on an old server and in the folder viewer: never
  building?: boolean;
  stale: boolean;
  stages: Stage[];
  open_questions: number;
  waiting_answers?: number;  // client answers waiting for the studio; missing on an old server
  preview: boolean;  // out/preview.svg exists: the plan preview from the model
  // Services switched on for the project (electrical, plumbing, demolition; set in the admin):
  // the sections of the others are hidden (shared/domains.ts). Missing on an old server: all on
  services?: string[];
  // "Мой ремонт" intake; missing on an old server: the old flow. While it is queued, in_progress
  // or needs_input, sheets and the model answer 409 intake_pending: the page shows the waiting screen
  intake_status?: IntakeStatus | null;
  intake_reason?: string | null;  // what the operator asks for (needs_input), in the project language
  intake_since?: string | null;   // ISO time the status was set
  plan?: Plan;                    // plan of the project's space; missing on an old server
}

// A line of the setup chat: who said it and the words in the language of the page; at — when the
// server kept it (ISO; missing in the wizard body)
export interface SetupLine { who: "assistant" | "client"; text: string; at?: string }

export interface Project extends ProjectSummary {
  // Missing on an old server: everything allowed, except answers (they write nothing there)
  // review: take a client answer into account or send it back (the studio)
  // review: in a "Мой ремонт" project only the operator (a superuser) has it, not the owner
  // note: put pins on sheets and write in notes (docs/notes-mode.md; the database viewer only)
  // invite: invite people to the project — false in a free space (403 plan_required)
  can?: { choose_variant: boolean; answer?: boolean; review?: boolean; note?: boolean; invite?: boolean };
  // Whose screen it is (the database viewer only): the client has the chat button (widgets/ChatButton)
  // the owner of "Мой ремонт" is the client here; personal — such a project: no studio in it, the
  // chat says "the specialist"
  side?: "client" | "installer" | "studio";
  personal?: boolean;
  // The setup chat of the first visit as the client saw it (POST …/wizard, talk): the start of the
  // client's chat history (widgets/ClientFeed). Database viewer only: missing or null — none kept
  setup_talk?: SetupLine[] | null;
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
  // power — installed; steady, peak — share in the design peak (point_loads.backup_share): the steady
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
  // Plumbing estimate total (out/plumbing-estimate.*): goes into the project total together with
  // electrical
  estimate?: { total: number; material?: number; work?: number; currency: string; unpriced: number };  // material, work: no key — an older build
}

// Wiring variants (docs/wiring-variants.md): mode, route, distribution, path, conduit;
// when the cable goes in, rough light and the extra options are alike in every variant
export type VariantMode = "economy" | "standard" | "proper";
export type VariantRoute = "ceiling" | "floor";
export type VariantDistribution = "boxes" | "loop";
// axes: on the ceiling cables share a few lines, from each wall drop square to the line of the
// room's boxes
export type VariantPath = "right" | "shortest" | "axes";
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
  // false: the manifest holds only the chosen set, the neighbours come from GET …/variants
  // (pages/Viewer/useProjectData.ts); none: an older build, the summary is complete
  complete?: boolean;
  routes?: VariantRoute[];  // routes the project has (electrical.yaml routes); none: read from items
}
