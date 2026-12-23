// Drawing in canvas: zoom, pan, hints and line selection. Routes are not edited here: the
// build computes them.
// Drawing happens outside React (thousands of primitives, every frame); the sheet talks to the
// rest of the interface through shared state (store.ts): hover, selection, hint, layers.
// Sheets with a plan share one drawing (sheet/drawing.ts): switching the tab calls setPage
// without a new canvas, giving the other sheet's layers and hints at the same zoom and pan.

import { FIT_SHRINK, FOCUS_MS, STACK_HOLD_MS, TIP_GAP, VIEW_PAD } from "@/shared/consts";
import { anchorKey, roundMm, toModel } from "@/shared/notes";
import { inRings, PageIndex } from "@/shared/page";
import { notePicking, view } from "@/shared/store";
import type { Page } from "@/shared/types";
import { clampStep, Glide, LAST_STEP, PinchSteps, RAIL_PX, stepBelow, WheelSteps, ZOOM_STEPS } from "@/shared/zoom";
import { freeArea, place, type Corner } from "./fit";
import { shiftOf, type Drawing } from "./drawing";
import { candidates, HIT_TIERS_PX, isRoute, type Hit } from "./hits";
import { inBox } from "./paint";
import { pinAt } from "./notes";
import { Pinch } from "./pinch";
import { inPlace, isSymbol, nearestMember } from "./stacks";
import { onView, SheetCanvas } from "./canvas";

const STROKE_STEPS = 10;  // halvings of the distance from the pointer to a line (strokeDistance)
const TIP_WIDTH = 320;  // pinned hint (max-width in CSS): room on the right when they overlap

interface Drag {
  x: number; y: number;    // pointer at the start of the drag
  ox: number; oy: number;  // pan at the start of the drag
  moved: boolean;
}

export class SheetView extends SheetCanvas {
  private readonly wheel = new WheelSteps();
  private readonly pinchSteps = new PinchSteps();
  private readonly glide = new Glide();
  private fitScale = 1;
  private drag: Drag | null = null;
  private readonly pinch = new Pinch();
  private fitted = true;  // the view is "whole drawing": refit on resize, otherwise keep it
  private legend: Corner | null = null;  // the legend badge over the canvas: fitting keeps clear of it (fit.ts)
  private readonly cleanup: (() => void)[] = [];

  constructor(canvas: HTMLCanvasElement, private readonly wrap: HTMLElement,
              drawing: Drawing, page: Page, index: PageIndex) {
    super(canvas, drawing, page, index);
    // New size (window, phone rotation, bottom panel): a fitted drawing is fitted again, a
    // zoomed one stays as it is
    const resize = new ResizeObserver(() => { this.layout(); if (this.fitted) this.fit(); else this.draw(); });
    resize.observe(wrap);
    this.cleanup.push(() => resize.disconnect());
    // Redraw only when something visible on the sheet changes (the hint at the cursor does not count)
    let seen: unknown[] = [];
    this.cleanup.push(view.subscribe(() => {
      const s = view.get();
      const now = [s.hover, s.lit, s.selected, s.neighbors, s.hidden, s.extra, s.show3d, s.themeTick, s.filter3d, s.electricalView, s.cableColors, s.pinned,
                   s.notes, s.notesClosed, s.noteMode, s.noteOpen, s.noteDraft];
      if (now.some((v, i) => v !== seen[i])) { seen = now; this.applyView(); this.draw(); }
    }));
    this.bind();
  }

  // The note pin is on this tab
  hasPin(id: string) { return this.pins.some((p) => p.id === id); }

  // From the notes list: bring the pin into view, a share of the drawing round it
  showNote(id: string, around = 0.25) {
    const p = this.pins.find((q) => q.id === id);
    if (!p) return;
    const [x, y] = p.at;
    this.showBox([x, y, x, y], around);
  }

  destroy() {
    for (const f of this.cleanup) f();
    cancelAnimationFrame(this.frame); cancelAnimationFrame(this.fadeFrame); cancelAnimationFrame(this.openFrame);
    clearTimeout(this.releaseAt);
  }

