// Theme colours for the canvas and 3D, read from CSS variables once per frame

import { themesFor, type Theme } from "./consts";

export const palette = {
  ink: "none", paper: "#ffffff", hl: "#e63c00", pin: "#1d5fd0", wallHatch: "none",
  // Sheet ink by layer (sheetColor): cables and their labels, junction boxes, point symbols under
  // the cables of the wiring tab. The theme's, not the .epd's: c stays the print colour
  sheetCable: "#34465a", sheetBox: "#34465a", sheetSymbol: "#8a9099",
  // Note pins by the side of the author, a pin whose element is gone, the number on a pin
  noteStudio: "#6b3fc0", noteClient: "#1f7a4d", noteInstaller: "#b0600a", noteGone: "#9aa3b1", noteInk: "#ffffff",
};

const cssVar = (name: string) => getComputedStyle(document.documentElement).getPropertyValue(name).trim();

export function refreshPalette() {
  palette.ink = cssVar("--ink"); palette.paper = cssVar("--paper"); palette.hl = cssVar("--hl");
  palette.wallHatch = cssVar("--wall-hatch") || "none";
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
// and under the cables of the wiring tab they step back to the muted ink
export function sheetColor(it: { c: string; l: string; k: string }, stage?: string): string {
  const token = sheetToken(it.l, stage);
  if (!token || (it.k === "f" && /^#ffffff/i.test(it.c))) return screenItemColor(it);
  return token;
}

const CABLE_LAYER = /^W-CABLE(-|$)/;
// Layers of point symbols on the plan (drawing/layers.py): socket, switch, light, LED, data, panel
const SYMBOL_LAYERS = new Set(["E-SOCKET", "E-SWITCH", "E-LIGHT", "E-LED", "E-DATA", "E-BOARD"]);

function sheetToken(l: string, stage?: string): string | null {
  // W-TEXT: box captions, rises at the panel and the cable samples of the legend
  if (CABLE_LAYER.test(l) || l === "W-TEXT") return palette.sheetCable;
  if (l === "W-BOX") return palette.sheetBox;
  // The rough-in sheet: fixing marks, row labels and coordinates are in the cable ink (WIRE_INK), the axes grey
  if (l === "R-FIX" || l === "R-MARK" || l === "R-COORD") return palette.sheetCable;
  if (stage === "wiring" && SYMBOL_LAYERS.has(l)) return palette.sheetSymbol;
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
