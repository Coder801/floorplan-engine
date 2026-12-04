// Theme colours for the canvas and 3D, read from CSS variables once per frame

import { themesFor, type Theme } from "./consts";

export const palette = {
  ink: "none", paper: "#ffffff", hl: "#e63c00", pin: "#1d5fd0", wallHatch: "none",
  // Note pins by the side of the author, a pin whose element is gone, the number on a pin
  noteStudio: "#6b3fc0", noteClient: "#1f7a4d", noteInstaller: "#b0600a", noteGone: "#9aa3b1", noteInk: "#ffffff",
};

const cssVar = (name: string) => getComputedStyle(document.documentElement).getPropertyValue(name).trim();

export function refreshPalette() {
  palette.ink = cssVar("--ink"); palette.paper = cssVar("--paper"); palette.hl = cssVar("--hl");
  palette.wallHatch = cssVar("--wall-hatch") || "none";
  palette.pin = cssVar("--pin") || palette.pin;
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

export function savedTheme(): Theme {
  const t = remembered("theme");
  // "Auto" by default, as in the system; an admin theme is kept here, useTheme checks who may use it
  return (themesFor(true) as string[]).includes(t || "") ? (t as Theme) : "system";
}

export function applyTheme(theme: Theme) {
  if (theme === "system") delete document.documentElement.dataset.theme;
  else document.documentElement.dataset.theme = theme;
}