  private layout() {
    const r = this.wrap.getBoundingClientRect();
    this.w = r.width; this.h = r.height;
    this.dpr = window.devicePixelRatio || 1;
    this.canvas.width = Math.round(r.width * this.dpr);
    this.canvas.height = Math.round(r.height * this.dpr);
  }

  fit() {
    this.glide.stop();
    const box = this.drawing.view;
    const { scale, ox, oy } = place(box, freeArea(box, this.w, this.h, RAIL_PX, this.legend, VIEW_PAD), VIEW_PAD, FIT_SHRINK);
    this.scale = scale; this.ox = ox; this.oy = oy;
    this.fitScale = this.scale;
    this.step = 0;
    this.fitted = true;
    this.draw();
  }

  // The legend was shown, folded, unfolded or hidden: a fitted drawing is fitted again around it,
  // a zoomed one stays where the user put it
  setLegend(legend: Corner | null) {
    const was = this.legend;
    if (was?.right === legend?.right && was?.bottom === legend?.bottom) return;
    this.legend = legend;
    if (this.fitted && this.w > 1) this.fit();
  }

  // Neighbouring zoom step at screen point (x, y); none past the ends
  zoomStep(dir: number, x = (this.w - RAIL_PX) / 2, y = this.h / 2) { this.zoomTo(this.step + dir, x, y); }

  // Double click: one step in towards screen point (x, y); if there is no step left, fit the whole
  // drawing
  zoomIn({ x, y }: { x: number; y: number }) {
    if (this.step >= LAST_STEP) this.fit(); else this.zoomStep(1, x, y);
  }

  // Zoom step, smoothly, keeping screen point (x, y) in place
  zoomTo(step: number, x = (this.w - RAIL_PX) / 2, y = this.h / 2) {
    step = clampStep(step);
    if (step === this.step) return;
    cancelAnimationFrame(this.frame);
    this.step = step;
    this.glide.run({ scale: this.scale, ox: this.ox, oy: this.oy }, this.fitScale * ZOOM_STEPS[step], x, y, (v) => { Object.assign(this, v); this.draw(); });
    this.fitted = false;
    this.draw();
  }

  // Select a line and pin the hint; focus also brings the view to it (double click)
  select(o: string | null, focus = false) {
    if (!o) { this.clearSelection(); return; }
    // A line on a ceiling view (lane:) is pinned: it lights up, the other lanes and the scale
    // values not measuring it are dimmed (laneFocus); hiding is the group eyes of the side panel
    // A box on a view (vbox:) is pinned the same way: it lights up, its hint shows the box scheme
    if (onView(o)) {
      view.set({ selected: null, neighbors: null, pinned: view.get().pinned === o ? null : o, tip: null, pick: null });
      return;
    }
    const chain = this.index.chainOf(o);
    view.set({ selected: chain, neighbors: this.index.neighborsOf(chain), pinned: o, tip: null, pick: null });
    if (focus) this.showKeys(chain);
  }

  // Open the sheet right on an object (coming from an elevation): fit, select the line and focus on it.
  // also — more objects (an assistant's answer about several): their lines join the selection, the
  // hint stays at the first, all come into view
  reveal(o: string, around = 0, also: string[] = []) {
    this.layout(); this.fit();
    if (!this.index.interactive(o)) return;
    this.select(o);
    const keys = new Set(this.index.chainOf(o));
    const more = onView(o) ? [] : also.filter((k) => k !== o && this.index.interactive(k) && !onView(k));
    for (const k of more) for (const c of this.index.chainOf(k)) keys.add(c);
    if (more.length) view.set({ selected: keys, neighbors: this.index.neighborsOf(keys) });
    this.showKeys(keys, around);
  }

  clearSelection() {
    view.set({ selected: null, neighbors: null, pinned: null, pick: null });
  }

