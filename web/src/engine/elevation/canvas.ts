// The canvas state of a wall elevation (ElevationView) and its drawing primitives: wall mm to
// screen px, hit areas, text, lines, number badges, cable turns past openings, the dimension
// scales and the wall plane in isometry

import { type Pin } from "@/engine/sheet/notes";
import { palette, screenColor } from "@/shared/palette";
import type { ElevWall, Elevation, XY } from "@/shared/types";
import { type Zoom } from "@/shared/zoom";
import { flatToIso, invert, type Affine, type IsoScene, type Mat } from "./iso";
import { spread, type Rect } from "./layout";
import { BADGE_PX, INK, LABEL_PX, RULER_X, RULER_Y } from "./style";

interface Hit { key: string; r: Rect; inv: Affine | null; main: boolean }  // inv: screen → flat wall view; main: of the elevation wall, not the neighbour

// A cable's turn past an opening, flat view px (ElevationView.turns)
interface Turn {
  cx: number; cy: number; r: number; kx: number; ky: number;
  group: string; label: string | null; ox: number; oy: number;
}

export class ElevationCanvas {
  onZoom: (zoom: Zoom) => void = () => {};
  protected ctx: CanvasRenderingContext2D;
  protected step = 0;  // zoom step (zoom.ts)
  protected w = 1; protected h = 1; protected dpr = 1;
  protected scale = 1; protected ox = 0; protected oy = 0;  // screen = o + mm·scale (y up)
  protected hits: Hit[] = [];
  protected iso: IsoScene | null = null;  // isometry; null means a flat elevation
  protected inv: Affine | null = null;    // while the isometry wall is drawn: screen → its flat view
  protected readonly font: string;
  // Notes: the pins of the last frame; the elevation wall's own drawing — whether it is being
  // painted, its point blocks, screen → flat (docs/notes-mode.md)
  protected pins: Pin[] = [];
  protected draft: Pin | null = null;  // the pin of the open note draft, not clickable
  protected painting = false;
  protected blocks = new Map<string, Rect>();
  protected mainInv: Affine | null = null;
  protected mainT: Affine | null = null;

  constructor(protected readonly canvas: HTMLCanvasElement, protected data: Elevation) {
    this.ctx = canvas.getContext("2d")!;
    this.font = getComputedStyle(document.body).fontFamily || "sans-serif";
  }

  protected sx = (x: number) => this.ox + x * this.scale;
  // Screen x of a chase, cable or fixing: like sx, but a spot inside a frame keeps its place in
  // posts (paintWall sets it per wall)
  protected fx = (x: number) => this.sx(x);
  protected sy = (y: number) => this.oy - y * this.scale;

  protected text(s: string, x: number, y: number, px: number, color: string,
               align: CanvasTextAlign = "left", angle = 0) {
    const { ctx } = this;
    ctx.save();
    ctx.translate(x, y);
    if (angle) ctx.rotate(angle);
    ctx.font = `${px}px ${this.font}`;
    ctx.fillStyle = screenColor(color);
    ctx.textAlign = align; ctx.textBaseline = "middle";
    ctx.fillText(s, 0, 0);
    ctx.restore();
  }

  protected line(x0: number, y0: number, x1: number, y1: number, color: string, width = 1, dash?: number[]) {
    const { ctx } = this;
    ctx.save();
    ctx.strokeStyle = screenColor(color); ctx.lineWidth = width;
    if (dash) ctx.setLineDash(dash);
    ctx.beginPath(); ctx.moveTo(x0, y0); ctx.lineTo(x1, y1); ctx.stroke();
    ctx.restore();
  }

  // Turns past an opening in flat view px, by `${key}@${x}`: arc centre, radius, the lane corner,
  // and per bundle (group) the outer corner and the radius label
  protected turns(cables: NonNullable<ElevWall["cables"]>, lanes: Map<string, number>) {
    const out = new Map<string, Turn>();
    const verticals = new Map(cables.filter((c) => c.x1 === undefined).map((c) => [`${c.key}@${c.x}`, c]));
    const corners = new Map<string, { x: number; y: number; vx: number; vy: number; cs: typeof cables }>();
    for (const c of cables) {
      const v = verticals.get(`${c.key}@${c.x}`);
      if (c.x1 === undefined || c.y1 !== c.y0 || !v) continue;  // a 45° entry is no turn
      const up = v.y1 > c.y0 + 0.5, vx = c.x1 > c.x ? 1 : -1, vy = up ? -1 : 1;  // screen y down
      const id = `${c.x}|${c.y0}|${vx}|${vy}`;
      const g = corners.get(id) ?? { x: c.x, y: c.y0, vx, vy, cs: [] };
      g.cs.push(c); corners.set(id, g);
    }
    for (const [id, { x, y, vx, vy, cs }] of corners) {
      const lane = (c: (typeof cs)[number]) => lanes.get(`${c.key}@${x}`) ?? 0;
      const inner = cs.reduce((a, c) => (lane(c) * vx > lane(a) * vx ? c : a));
      const X = this.fx(x), Y = this.sy(y), ix = X + lane(inner), iy = Y + lane(inner) * vx * vy;
      const reach = Math.min(...cs.map((c) => Math.abs(this.fx(c.x1!) - ix)));
      const rise = Math.min(...cs.map((c) => { const v = verticals.get(`${c.key}@${x}`)!; return Math.abs(this.sy(vy < 0 ? v.y1 : v.y0) - iy); }));
      const r0 = Math.min((inner.r ?? 0) * this.scale, reach, rise);
      const cx = ix + vx * r0, cy = iy + vy * r0;
      const radii = cs.map((c) => c.r).filter((r): r is number => r !== undefined).sort((a, b) => a - b);
      const lo = radii.length ? Math.round(radii[0]) : null, hi = radii.length ? Math.round(radii[radii.length - 1]) : null;
      const label = lo === null ? null : lo === hi ? `R${lo}` : `R${lo}–${hi}`;
      const outer = cs.reduce((a, c) => (lane(c) * vx < lane(a) * vx ? c : a));
      const ot = (lane(inner) - lane(outer)) * vx, ox = X + lane(outer), oy = iy - vy * ot;
      for (const c of cs) {
        const t = (lane(inner) - lane(c)) * vx;
        out.set(`${c.key}@${x}`, { cx, cy, r: r0 + t, kx: X + lane(c), ky: iy - vy * t, group: id, label, ox, oy });
      }
    }
    return out;
  }

