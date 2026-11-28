// Notes on sheets (docs/notes-mode.md; docs/service-api.md, «Просмотр: заметки на листах»): a note
// is a thread (kind note) with an anchor — a point (point:<id>) or a wall (wall:<room>.<wall>) of
// the drawing, the place of the click in model mm and the sheet it was left on. The requests of
// notes and the pure rules of the page: what takes a pin, sheet mm ↔ model mm, the filters of the
// list, the redraw status. Where a pin is drawn — the canvases (engine/sheet/notes.ts,
// engine/elevation/notes.ts). Only the database viewer has notes: the folder viewer answers 404.

import { base } from "./api";
import i18n from "./i18n";
import { ThreadError, type Thread, type ThreadList } from "./threads";
import type { Audience, XY } from "./types";

// Where the click was, model mm: on a plan sheet — the plan point; on an elevation — the wall and
// mm of the wall (x from its left corner, y from the floor), and the server adds its plan point
// on the wall's inner face (no plan when the build had no face of that wall)
export type NoteAt = { plan: XY } | { wall: string; x: number; y: number; plan?: XY };

export interface NoteAnchor {
  key: string;     // point:<id> | wall:<room>.<wall>
  sheet: string;   // stage of the page the pin was put on
  at: NoteAt;
  present?: boolean;  // the element is on the drawing of the latest build (the server); false — gone
}

export interface Note extends Thread {
  kind: "note";
  number: number;
  audience: Audience;  // the side of the author
  anchor: NoteAnchor;
  model_version: number | null;
}

// What the composer sends (POST /notes)
export interface NoteBody { anchor_key: string; anchor_sheet: string; anchor_at: NoteAt; text: string }

// The composer at the click: what it pins and where on the screen it opens (px of the stage)
export interface NoteDraft extends NoteAnchor { x: number; y: number }

export const isNote = (t: Thread): t is Note => t.kind === "note" && !!t.anchor && typeof t.number === "number";

// --- What takes a pin --------------------------------------------------------------------------

const PLANES = new Set(["ceiling", "floor"]);  // elevation:<room>.ceiling is a view, not a wall

// The anchor key of an object under the cursor, null if it takes no pin (decision 3: only points
// and walls; the panel is planned but off; cables, boxes, devices, openings — never). An
// elevation names its wall elevation:<room>.<wall>: it is sent as wall:<room>.<wall>
export function anchorKey(o: string | null | undefined): string | null {
  if (!o) return null;
  const i = o.indexOf(":");
  const kind = o.slice(0, i), rest = o.slice(i + 1);
  if (i <= 0 || !rest) return null;
  if (kind === "point") return o;
  if (kind === "wall") return rest.includes(".") ? o : null;
  if (kind === "elevation") {
    const dot = rest.lastIndexOf(".");
    return dot > 0 && !PLANES.has(rest.slice(dot + 1)) ? `wall:${rest}` : null;
  }
  return null;
}

// The wall of an elevation key (elevation:kitchen.w2 → kitchen.w2), of a wall anchor too
export const wallOf = (key: string): string | null => {
  const m = /^(?:elevation|wall):(.+\..+)$/.exec(key);
  return m && !PLANES.has(m[1].slice(m[1].lastIndexOf(".") + 1)) ? m[1] : null;
};

// --- Sheet mm ↔ model mm (docs/epd-format.md, «Из модели в лист»: x' = k·x + tx, y' = ty − k·y) --

export type Model = [number, number, number];

export const toSheet = ([k, tx, ty]: Model, [x, y]: XY): XY => [k * x + tx, ty - k * y];
export const toModel = ([k, tx, ty]: Model, [x, y]: XY): XY => [(x - tx) / k, (ty - y) / k];

// A click in model mm rounded to a millimetre: the AI rounds it further (docs/notes-mode.md)
export const roundMm = ([x, y]: XY): XY => [Math.round(x), Math.round(y)];

// The plan point of a note's click: of the plan sheet, or the server's point on the wall face
export const planAt = (at: NoteAt): XY | null => ("plan" in at && at.plan ? at.plan : null);

// The element of the note is gone from the latest build (the server's anchor.present)
export const gone = (n: Pick<Note, "anchor">): boolean => n.anchor.present === false;

// A plan point on a wall face (model mm, [left corner, right corner]): mm from the left corner,
// clamped to the wall; null for a face of zero length
export function alongFace(face: [XY, XY], [x, y]: XY): number | null {
  const [[x0, y0], [x1, y1]] = face;
  const dx = x1 - x0, dy = y1 - y0, len = Math.hypot(dx, dy);
  if (len < 1e-6) return null;
  const s = ((x - x0) * dx + (y - y0) * dy) / len;
  return Math.min(Math.max(s, 0), len);
}