  // Fit objects into the free part of the screen (left of the hint), smoothly; never zoom in
  // past the last zoom step (zoom.ts). around: the share of the drawing to keep in view, so a
  // single point is seen in its room
  private showKeys(keys: Set<string>, around = 0) {
    let x0 = Infinity, y0 = Infinity, x1 = -Infinity, y1 = -Infinity;
    for (const it of this.items) {
      if (!it.o || !keys.has(it.o)) continue;
      x0 = Math.min(x0, it.box[0]); y0 = Math.min(y0, it.box[1]);
      x1 = Math.max(x1, it.box[2]); y1 = Math.max(y1, it.box[3]);
    }
    if (!isFinite(x0)) return;
    this.showBox([x0, y0, x1, y1], around);
  }

  private showBox([x0, y0, x1, y1]: [number, number, number, number], around = 0) {
    const right = TIP_WIDTH + 2 * TIP_GAP;  // taken by the hint on the right
    const [vx0, vy0, vx1, vy1] = this.drawing.view;
    const grow = Math.max(0, Math.max(around * (vx1 - vx0) - (x1 - x0), around * (vy1 - vy0) - (y1 - y0)) / 2);
    x0 -= grow; y0 -= grow; x1 += grow; y1 += grow;
    // Beside or below the legend if it would cover the objects
    const free = freeArea([x0, y0, x1, y1], this.w, this.h, right, this.legend, VIEW_PAD);
    const aw = Math.max(free.w - 2 * VIEW_PAD, 80), ah = Math.max(free.h - 2 * VIEW_PAD, 80);
    const bw = Math.max(x1 - x0, 1), bh = Math.max(y1 - y0, 1);
    // The largest zoom step at which the objects are fully visible
    this.step = stepBelow(Math.min(aw / bw, ah / bh) / this.fitScale);
    const scale = this.fitScale * ZOOM_STEPS[this.step];
    this.animate(scale, free.x + VIEW_PAD + (aw - bw * scale) / 2 - x0 * scale, free.y + VIEW_PAD + (ah - bh * scale) / 2 - y0 * scale);
  }

  private animate(scale: number, ox: number, oy: number) {
    this.glide.stop();
    const from = { scale: this.scale, ox: this.ox, oy: this.oy }, t0 = performance.now();
    this.fitted = false;
    const step = (now: number) => {
      const t = Math.min((now - t0) / FOCUS_MS, 1), e = 1 - (1 - t) ** 3;
      this.scale = from.scale * (scale / from.scale) ** e;  // zoom on a log scale
      this.ox = from.ox + (ox - from.ox) * e;
      this.oy = from.oy + (oy - from.oy) * e;
      this.draw();
      if (t < 1) this.frame = requestAnimationFrame(step);
    };
    cancelAnimationFrame(this.frame);
    this.frame = requestAnimationFrame(step);
  }

  private toSheet(ev: MouseEvent) {
    const r = this.canvas.getBoundingClientRect();
    const x = ev.clientX - r.left, y = ev.clientY - r.top;
    return { x, y, mx: (x - this.ox) / this.scale, my: (y - this.oy) / this.scale };
  }

  private on<K extends keyof HTMLElementEventMap>(type: K, fn: (ev: HTMLElementEventMap[K]) => void,
                                                  opts?: AddEventListenerOptions) {
    this.canvas.addEventListener(type, fn, opts);
    this.cleanup.push(() => this.canvas.removeEventListener(type, fn));
  }

