// Wall elevation in its own canvas: drawn from the elevation data (page key elevations), not
// from sheet primitives: it behaves differently, without the layers and highlighting of the
// combined drawing. The wall is in mm (x from the left corner, view from inside; y from the
// floor), labels in screen px: point numbers as badges in the group colour (like the wiring
// lines), offsets at the bottom, heights on the right.
// Under the cursor: a point, box or panel (store.hover); a click pins it (store.pinned);
// highlighted is the same as the "On the wall" row in the side panel (store.lit).
// Isometry (mode "iso", iso.ts): the wall at 45° and part of the neighbouring one at the
// corner: the same flat wall drawing (badges, dashes, labelled scales) through its plane
// matrix, so labels and dimensions are isometric too; the neighbour is translucent, without
// scales, its cut edge drawn as a wave.
// Hovered and pinned items go on top of everything else (badges and symbols are drawn last).

import { pinAt } from "@/engine/sheet/notes";
import { Pinch } from "@/engine/sheet/pinch";
import { FIT_SHRINK } from "@/shared/consts";
import { wallOf } from "@/shared/notes";
import { notePicking, view } from "@/shared/store";
import type { Elevation, XY } from "@/shared/types";
import { clampStep, Glide, LAST_STEP, PinchSteps, RAIL_PX, WheelSteps, ZOOM_STEPS } from "@/shared/zoom";
import { apply, isoBounds, isoScene } from "./iso";
import { wallMm } from "./notes";
import { ElevationPainter } from "./painter";
import { HEAD, ISO_PAD, MAP, PAD, PAGER, RULER_X, RULER_Y } from "./style";

export type ElevMode = "flat" | "iso";

export { WATER } from "./style";

export class ElevationView extends ElevationPainter {
  private readonly wheel = new WheelSteps();
  private readonly pinchSteps = new PinchSteps();
  private readonly glide = new Glide();
  private fitScale = 1;
  private drag: { x: number; y: number; ox: number; oy: number } | null = null;
  private down: { x: number; y: number } | null = null;
  private readonly cleanup: (() => void)[] = [];
  private readonly pinch = new Pinch();
  // Notes (docs/notes-mode.md): the stage of the elevations sheet (the anchor's sheet)
  private stage: string | null = null;

  constructor(canvas: HTMLCanvasElement, private readonly wrap: HTMLElement,
              data: Elevation, private withMap: boolean, mode: ElevMode = "flat") {
    super(canvas, data);
    this.iso = mode === "iso" ? isoScene(data) : null;
    const resize = new ResizeObserver(() => { this.resize(); this.fit(); });
    resize.observe(wrap);
    this.cleanup.push(() => resize.disconnect());
    let seen: unknown[] = [];
    this.cleanup.push(view.subscribe(() => {
      const s = view.get();
      const now = [s.hover, s.lit, s.pinned, s.themeTick, s.wallLayers, s.notes, s.notesClosed, s.noteMode, s.noteOpen, s.noteDraft];
      if (now.some((v, i) => v !== seen[i])) { seen = now; this.draw(); }
    }));
    this.bind();
  }

  destroy() { for (const f of this.cleanup) f(); }

  // Notes: the stage of the sheet (the anchor's sheet)
  setNotes(stage: string | null) {
    this.stage = stage;
    this.draw();
  }

  setData(data: Elevation, withMap: boolean, mode: ElevMode) {
    this.data = data; this.withMap = withMap;
    this.iso = mode === "iso" ? isoScene(data) : null;
    this.fit();
  }

  private resize() {
    const r = this.wrap.getBoundingClientRect();
    this.w = r.width; this.h = r.height;
    this.dpr = window.devicePixelRatio || 1;
    this.canvas.width = Math.round(r.width * this.dpr);
    this.canvas.height = Math.round(r.height * this.dpr);
  }

