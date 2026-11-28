// Sizes and colours of the wall elevation canvas (ElevationView): px on screen, mm on the wall

import type { PipeKind } from "@/shared/types";

export const PAD = 20;            // px around the elevation
export const RULER_X = 64;        // px below the floor: offsets
export const RULER_Y = 58;        // px on the right: heights
export const HEAD = 8;            // px above the ceiling
export const PAGER = 52;          // px on top: wall pager (Viewer) above the elevation
export const MAP = { w: 264, h: 250 };  // mini map at the bottom left (WallMap, 240 px plus margins): room for it
export const LABEL_PX = 11;       // dimension labels
export const BADGE_PX = 12;       // point number
export const SYMBOL_MM = 34;      // Ø68 flush box radius
export const PITCH_MM = 71;       // post step in a frame
export const FIXING_MM = 40;      // half the fixing stroke across a cable drop
export const CABLE_PITCH_MM = 15;  // cables of one drop side by side, wall mm
export const CABLE_OUT = 8;       // px: a cable from the ceiling or floor goes on past the wall edge
export const CABLE_W = 0.6;       // px: cable line width
export const FIXING_ALPHA = 0.5;  // fixings are half transparent: the cables show through them
export const CABLE_ROOM = 3;      // px either side of a cable that labels keep off
export const LEADER = "#9a9288";   // dashed leader from a moved label to its anchor
export const MIN_R = 5;           // px: symbol no smaller than this
export const ISO_PAD = 28;        // px around the isometry: number badges
export const SIDE_ALPHA = 0.45;   // neighbouring wall in isometry is translucent
export const SWITCHES = new Set(["switch", "pass_switch"]);
export const LOW = new Set(["data", "tv"]);

export const INK = "#29251f", GREY = "#9a9288", LIGHT = "#d9d3c8", BACK = "#b0a99d";
export const GLASS = "#a9d3f2";
export const CHASE = "#e4ded3", CHASE_LOW = "#cfe3f3", BOX = "#b3261e", LOW_INK = "#1f6fb2";
// Plumbing: network colours, as on the "Plumbing" sheet (drawing/plumbing.COLORS)
export const WATER: Record<PipeKind, string> = { cold: "#1f77b4", hot: "#d62728", sewer: "#8c564b" };