  private bind() {
    const c = this.canvas;
    this.on("wheel", (ev) => {
      ev.preventDefault();
      if (view.get().pick?.held) view.set({ pick: null, hover: null });  // the drawing moves from under a held chooser
      const { x, y } = this.toSheet(ev);
      const dir = this.wheel.push(ev.deltaY, performance.now());
      if (dir) this.zoomStep(dir, x, y);
    }, { passive: false });
    this.on("pointerdown", (ev) => {
      // A second finger means a pinch: dragging with the first finger is cancelled
      if (this.pinch.down(ev)) {
        c.setPointerCapture(ev.pointerId);
        this.stop();
        return;
      }
      this.drag = { x: ev.clientX, y: ev.clientY, ox: this.ox, oy: this.oy, moved: false };
      c.setPointerCapture(ev.pointerId); c.classList.add("drag");
    });
    this.on("pointermove", (ev) => {
      const step = this.pinch.move(ev, c.getBoundingClientRect());
      if (step) {
        this.ox += step.dx; this.oy += step.dy;
        this.fitted = false;
        const dir = this.pinchSteps.push(step.f);
        if (dir) this.zoomStep(dir, step.x, step.y); else this.draw();
        return;
      }
      if (this.pinch.busy) return;
      const drag = this.drag;
      if (drag) {
        if (Math.abs(ev.clientX - drag.x) + Math.abs(ev.clientY - drag.y) > 4) drag.moved = true;
        if (!drag.moved) return;
        this.ox = drag.ox + ev.clientX - drag.x; this.oy = drag.oy + ev.clientY - drag.y;
        this.fitted = false;
        this.draw();
        return;
      }
      this.pick(ev);
    });
    // A click without a drag selects a line and pins the hint; elsewhere it clears the selection
    this.on("pointerup", (ev) => {
      this.pinch.up(ev);
      if (this.pinch.used) { this.stop(); return; }  // end of a pinch is not a click
      const click = this.drag && !this.drag.moved;
      this.stop();
      if (click) this.click(ev);
    });
    // A pinned hint stays when the canvas loses focus (a click in the side panel, on zoom or
    // layers): it is closed by ×, Esc, a click on empty space or a sheet switch
    // (an open note draft takes Esc itself: NoteComposer)
    this.on("keydown", (ev) => {
      if (ev.key !== "Escape" || view.get().noteDraft) return;
      this.clearSelection();
    });
    this.on("pointercancel", (ev) => { this.pinch.up(ev); this.stop(); });
    this.on("pointerleave", () => {
      this.hold(null, null);
      if (!view.get().pick?.held) this.setHover(null);  // a held chooser keeps its row lit
    });
    // Double click zooms one step in at the click point; at the last step, the whole drawing
    this.on("dblclick", (ev) => this.zoomIn(this.toSheet(ev)));
  }

  private stop() {
    this.drag = null;
    this.canvas.classList.remove("drag");
  }

  // A click: a note pin opens its card (in and out of the notes mode); in the mode a point or a
  // wall opens the composer panel, anything else does nothing; out of it — the selection. While
  // the composer is open its anchor is locked (store.notePicking): clicks select as out of the
  // mode and do not touch the draft
  private click(ev: MouseEvent) {
    const { x, y, mx, my } = this.toSheet(ev);
    const pin = pinAt(this.pins, mx, my, this.scale);
    if (pin) { view.set({ noteOpen: pin }); return; }
    if (!notePicking()) {
      // Several lines under the pointer: the chooser stays at the click, a row pins its line
      const keys = this.objectsAt(ev);
      const o = this.memberNear(ev, keys[0] ?? null);
      if (o === keys[0] && keys.length > 1) {
        view.set({ selected: null, neighbors: null, pinned: null, tip: null, hover: keys[0], pick: { keys, x, y, held: true } });
        return;
      }
      this.select(o);
      return;
    }
    const key = this.memberNear(ev, this.noteTarget(ev));
    const model = this.drawing.base.model;
    if (!key || !model || !this.page.stage) { view.set({ noteDraft: null }); return; }
    view.set({ noteDraft: { key, sheet: this.page.stage, at: { plan: roundMm(toModel(model, [mx, my])) }, x, y } });
  }