  // The whole wall with labels; room for the mini map on the left or at the bottom, whichever makes the elevation larger
  fit() {
    const d = this.data;
    this.glide.stop();
    // Frame in screen mm and label margins in px: a flat view has scales at the bottom and right
    const [X0, Y0, X1, Y1] = this.iso ? isoBounds(this.iso) : [0, 0, d.length, d.top];
    // Isometry: offsets under the floor, heights at the wall edge far from the corner
    const [pl, pr, pt, pb] = !this.iso ? [0, RULER_Y, HEAD, RULER_X]
      : this.iso.corner === "left" ? [ISO_PAD, RULER_Y, ISO_PAD, RULER_X] : [RULER_Y, ISO_PAD, ISO_PAD, RULER_X];
    const W = X1 - X0, H = Y1 - Y0;
    const room = (left: number, bottom: number) =>
      Math.min((this.w - 2 * PAD - RAIL_PX - pl - pr - left) / W, (this.h - 2 * PAD - PAGER - pt - pb - bottom) / H);
    const options: [number, number][] = this.withMap && this.w > 560 ? [[MAP.w, 0], [0, MAP.h]] : [[0, 0]];
    const [left, bottom] = options.reduce((a, b) => (room(...b) > room(...a) ? b : a));
    this.scale = FIT_SHRINK * Math.max(room(left, bottom), 1e-3);
    this.fitScale = this.scale;
    this.step = 0;
    const bw = W * this.scale + pl + pr, bh = H * this.scale + pt + pb;
    this.ox = left + PAD + (this.w - RAIL_PX - left - 2 * PAD - bw) / 2 + pl - X0 * this.scale;
    this.oy = PAD + PAGER + pt + (this.h - PAGER - bottom - 2 * PAD - bh) / 2 + Y1 * this.scale;
    this.draw();
  }

  // Neighbouring zoom step at screen point (x, y); none past the ends
  zoomStep(dir: number, x = this.cx(), y = this.h / 2) { this.zoomTo(this.step + dir, x, y); }

  // Zoom step, smoothly, keeping screen point (x, y) in place
  zoomTo(step: number, x = this.cx(), y = this.h / 2) {
    step = clampStep(step);
    if (step === this.step) return;
    this.step = step;
    this.glide.run({ scale: this.scale, ox: this.ox, oy: this.oy }, this.fitScale * ZOOM_STEPS[step], x, y, (v) => { Object.assign(this, v); this.draw(); });
  }

  private cx = () => (this.w - RAIL_PX) / 2;

  private on<K extends keyof HTMLElementEventMap>(type: K, fn: (ev: HTMLElementEventMap[K]) => void,
                                                  opts?: AddEventListenerOptions) {
    this.canvas.addEventListener(type, fn as EventListener, opts);
    this.cleanup.push(() => this.canvas.removeEventListener(type, fn as EventListener));
  }

  private hitAt(ev: { clientX: number; clientY: number }): string | null {
    const r = this.canvas.getBoundingClientRect();
    const x = ev.clientX - r.left, y = ev.clientY - r.top;
    // On top is what was drawn later (points over boxes)
    for (let k = this.hits.length - 1; k >= 0; k--) {
      const { r: [x0, y0, x1, y1], inv } = this.hits[k];
      const [hx, hy] = inv ? apply(inv, x, y) : [x, y];
      if (hx >= x0 - 3 && hx <= x1 + 3 && hy >= y0 - 3 && hy <= y1 + 3) return this.hits[k].key;
    }
    return null;
  }