// --- States and the list -------------------------------------------------------------------------

// Hidden by default: decided (resolved) and closed; open, checking and applied are live
export const noteLive = (n: Pick<Thread, "state">) => n.state === "open" || n.state === "checking" || n.state === "applied";

// The caller wrote the note (the server's mine of the thread)
export const mine = (n: Thread): boolean => n.mine === true;

export interface NoteFilter {
  here: boolean;    // only this sheet (the sheet the pin was put on; an elevation — also its wall)
  open: boolean;    // only live notes
  mine: boolean;    // only mine
}

// The open sheet: its stage and, on an elevation, the wall
export interface SheetPlace { stage: string | null; wall: string | null }

export const onSheet = (n: Note, at: SheetPlace): boolean => n.anchor.sheet === at.stage
  && (!at.wall || ("wall" in n.anchor.at ? n.anchor.at.wall : wallOf(n.anchor.key)) === at.wall);

export function filterNotes(notes: Note[], f: NoteFilter, at: SheetPlace): Note[] {
  return notes.filter((n) => (!f.here || onSheet(n, at)) && (!f.open || noteLive(n)) && (!f.mine || mine(n)));
}

// The list: live first (waiting for you first), then by number
export function noteOrder(notes: Note[]): Note[] {
  const rank = (n: Note) => (!noteLive(n) ? 2 : n.waiting_for_you ? 0 : 1);
  return [...notes].sort((a, b) => rank(a) - rank(b) || a.number - b.number);
}

// --- The redraw ---------------------------------------------------------------------------------

// The redraw of the server (POST and GET /notes/redraw): queued and running — in progress; built,
// insufficient, failed — how it ended (error at the last two); idle — no redraw known and the
// latest model version not built. version — the model version built or being built
export type RedrawRun = "queued" | "running" | "built" | "insufficient" | "failed" | "idle";
export interface RedrawStatus { state: RedrawRun; version: number | null; build: string | null; error: string | null; applied: number }

// Waiting for the redraw started at version since: it is over when the state is neither queued
// nor running and is about that version or a newer one (a server that restarted answers by the
// latest build)
export type RedrawState = "waiting" | "done" | "failed";
export function redrawState(s: RedrawStatus, since: number | null): RedrawState {
  if (s.state === "queued" || s.state === "running") return "waiting";
  if (since !== null && (s.version === null || s.version < since)) return "waiting";
  if (s.state === "built") return "done";
  return s.state === "idle" ? "waiting" : "failed";
}

// --- Requests ------------------------------------------------------------------------------------

async function call<T>(path: string, init?: RequestInit): Promise<T> {
  const r = await fetch(path, init);
  if (!r.ok) {
    let d: unknown = null;
    try { d = ((await r.json()) as { detail?: unknown }).detail; } catch { /* not JSON */ }
    throw new ThreadError(r.status, typeof d === "string" && d ? d : `${r.status}: ${r.statusText}`);
  }
  return (await r.json()) as T;
}

const post = (body?: unknown): RequestInit => ({
  method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify(body ?? {}),
});

export interface NoteList { notes: Note[]; waiting_for_you: number }

// Messages, accept and close of a note are the thread requests (shared/threads.ts)
export interface NotesApi {
  list: (key: string) => Promise<NoteList>;
  create: (key: string, body: NoteBody) => Promise<Note>;
  redraw: (key: string) => Promise<RedrawStatus>;        // POST: start
  redrawStatus: (key: string) => Promise<RedrawStatus>;  // GET: how it goes
}

export const notesApi: NotesApi = {
  list: async (key) => {
    const l = await call<ThreadList>(`${base(key)}/threads?kind=note`);
    return { notes: l.threads.filter(isNote), waiting_for_you: l.waiting_for_you };
  },
  create: (key, body) => call<Note>(`${base(key)}/notes`, post(body)),
  redraw: (key) => call<RedrawStatus>(`${base(key)}/notes/redraw`, post()),
  redrawStatus: (key) => call<RedrawStatus>(`${base(key)}/notes/redraw`),
};

// What a note is pinned on, for the list and the composer: the card title of the drawing, else
// «Точка kitchen_socket_1» / «Стена kitchen.w2»
export function anchorTitle(key: string, cards?: Record<string, { title: string }> | null): string {
  const card = cards?.[key];
  if (card?.title) return card.title;
  const i = key.indexOf(":");
  const kind = key.slice(0, i), id = key.slice(i + 1);
  return kind === "wall" ? i18n.t("notes.wall", { id }) : kind === "point" ? i18n.t("notes.point", { id }) : key;
}