  // What takes a note pin under the cursor (notes mode): only points and walls (shared/notes.ts,
  // anchorKey) — cables, boxes, devices, the panel and openings do not react. Walls are found by
  // their area too (the plan page's areas): hatching alone is hard to hit
  private noteTarget(ev: MouseEvent): string | null {
    const { x, y, mx, my } = this.toSheet(ev);
    const tol = 4 / this.scale;
    const { ctx } = this;
    const k = this.dpr * this.scale;
    ctx.setTransform(k, 0, 0, k, this.dpr * this.ox, this.dpr * this.oy);
    let best: { o: string; area: number } | null = null;
    for (const it of this.items) {
      const key = anchorKey(it.o);
      const [dx, dy] = this.offsetOf(key);  // a symbol of an open place: where it stands now
      if (key !== it.o || !this.shown(it.l) || !this.inView(it) || !inBox(it.box, mx - dx, my - dy, tol)) continue;
      if (this.hiddenIn(key)) continue;
      const area = (it.box[2] - it.box[0] + tol) * (it.box[3] - it.box[1] + tol);
      if (best && area >= best.area) continue;
      ctx.lineWidth = 2 * tol;
      const px = x * this.dpr - dx * k, py = y * this.dpr - dy * k;
      const hit = area < 25 || isSymbol(it) || (it.k === "f"
        ? ctx.isPointInPath(it.path, px, py) || ctx.isPointInStroke(it.path, px, py)
        : ctx.isPointInStroke(it.path, px, py));
      if (hit) best = { o: key, area };
    }
    if (best) return best.o;
    if (!this.shown("A-WALL")) return null;
    for (const pg of this.drawing.pages) {
      if (!pg.areas) continue;
      const { f, dx, dy } = shiftOf(pg, this.drawing.base);
      const hit = Object.entries(pg.areas).find(([, rings]) => inRings(rings, (mx - dx) / f, (my - dy) / f));
      if (hit && anchorKey(hit[0]) === hit[0]) return hit[0];
    }
    return null;
  }

  // From the pointer (device px, the transform set) to a stroked path, sheet mm: the half of the
  // thinnest stroke that still covers the pointer, within max; canvas has no distance to a curve,
  // so it is halved down (STROKE_STEPS, max / 2^10 is far below a lane step)
  private strokeDistance(path: Path2D, px: number, py: number, max: number): number {
    const { ctx } = this;
    let lo = 0, hi = max;
    for (let i = 0; i < STROKE_STEPS; i++) {
      const mid = (lo + hi) / 2;
      ctx.lineWidth = 2 * mid;
      if (ctx.isPointInStroke(path, px, py)) hi = mid; else lo = mid;
    }
    return hi;
  }

  // Objects under the cursor (hits.ts): candidates by bounding box, then an exact path check at
  // growing tolerances; the smaller one wins, lines side by side come all, closest first. Nothing
  // drawn there: the wall area or the floor
  private objectsAt(ev: MouseEvent): string[] {
    const { x, y, mx, my } = this.toSheet(ev);
    const tol = 4 / this.scale;
    const { ctx } = this;
    const k = this.dpr * this.scale;
    ctx.setTransform(k, 0, 0, k, this.dpr * this.ox, this.dpr * this.oy);
    const hits: Hit[] = [];
    const off = this.filtered();
    this.items.forEach((it, order) => {
      if (it.o && off.has(it.o)) return;
      if (this.hiddenIn(it.o)) return;
      const [dx, dy] = this.offsetOf(it.o);  // a symbol of an open place: where it stands now
      if (!this.shown(it.l) || !this.inView(it) || !this.index.interactive(it.o) || !inBox(it.box, mx - dx, my - dy, tol)) return;
      const area = (it.box[2] - it.box[0] + tol) * (it.box[3] - it.box[1] + tol);
      const px = x * this.dpr - dx * k, py = y * this.dpr - dy * k;
      // A point symbol is hit anywhere in its box: the circle of a switch is hollow, and its middle
      // was a hole where the pointer found nothing
      let tier = area < 25 || isSymbol(it) || (it.k === "f" && ctx.isPointInPath(it.path, px, py)) ? 0 : -1;
      for (let i = 0; tier < 0 && i < HIT_TIERS_PX.length; i++) {
        ctx.lineWidth = 2 * HIT_TIERS_PX[i] / this.scale;
        if (ctx.isPointInStroke(it.path, px, py)) tier = i;
      }
      if (tier < 0) return;
      // A line: how far it is, to offer only the line closest to the pointer (hits.candidates)
      const dist = isRoute(it.o) && it.k === "s" ? this.strokeDistance(it.path, px, py, HIT_TIERS_PX[tier] / this.scale) : undefined;
      hits.push({ o: it.o, tier, area, order, ...(dist === undefined ? {} : { dist }) });
    });
    if (hits.length) return candidates(hits);
    const area = this.shown("A-WALL") ? this.index.areaAt(mx, my) : null;
    if (this.index.interactive(area)) return [area];
    // Nothing drawn under the cursor: the floor of the room or zone (plan sheet)
    const floor = this.index.floorAt(mx, my);
    return this.index.interactive(floor) ? [floor] : [];
  }