  protected hit(key: string, r: Rect) { this.hits.push({ key, r, inv: this.inv, main: this.painting }); }

  protected badge(s: string, [x0, y0, x1, y1]: Rect, color: string, on: boolean) {
    const { ctx } = this;
    ctx.fillStyle = screenColor(color);
    ctx.beginPath(); ctx.roundRect(x0, y0, x1 - x0, y1 - y0, (y1 - y0) / 2); ctx.fill();
    if (on) { ctx.strokeStyle = palette.paper || "#fff"; ctx.lineWidth = 1.5; ctx.stroke(); }
    ctx.font = `600 ${BADGE_PX}px ${this.font}`;
    ctx.fillStyle = "#ffffff";
    ctx.textAlign = "center"; ctx.textBaseline = "middle";
    ctx.fillText(s, (x0 + x1) / 2, (y0 + y1) / 2 + 0.5);
  }

  protected toScreen = ([X, Y]: XY): XY => [this.ox + X * this.scale, this.oy - Y * this.scale];

  // The flat wall drawing on its plane in isometry (and hit tests through the inverse)
  protected onWall(m: Mat, draw: () => void) {
    const { ctx } = this, t = flatToIso(m, this.scale, this.ox, this.oy);
    ctx.save();
    ctx.transform(...t);
    this.inv = invert(t);
    draw();
    this.inv = null;
    ctx.restore();
  }

  // Offsets from the left corner under the floor, vertical, spread out; the occupied band
  protected ordinatesX(d: ElevWall, floor: number, x0: number, x1: number): Rect {
    const xs = new Set<number>([0, d.length]);
    for (const p of d.points) xs.add(Math.round(p.x));
    for (const b of d.boxes) xs.add(Math.round(b.x));
    for (const v of d.water ?? []) xs.add(Math.round(v.x));
    if (d.board) xs.add(Math.round(d.board.x));
    const values = [...xs].sort((a, b) => a - b);
    const wanted = values.map((v) => this.sx(v));
    const places = spread(wanted, LABEL_PX + 3, x0 - LABEL_PX, x1 + LABEL_PX);
    const tick = 5, jog = 8;
    values.forEach((v, k) => {
      this.line(wanted[k], floor, wanted[k], floor + tick, INK, 0.8);
      this.line(wanted[k], floor + tick, places[k], floor + tick + jog, INK, 0.8);
      this.text(`${v}`, places[k], floor + tick + jog + 3, LABEL_PX, INK, "right", -Math.PI / 2);
    });
    return [x0 - LABEL_PX, floor, x1 + LABEL_PX, floor + RULER_X];
  }

  // Heights from the floor on the right (dir 1) or left (-1); the ceiling gets "*" if its height is an assumption
  protected ordinatesY(d: ElevWall, edge: number, floor: number, top: number, dir: 1 | -1): Rect {
    const { height, height_assumed } = this.data;
    const ys = new Set<number>([height]);
    for (const p of d.points) ys.add(Math.round(p.y));
    for (const b of d.boxes) ys.add(Math.round(b.y));
    for (const v of d.water ?? []) ys.add(Math.round(v.y));
    if (d.board) ys.add(Math.round(d.board.y));
    const values = [...ys].sort((a, b) => b - a);  // top to bottom: ascending on screen
    const wanted = values.map((v) => this.sy(v));
    const places = spread(wanted, LABEL_PX + 3, top - LABEL_PX, floor);
    const tick = 5, jog = 8;
    values.forEach((v, k) => {
      this.line(edge, wanted[k], edge + dir * tick, wanted[k], INK, 0.8);
      this.line(edge + dir * tick, wanted[k], edge + dir * (tick + jog), places[k], INK, 0.8);
      const mark = v === height && height_assumed ? "*" : "";
      this.text(`${v}${mark}`, edge + dir * (tick + jog + 3), places[k], LABEL_PX, INK, dir > 0 ? "left" : "right");
    });
    return dir > 0 ? [edge, top - LABEL_PX, edge + RULER_Y, floor + LABEL_PX] : [edge - RULER_Y, top - LABEL_PX, edge, floor + LABEL_PX];
  }
}
