// Shared sheet view state: hover, selection, hint, layers, modes.
// The sheet (canvas, outside React), 3D and the side panel all read it, so it is not React
// state but a small store with subscriptions (useView).

import { useSyncExternalStore } from "react";
import type { WallMode } from "./consts";
import type { Note, NoteDraft } from "./notes";
import { remember, remembered } from "./palette";

const CABLE_COLORS_KEY = "cableColors";

export interface Tip {
  key: string;
  x: number;  // px from the top-left corner of the drawing area
  y: number;
}

// Several objects under the cursor (lines side by side or on top of each other: a stack on a pad,
// a bundle of lanes): the chooser lists them, closest first (widgets/PickList). held — opened by a
// click or a tap: it stays where it is until a row, Esc or a click outside closes it
export interface Choosing {
  keys: string[];
  x: number;  // px from the top-left corner of the drawing area
  y: number;
  held: boolean;
}

// What to show: null means everything. Groups count in 3D and on the wiring sheet, the room in 3D
export interface Filter3D {
  groups: Set<string> | null;
  room: string | null;
}

export const shown3d = (f: Filter3D, group: string | null | undefined, room: string | null | undefined) =>
  (!f.groups || !group || f.groups.has(group)) && (!f.room || room === f.room);

// The groups shown after the eye of group g is pressed; all shown again means no filter. all is
// every group of the page, also those with no table row
export function toggledGroups(shown: Set<string> | null, all: string[], g: string): Set<string> | null {
  const on = new Set(shown ?? all);
  if (on.has(g)) on.delete(g); else on.add(g);
  return all.every((k) => on.has(k)) ? null : on;
}

// Elevation layers: electrical (points, boxes, panel, chases, neighbour outlets) and water
export interface WallLayers { electrical: boolean; water: boolean }

// What the electrical sheet shows: sockets, low voltage or lighting, each with its lines
// (engine/sheet/views.ts)
export type ElectricalView = "sockets" | "low" | "light";

export interface ViewState {
  hover: string | null;             // object under the cursor (sheet or 3D)
  lit: Set<string> | null;          // objects of the table row under the cursor
  selected: Set<string> | null;     // the whole selected line
  neighbors: Set<string> | null;    // the rest of the same QF group
  tip: Tip | null;                  // hint at the cursor
  pinned: string | null;            // pinned hint (on click), at the object
  pick: Choosing | null;            // chooser of the objects under the cursor (instead of the hint)
  hidden: Set<string>;              // the sheet's own layers switched off, shared by all sheets
  extra: Set<string>;               // layers switched on from other sheets of the drawing (sheet/drawing.ts)
  show3d: boolean;                  // the wiring sheet in 3D
  wallMode: WallMode;
  filter3d: Filter3D;               // only these QF groups (3D, wiring sheet) and the room (3D)
  themeTick: number;                // the theme changed: recolour
  // Open this sheet right at the object (from an elevation, from a question); around: SheetView.reveal
  goto: { key: string; stage: string; around?: number } | null;
  electricalView: ElectricalView;   // what the electrical sheet shows (engine/sheet/views.ts)
  cableColors: boolean;             // wiring lines in their group colours, not the one theme ink (remembered)
  cables: boolean;                  // full wiring layers (off in the simple interface mode, shared/mode.ts: no lines on the point views, no labels on wiring)
  wallLayers: WallLayers;           // what is visible on the elevation (the eye in the "On the wall" table)
  // Notes on sheets (shared/notes.ts; the database viewer only): the project's notes for the pins,
  // the notes mode (a click puts a pin), closed and resolved pins shown, the note whose card is
  // open, the draft of the composer panel (its anchor is locked while the panel is open), a note
  // to bring into view (from the list)
  notes: Note[];
  noteMode: boolean;
  notesClosed: boolean;
  noteOpen: string | null;
  noteDraft: NoteDraft | null;
  noteGoto: string | null;
}

type Listener = () => void;

let state: ViewState = {
  hover: null, lit: null, selected: null, neighbors: null, tip: null, pinned: null, pick: null,
  hidden: new Set(), extra: new Set(), show3d: false, wallMode: "cut",
  filter3d: { groups: null, room: null }, themeTick: 0, goto: null, electricalView: "sockets", cables: true,
  cableColors: remembered(CABLE_COLORS_KEY) === "color",
  wallLayers: { electrical: true, water: true },
  notes: [], noteMode: false, notesClosed: false, noteOpen: null, noteDraft: null, noteGoto: null,
};
const listeners = new Set<Listener>();

export const view = {
  get: () => state,
  set(patch: Partial<ViewState>) {
    state = { ...state, ...patch };
    for (const l of listeners) l();
  },
  subscribe(l: Listener) {
    listeners.add(l);
    return () => { listeners.delete(l); };
  },
};

export function useView<T>(pick: (s: ViewState) => T): T {
  return useSyncExternalStore(view.subscribe, () => pick(state));
}

// A new sheet: no selection or hint, not in 3D.
// keep3d means another tab of the same drawing: 3D and its filter stay, the layers change.
// The note draft stays: its panel is closed only by «Отмена», «Закрыть» or Esc (NoteComposer)
export function resetSelection(keep3d = false) {
  view.set({
    hover: null, lit: null, selected: null, neighbors: null, tip: null, pinned: null, pick: null,
    ...(keep3d ? {} : { show3d: false, filter3d: { groups: null, room: null } }),
  });
}

// Wiring lines coloured by group or in the one theme ink (SheetStage): the viewer remembers it
export function setCableColors(on: boolean) {
  remember(CABLE_COLORS_KEY, on ? "color" : "mono");
  view.set({ cableColors: on });
}

// The notes mode on or off (widgets/NoteMode): a pinned hint and the selection go, they do not belong to it
export function setNoteMode(on: boolean) {
  view.set({ noteMode: on, noteDraft: null, pinned: null, selected: null, neighbors: null, tip: null, pick: null, hover: null });
}

// A click on the drawing picks the anchor of a new note: the notes mode is on and no draft is
// open. With the composer panel open the anchor is locked: clicks select and show cards as out of
// the mode (engine/sheet/SheetView, engine/elevation/ElevationView)
export const notePicking = (s: Pick<ViewState, "noteMode" | "noteDraft"> = state): boolean => s.noteMode && !s.noteDraft;

// The composer panel closed (sent, «Отмена», «Закрыть», Esc): the anchor is free again; in the
// notes mode what was selected while writing goes, the next click picks a new element
export function closeNoteDraft() {
  if (!state.noteDraft) return;
  view.set(state.noteMode ? { noteDraft: null, pinned: null, selected: null, neighbors: null, tip: null } : { noteDraft: null });
}