  private pick(ev: MouseEvent) {
    // The notes mode picking an anchor: only what takes a pin lights up, and no hint; a pin shows a hand
    if (notePicking()) {
      const { mx, my } = this.toSheet(ev);
      const pin = pinAt(this.pins, mx, my, this.scale);
      this.canvas.style.cursor = pin ? "pointer" : "crosshair";
      // As out of the mode: the pointer holds an open place, its gaps lead to its symbols
      const o = pin ? null : this.memberNear(ev, this.noteTarget(ev));
      this.hold(o, ev);
      if (o !== view.get().hover || view.get().tip) view.set({ hover: o, tip: null });
      return;
    }
    // A pin covers what is under it: no hover, no hint
    if (this.pins.length) {
      const { mx, my } = this.toSheet(ev);
      const pin = pinAt(this.pins, mx, my, this.scale);
      this.canvas.style.cursor = pin ? "pointer" : "";
      if (pin) { this.hold(null, ev); this.setHover(null); return; }
    }
    // A held chooser stays as it is: the pointer is on its way to a row
    if (view.get().pick?.held) { this.canvas.style.cursor = ""; return; }
    const keys = this.objectsAt(ev);
    const o = this.memberNear(ev, keys[0] ?? null);
    this.hold(o, ev);
    this.setHover(o);
    if (!o || view.get().pinned) return;  // a pinned hint stays in place
    const { x, y } = this.toSheet(ev);
    // Several lines under the pointer: the hint of the closest one; their list opens only on a click
    // (on hover the list would jump as the pointer crosses other lines)
    view.set({ tip: { key: o, x, y }, pick: null });
  }

  // What the pointer points at in the area of an open place (stacks.inPlace): a symbol of the
  // place under it, or else the nearest of them — not a cable, a wall or nothing in a gap between
  // them or on the way from their places on the sheet, so the hover goes from one symbol to the
  // next without going out. Elsewhere: hit, what is under the pointer
  private memberNear(ev: MouseEvent, hit: string | null): string | null {
    const { mx, my } = this.toSheet(ev);
    const st = this.stacks.find((s) => (this.opens.get(s.key) ?? 0) >= 0.5 && inPlace(s, mx, my, 4 / this.scale));
    if (!st || (hit && st.members.includes(hit))) return hit;
    const o = nearestMember(st, mx, my);
    return !this.filtered().has(o) && this.shown(this.layerOf.get(o) ?? "") ? o : hit;
  }

  // The pointer keeps a place open (all its symbols together) while it is on its symbols or
  // label, or anywhere in its area, closed or laid out apart (stacks.inPlace); out of it the
  // place closes after STACK_HOLD_MS, so a pointer slipping off an edge does not snap it shut
  private releaseAt = 0;

  private hold(o: string | null, ev: MouseEvent | null) {
    let held: string | null = null;
    if (o) held = this.stacks.find((s) => s.members.includes(o) || s.labels.includes(o))?.key ?? null;
    if (!held && this.held && ev) {
      const { mx, my } = this.toSheet(ev);
      if (this.stacks.some((s) => s.key === this.held && inPlace(s, mx, my, 4 / this.scale))) held = this.held;
    }
    if (held || !this.held) { clearTimeout(this.releaseAt); this.releaseAt = 0; }
    if (!held && this.held) {
      if (!this.releaseAt) this.releaseAt = window.setTimeout(() => { this.releaseAt = 0; this.held = null; this.draw(); }, STACK_HOLD_MS);
      return;
    }
    if (held !== this.held) { this.held = held; this.draw(); }
  }

  private setHover(o: string | null) {
    const s = view.get();
    if (o === s.hover && (o || (!s.tip && !s.pick))) return;
    view.set({ hover: o, ...(o ? {} : { tip: null, pick: null }) });
  }
}
