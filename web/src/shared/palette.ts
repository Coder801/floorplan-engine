// Theme colours for the canvas and 3D, read from CSS variables once per frame

import { themesFor, type Theme } from "./consts";

export const palette = {
  ink: "none", paper: "#ffffff", tones: "light" as "light" | "dark" | "blueprint", hl: "#e63c00", pin: "#1d5fd0", wallHatch: "none",
  // Sheet ink by layer (sheetColor): cables and their labels, junction boxes, point symbols under
  // the cables of the wiring tab. The theme's, not the .epd's: c stays the print colour
  sheetCable: "#34465a", sheetBox: "#34465a", sheetSymbol: "#8a9099",
  // Note pins by the side of the author, a pin whose element is gone, the number on a pin
  noteStudio: "#6b3fc0", noteClient: "#1f7a4d", noteInstaller: "#b0600a", noteGone: "#9aa3b1", noteInk: "#ffffff",
};

// The "Families" palette (decision 2026-12-21; core drawing/layers.*_INK, electrical/colors.FAMILIES):
// the print colour of a point symbol or a group, as the .epd has it → the same tone lighter for
// the dark theme and for "blueprint" (contrast at least 3:1 on their sheet). The light theme draws
// the print colour itself. A colour not listed (an older build, plumbing) stays as it is
export const FAMILY_TONES: Record<string, [dark: string, blueprint: string]> = {
  "#2f63ad": ["#7ea7e0", "#9cc0f0"],
  "#1f7a72": ["#5fbfb3", "#7fd6c9"],
  "#a06a12": ["#d9a650", "#f0c36e"],
  "#a3478c": ["#d98cc4", "#f0a6da"],
  "#6a52b0": ["#a796e3", "#c0b3f5"],
  "#34465a": ["#b9c0c9", "#dfe8f5"],
  "#b07a1e": ["#d9a650", "#f0c36e"],
  "#8f5f10": ["#c08a3a", "#dcae58"],
  "#a8802a": ["#e8bf73", "#f7d796"],
  "#74501a": ["#b07a3a", "#c99a50"],
  "#a8762e": ["#d0a060", "#e8bb7a"],
  "#24508f": ["#6690cc", "#82abe6"],
  "#4a7fc4": ["#9bbbe8", "#b8d3f6"],
  "#3d6c9e": ["#88a8c8", "#a3bfdc"],
  "#2c5b7a": ["#6fa8c0", "#8ec3d6"],
  "#a8344f": ["#e07e92", "#f29aac"],
  "#86263f": ["#c8687e", "#e0849a"],
  "#c0566c": ["#eba0b0", "#f6b8c4"],
  "#922f5e": ["#d07aa6", "#e396c0"],
  "#3f7f4f": ["#7fc08c", "#9cd8a8"],
  "#58904a": ["#9ccc84", "#b8e09e"],
};

const cssVar = (name: string) => getComputedStyle(document.documentElement).getPropertyValue(name).trim();

export function refreshPalette() {
  palette.ink = cssVar("--ink"); palette.paper = cssVar("--paper"); palette.hl = cssVar("--hl");
  palette.wallHatch = cssVar("--wall-hatch") || "none";
  const tones = cssVar("--sheet-tones");
  palette.tones = tones === "dark" || tones === "blueprint" ? tones : "light";
  palette.pin = cssVar("--pin") || palette.pin;
  palette.sheetCable = cssVar("--sheet-cable") || palette.sheetCable;
  palette.sheetBox = cssVar("--sheet-box") || palette.sheetBox;
  palette.sheetSymbol = cssVar("--sheet-symbol") || palette.sheetSymbol;
  palette.noteStudio = cssVar("--note-studio") || palette.noteStudio;
  palette.noteClient = cssVar("--note-client") || palette.noteClient;
  palette.noteInstaller = cssVar("--note-installer") || palette.noteInstaller;
  palette.noteGone = cssVar("--note-gone") || palette.noteGone;
  palette.noteInk = cssVar("--note-ink") || palette.noteInk;
}

export const isDark = () => !!palette.ink && palette.ink !== "none";

