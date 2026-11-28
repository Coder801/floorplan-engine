// Note pins on the drawing of plan sheets (docs/notes-mode.md, «Якорь»): where each pin stands in
// mm of the base sheet, how it is painted and hit. A point's pin stands at the centre of that
// object's primitives on every tab that shows it; a wall's — at the click converted back from
// model mm (a note left on an elevation — at the plan point the server put on the wall face; a
// build without the face — the middle of the wall); a tab without the element has no pin. An
// element the latest build no longer has (anchor.present false: deleted point, renamed wall) — a
// grey pin at the click on the plan.

import { gone as isGone, noteLive, planAt, toSheet, type Note } from "@/shared/notes";
import { palette } from "@/shared/palette";
import type { Audience, Box, XY } from "@/shared/types";

export const PIN_PX = 11;   // pin radius on screen, px
const RING_PX = 3;          // the ring of the open note and of an applied one

export interface Pin {
  id: string;
  number: number;
  at: XY;              // base sheet mm
  audience: Audience;
  gone: boolean;       // the element is no longer on the drawing
  applied: boolean;    // the edit is in the model, waits for the redraw
  live: boolean;       // not resolved and not closed
  slot: number;        // pins on one element side by side: the k-th one shifted to the right
}

interface Drawn { o?: string; l: string; box: Box }

// Bounding box of each object's primitives that pass shown (layers of the tab)
export function objectBoxes(items: readonly Drawn[], shown: (it: Drawn) => boolean, want: (o: string) => boolean): Map<string, Box> {
  const out = new Map<string, Box>();
  for (const it of items) {
    if (!it.o || !want(it.o) || !shown(it)) continue;
    const b = out.get(it.o);
    out.set(it.o, b ? [Math.min(b[0], it.box[0]), Math.min(b[1], it.box[1]), Math.max(b[2], it.box[2]), Math.max(b[3], it.box[3])] : [...it.box]);
  }
  return out;
}

const mid = (b: Box): XY => [(b[0] + b[2]) / 2, (b[1] + b[3]) / 2];

// Pins of the tab. model — of the base sheet (null: a sheet without a plan, no pins); boxes —
// objectBoxes of what the tab shows
export function sheetPins(notes: readonly Note[], model: [number, number, number] | null | undefined,
                          boxes: Map<string, Box>, showClosed: boolean): Pin[] {
  if (!model) return [];
  const out: Pin[] = [];
  const slots = new Map<string, number>();
  for (const n of notes) {
    const live = noteLive(n);
    if (!live && !showClosed) continue;
    const { key, at } = n.anchor;
    const plan = planAt(at);
    const box = boxes.get(key);
    let place: XY | null = null;
    const gone = isGone(n);
    if (gone) place = plan && toSheet(model, plan);
    else if (box) place = key.startsWith("wall:") && plan ? toSheet(model, plan) : mid(box);
    if (!place) continue;
    const spot = gone || key.startsWith("wall:") ? `${n.id}` : key;  // pins of one point share its spot
    const slot = slots.get(spot) ?? 0;
    slots.set(spot, slot + 1);
    out.push({ id: n.id, number: n.number, at: place, audience: n.audience, gone, applied: n.state === "applied", live, slot });
  }
  return out;
}

// Screen offset of a pin's slot, px: side by side to the right, then up
export const slotShift = (slot: number): XY => [slot * PIN_PX * 2.2, -PIN_PX * 0.9 * (slot > 0 ? 1 : 0)];

// Pin centre in the units of the canvas transform (mm, scale px per mm)
export const pinCentre = (p: Pin, scale: number): XY => {
  const [dx, dy] = slotShift(p.slot);
  return [p.at[0] + dx / scale, p.at[1] + dy / scale - PIN_PX * 1.4 / scale];
};

// The pin under (x, y), in the same units; the last painted one is on top
export function pinAt(pins: readonly Pin[], x: number, y: number, scale: number): string | null {
  const r = PIN_PX / scale;
  for (let k = pins.length - 1; k >= 0; k--) {
    const [cx, cy] = pinCentre(pins[k], scale);
    if (Math.hypot(x - cx, y - cy) <= r + 2 / scale) return pins[k].id;
  }
  return null;
}

export const pinColor = (p: Pick<Pin, "audience" | "gone">): string => (p.gone ? palette.noteGone
  : p.audience === "client" ? palette.noteClient : p.audience === "installer" ? palette.noteInstaller : palette.noteStudio);

// A pin: a stem down to the element, a circle with the number; closed ones faint; an applied
// one has a dashed ring (waits for the redraw); the open note — a ring in the highlight colour
export function paintPins(ctx: CanvasRenderingContext2D, pins: readonly Pin[], scale: number, open: string | null, font: string) {
  if (!pins.length) return;
  const r = PIN_PX / scale;
  ctx.save();
  ctx.textAlign = "center"; ctx.textBaseline = "middle";
  for (const p of [...pins].sort((a, b) => Number(a.id === open) - Number(b.id === open))) {
    const [cx, cy] = pinCentre(p, scale);
    const color = pinColor(p);
    ctx.globalAlpha = p.live ? 1 : 0.55;
    ctx.strokeStyle = color; ctx.lineWidth = 1.5 / scale;
    ctx.beginPath(); ctx.moveTo(p.at[0], p.at[1]); ctx.lineTo(cx, cy + r); ctx.stroke();
    ctx.beginPath(); ctx.arc(p.at[0], p.at[1], 2 / scale, 0, 2 * Math.PI); ctx.fillStyle = color; ctx.fill();
    ctx.beginPath(); ctx.arc(cx, cy, r, 0, 2 * Math.PI);
    ctx.fillStyle = color; ctx.fill();
    ctx.lineWidth = 1.5 / scale; ctx.strokeStyle = palette.paper; ctx.stroke();
    if (p.applied) {
      ctx.save();
      ctx.setLineDash([3 / scale, 2 / scale]); ctx.lineWidth = 1.5 / scale; ctx.strokeStyle = color;
      ctx.beginPath(); ctx.arc(cx, cy, r + RING_PX / scale, 0, 2 * Math.PI); ctx.stroke();
      ctx.restore();
    }
    if (p.id === open) {
      ctx.lineWidth = 2.5 / scale; ctx.strokeStyle = palette.hl;
      ctx.beginPath(); ctx.arc(cx, cy, r + RING_PX / scale, 0, 2 * Math.PI); ctx.stroke();
    }
    ctx.fillStyle = palette.noteInk;
    ctx.font = `600 ${(p.number > 99 ? 9 : 11) / scale}px ${font}`;
    ctx.fillText(String(p.number), cx, cy + 0.5 / scale);
  }
  ctx.restore();
}
