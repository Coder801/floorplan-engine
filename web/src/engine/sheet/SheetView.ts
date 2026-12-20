// Drawing in canvas: zoom, pan, hints and line selection. Routes are not edited here: the
// build computes them (decision 2026-11-16).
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
import { inBox } from "./paint";
import { pinAt } from "./notes";
import { Pinch } from "./pinch";
import { inPlace, isSymbol, nearestMember } from "./stacks";
import { onView, SheetCanvas } from "./canvas";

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
      const now = [s.hover, s.lit, s.selected, s.neighbors, s.hidden, s.extra, s.show3d, s.themeTick, s.filter3d, s.electricalView, s.cables, s.pinned,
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

  // Double click: one step in towards screen point (x, y); if there is no step left, fit the whole drawing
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
      view.set({ selected: null, neighbors: null, pinned: view.get().pinned === o ? null : o, tip: null });
      return;
    }
    const chain = this.index.chainOf(o);
    view.set({ selected: chain, neighbors: this.index.neighborsOf(chain), pinned: o, tip: null });
    if (focus) this.showKeys(chain);
  }

  // Open the sheet right on an object (coming from an elevation): fit, select the line and focus on it
  reveal(o: string, around = 0) {
    this.layout(); this.fit();
    if (!this.index.interactive(o)) return;
    this.select(o);
    this.showKeys(this.index.chainOf(o), around);
  }

  clearSelection() {
    view.set({ selected: null, neighbors: null, pinned: null });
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
      if (view.get().wirePick) { view.set({ wirePick: null }); return; }
      this.clearSelection();
    });
    this.on("pointercancel", (ev) => { this.pinch.up(ev); this.stop(); });
    this.on("pointerleave", () => { this.hold(null, null); this.setHover(null); });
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
      const o = this.memberNear(ev, this.objectAt(ev));
      const stack = this.stackAt(ev, o);
      if (stack) { this.offerWires(stack, ev); return; }
      if (view.get().wirePick) view.set({ wirePick: null });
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

  // Object under the cursor: candidates by bounding box, then an exact path check; the smaller one wins
  private objectAt(ev: MouseEvent): string | null {
    const { mx, my } = this.toSheet(ev);
    const best = { o: null as string | null, area: Infinity };  // the smaller one wins
    this.hits(ev, (o, area) => {
      if (area < best.area) { best.o = o; best.area = area; }
      return best.area;
    });
    if (best.o) return best.o;
    const area = this.shown("A-WALL") ? this.index.areaAt(mx, my) : null;
    if (this.index.interactive(area)) return area;
    // Nothing drawn under the cursor: the floor of the room or zone (plan sheet)
    const floor = this.index.floorAt(mx, my);
    return this.index.interactive(floor) ? floor : null;
  }

  // Selectable objects under the cursor: candidates by bounding box, then an exact path check.
  // found gets each hit with the area of its box and returns the area a candidate must be smaller
  // than to be checked at all (Infinity: every one)
  private hits(ev: MouseEvent, found: (o: string, area: number) => number) {
    const { x, y, mx, my } = this.toSheet(ev);
    const tol = 4 / this.scale;
    const { ctx } = this;
    const k = this.dpr * this.scale;
    ctx.setTransform(k, 0, 0, k, this.dpr * this.ox, this.dpr * this.oy);
    let below = Infinity;
    const off = this.filtered();
    for (const it of this.items) {
      if (it.o && off.has(it.o)) continue;
      if (this.hiddenIn(it.o)) continue;
      const [dx, dy] = this.offsetOf(it.o);  // a symbol of an open place: where it stands now
      if (!this.shown(it.l) || !this.inView(it) || !this.index.interactive(it.o) || !inBox(it.box, mx - dx, my - dy, tol)) continue;
      const area = (it.box[2] - it.box[0] + tol) * (it.box[3] - it.box[1] + tol);
      if (area >= below) continue;
      ctx.lineWidth = 2 * tol;
      const px = x * this.dpr - dx * k, py = y * this.dpr - dy * k;
      // A point symbol is hit anywhere in its box: the circle of a switch is hollow, and its middle
      // was a hole where the pointer found nothing
      const hit = area < 25 || isSymbol(it) || (it.k === "f"
        ? ctx.isPointInPath(it.path, px, py) || ctx.isPointInStroke(it.path, px, py)
        : ctx.isPointInStroke(it.path, px, py));
      if (hit) below = found(it.o!, area);
    }
  }

  // Cables under the cursor, each once, in drawing order: several of them lie one on another
  // along a shared stretch (stacks on one pad), and the pointer alone cannot tell which is meant
  private wiresAt(ev: MouseEvent): string[] {
    const keys = new Set<string>();
    this.hits(ev, (o) => { if (o.startsWith("wire:")) keys.add(o); return Infinity; });
    return [...keys];
  }

  // A click on several cables: the list to pick one (widgets/WirePick), where the click was. Not
  // on hover: on the way to the list the pointer passes other cables and the list would jump
  private offerWires(keys: string[], ev: MouseEvent) {
    const { x, y } = this.toSheet(ev);
    view.set({ wirePick: { keys, x, y }, tip: null, hover: null });
  }

  // Several cables under the cursor and nothing smaller (a point, a box) over them
  private stackAt(ev: MouseEvent, o: string | null): string[] | null {
    if (o && !o.startsWith("wire:")) return null;
    const keys = this.wiresAt(ev);
    return keys.length > 1 ? keys : null;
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
    const o = this.memberNear(ev, this.objectAt(ev));
    this.hold(o, ev);
    this.setHover(o);
    // A pinned hint stays in place; the open list of cables takes the place of the hint
    if (!o || view.get().pinned || view.get().wirePick) return;
    const { x, y } = this.toSheet(ev);
    view.set({ tip: { key: o, x, y } });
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
    if (o === s.hover && (o || !s.tip)) return;
    view.set({ hover: o, ...(o ? {} : { tip: null }) });
  }
}