  private bind() {
    this.on("wheel", (ev) => {
      ev.preventDefault();
      const r = this.canvas.getBoundingClientRect();
      const dir = this.wheel.push(ev.deltaY, performance.now());
      if (dir) this.zoomStep(dir, ev.clientX - r.left, ev.clientY - r.top);
    }, { passive: false });
    this.on("pointerdown", (ev) => {
      this.canvas.setPointerCapture(ev.pointerId);
      if (this.pinch.down(ev)) { this.drag = null; this.down = null; return; }
      this.drag = { x: ev.clientX, y: ev.clientY, ox: this.ox, oy: this.oy };
      this.down = { x: ev.clientX, y: ev.clientY };
    });
    this.on("pointermove", (ev) => {
      const step = this.pinch.move(ev, this.canvas.getBoundingClientRect());
      if (step) {
        this.ox += step.dx; this.oy += step.dy;
        const dir = this.pinchSteps.push(step.f);
        if (dir) this.zoomStep(dir, step.x, step.y); else this.draw();
        return;
      }
      if (this.drag && !this.pinch.busy && (ev.buttons & 1)) {
        if (Math.hypot(ev.clientX - this.drag.x, ev.clientY - this.drag.y) > 3) this.canvas.classList.add("drag");
        this.ox = this.drag.ox + ev.clientX - this.drag.x;
        this.oy = this.drag.oy + ev.clientY - this.drag.y;
        this.draw();
        return;
      }
      const r = this.canvas.getBoundingClientRect();
      const pin = pinAt(this.pins, ev.clientX - r.left, ev.clientY - r.top, 1);
      // The notes mode picking an anchor: only the wall and its points light up
      const picking = notePicking();
      const key = pin ? null : picking ? this.noteTarget(ev)?.key ?? null : this.hitAt(ev);
      this.canvas.style.cursor = pin || (key && !picking) ? "pointer" : picking ? "crosshair" : "";
      if (key !== view.get().hover) view.set({ hover: key });
    });
    const end = () => { this.drag = null; this.canvas.classList.remove("drag"); };
    // A click without a drag pins the object (the panel row) or unpins it
    this.on("pointerup", (ev) => {
      this.pinch.up(ev);
      const d = this.pinch.used ? null : this.down;
      this.down = null;
      end();
      if (!d || Math.hypot(ev.clientX - d.x, ev.clientY - d.y) > 4) return;
      this.click(ev);
    });
    this.on("pointercancel", (ev) => { this.pinch.up(ev); end(); });
    this.on("pointerleave", () => { if (view.get().hover) view.set({ hover: null }); });
    // Double click zooms one step in at the click point; at the last step, fit the whole wall
    this.on("dblclick", (ev) => {
      const r = this.canvas.getBoundingClientRect();
      if (this.step >= LAST_STEP) this.fit(); else this.zoomStep(1, ev.clientX - r.left, ev.clientY - r.top);
    });
  }

  // A click: a note pin opens its card; the notes mode — the composer panel on the wall or its
  // point; otherwise it pins the object (the panel row) or unpins it. While the composer is open
  // its anchor is locked (store.notePicking): clicks pin objects as out of the mode
  private click(ev: { clientX: number; clientY: number }) {
    const r = this.canvas.getBoundingClientRect();
    const x = ev.clientX - r.left, y = ev.clientY - r.top;
    const pin = pinAt(this.pins, x, y, 1);
    if (pin) { view.set({ noteOpen: pin }); return; }
    if (!notePicking()) { view.set({ pinned: this.hitAt(ev) }); return; }
    const target = this.noteTarget(ev);
    const wall = wallOf(this.data.key);
    if (!target || !wall || !this.stage) { view.set({ noteDraft: null }); return; }
    view.set({ noteDraft: { key: target.key, sheet: this.stage, at: { wall, x: target.at[0], y: target.at[1] }, x, y } });
  }

  // What takes a note pin under the cursor: a point of this wall, else the wall itself (its
  // drawing from floor to ceiling); the neighbour in isometry, boxes, the panel and water do not.
  // at — the click in wall mm
  private noteTarget(ev: { clientX: number; clientY: number }): { key: string; at: XY } | null {
    const r = this.canvas.getBoundingClientRect();
    const x = ev.clientX - r.left, y = ev.clientY - r.top;
    const wall = wallOf(this.data.key);
    if (!wall) return null;
    const [fx, fy] = this.mainInv ? apply(this.mainInv, x, y) : [x, y];
    const at = wallMm(fx, fy, this.ox, this.oy, this.scale);
    for (let k = this.hits.length - 1; k >= 0; k--) {
      const h = this.hits[k];
      if (!h.main || !h.key.startsWith("point:")) continue;
      const [x0, y0, x1, y1] = h.r;
      const [hx, hy] = h.inv ? apply(h.inv, x, y) : [x, y];
      if (hx >= x0 - 3 && hx <= x1 + 3 && hy >= y0 - 3 && hy <= y1 + 3) return { key: h.key, at };
    }
    const d = this.data;
    return at[0] >= 0 && at[0] <= d.length && at[1] >= 0 && at[1] <= d.height ? { key: `wall:${wall}`, at } : null;
  }
}