// Screen colour: in the dark theme black and dark grey become light "ink", white becomes paper
export function screenColor(c: string): string {
  const tone = palette.tones !== "light" && c ? FAMILY_TONES[c.slice(0, 7).toLowerCase()] : undefined;
  if (tone) return tone[palette.tones === "dark" ? 0 : 1] + (c.length === 9 ? c.slice(7) : "");
  const ink = palette.ink;
  if (!ink || ink === "none" || !c) return c;
  const r = parseInt(c.slice(1, 3), 16);
  const grey = isGrey(c);
  const alpha = c.length === 9 && /^#[0-9a-f]{6}$/i.test(ink) ? c.slice(7) : "";  // #rrggbbaa from the sheet
  if (grey && r < 128) return ink + alpha;
  if (grey && r > 230) return palette.paper;
  return c;
}

// Screen colour of a sheet primitive: as screenColor, but the coloured lines of the wall layer (the
// hatch, drawing/walls.py) take the theme's wall hatch colour (--wall-hatch; none — the sheet's own)
export function screenItemColor(it: { c: string; l: string; k: string }): string {
  const hatch = palette.wallHatch;
  if (it.l === "A-WALL" && it.k === "s" && hatch && hatch !== "none" && !isGrey(it.c)) return hatch;
  return screenColor(it.c);
}

// Screen colour of a sheet primitive by its layer (decision 2026-12-10, "Graphite"): the colour of
// a cable, a box and a symbol on the wiring tab is the theme's token, whatever the .epd says (its
// c is the print colour: PNG and PDF are drawn from the same .epd without a theme). Width and
// dash stay the sheet's. A white fill is a backdrop (the frame under a label, the inside of a
// box) and stays paper; a layer without a token falls back to the sheet colour (screenItemColor).
// stage is the tab the drawing is shown on: the point layers come from the electrical sheet,
// and under the cables of the wiring tab they step back to the muted ink. colored: the wiring
// lines are coloured by group (store.cableColors), so the points keep their own colours there too
export function sheetColor(it: { c: string; l: string; k: string }, stage?: string, colored = false): string {
  const token = sheetToken(it.l, stage, colored);
  if (!token || (it.k === "f" && /^#ffffff/i.test(it.c))) return screenItemColor(it);
  return token;
}

const CABLE_LAYER = /^W-CABLE(-|$)/;

// Layers of the wiring lines that may be coloured by group (store.cableColors): cables with
// their length labels and junction boxes
export const isGroupInkLayer = (l: string): boolean => CABLE_LAYER.test(l) || l === "W-BOX";
// Layers of point symbols on the plan (drawing/layers.py): socket, switch, light, LED, data, panel
const SYMBOL_LAYERS = new Set(["E-SOCKET", "E-SWITCH", "E-LIGHT", "E-LED", "E-DATA", "E-BOARD"]);

function sheetToken(l: string, stage?: string, colored = false): string | null {
  // W-TEXT: box captions, rises at the panel and the cable samples of the legend
  if (CABLE_LAYER.test(l) || l === "W-TEXT") return palette.sheetCable;
  if (l === "W-BOX") return palette.sheetBox;
  // The rough-in sheet: fixing marks, row labels and coordinates are in the cable ink (WIRE_INK), the axes grey
  if (l === "R-FIX" || l === "R-MARK" || l === "R-COORD") return palette.sheetCable;
  if (stage === "wiring" && !colored && SYMBOL_LAYERS.has(l)) return palette.sheetSymbol;
  return null;
}

function isGrey(c: string): boolean {
  const n = parseInt(c.slice(1, 7), 16), r = n >> 16, g = (n >> 8) & 255, b = n & 255;
  return Math.max(r, g, b) - Math.min(r, g, b) < 24;
}

// Per-viewer conveniences (theme, tab): storage may be unavailable
export function remembered(key: string): string | null {
  try { return localStorage.getItem(key); } catch { return null; }
}
export function remember(key: string, value: string) {
  try { localStorage.setItem(key, value); } catch { /* not remembered */ }
}
export function forget(key: string) {
  try { localStorage.removeItem(key); } catch { /* nothing to forget */ }
}

export function savedTheme(): Theme {
  const t = remembered("theme");
  // "Auto" by default, as in the system; an admin theme is kept here, useTheme checks who may use it
  return (themesFor(true) as string[]).includes(t || "") ? (t as Theme) : "system";
}

export function applyTheme(theme: Theme) {
  if (theme === "system") delete document.documentElement.dataset.theme;
  else document.documentElement.dataset.theme = theme;
}
