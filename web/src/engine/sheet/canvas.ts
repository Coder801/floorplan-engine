// The drawing of SheetView as it is painted: the primitives prepared for the screen (symbols,
// labels and cards larger), the layers, stacks and note pins of the open tab, floor fills, joint
// marks, the highlight and dimming of each primitive, the grid. Zoom, pan and the pointer are
// SheetView's.

import {
  CABLE_MIN_PX, DIM_ALPHA, LABEL_BOLD_MM, LINE_MIN_PX, NEIGHBOR_ALPHA, REDUCED_MOTION, SCREEN_BOLD, STACK_MS, SYMBOL_GROW, TEXT_GROW,
} from "@/shared/consts";
import { anchorKey } from "@/shared/notes";
import { expand, filteredKeys, PageIndex } from "@/shared/page";
import { palette, refreshPalette, screenItemColor } from "@/shared/palette";
import { notePicking, view } from "@/shared/store";
import type { Box, Page } from "@/shared/types";
import { zoomLabel, type Zoom } from "@/shared/zoom";
import { isLabel, layerShown, objectLayers, sceneOf, type Drawing, type DrawingItem } from "./drawing";
import { followsObject, lengthHidden, linkEnds, objectVisible, ownLayers, repeatsNumbers, scoped, wiringChains } from "./views";
import { FLOOR_ALPHA, FLOOR_FADE_MS, floorPath, stepFades } from "./floors";
import { gridStep, paintGrid, paperRings } from "./grid";
import { boxWithin, cardFrames, isBackdrop, isTint, paint, type DrawItem } from "./paint";
import { draftPin, objectBoxes, paintPins, sheetPins, type Pin } from "./notes";
import { MARK_MIN_PX, MARK_SHARE, spliceMarks, splicePoints, type SpliceMark } from "./splices";
import { grownBox, isSymbol, labelGrowth, labelPulls, openStacks, pointStacks, symbolCenters, type Stack } from "./stacks";
import { laneFocus } from "./walls";

// Primitive path on the drawing: from another sheet, shifted onto sheet base
function pathOf(it: DrawingItem): Path2D {
  const p = new Path2D(it.d), { f, dx, dy } = it.shift;
  if (f === 1 && !dx && !dy) return p;
  const out = new Path2D();
  out.addPath(p, new DOMMatrix([f, 0, 0, f, dx, dy]));
  return out;
}

// A path moved by (dx, dy) and grown f times about (cx, cy)
function movedPath(p: Path2D, f: number, cx: number, cy: number, dx = 0, dy = 0): Path2D {
  const out = new Path2D();
  out.addPath(p, new DOMMatrix([f, 0, 0, f, cx * (1 - f) + dx, cy * (1 - f) + dy]));
  return out;
}

const easeOut = (t: number) => 1 - (1 - t) ** 3;

// Objects of a ceiling (floor) view pinned by a click without selecting a line: its lanes and boxes
export const onView = (o: string) => o.startsWith("lane:") || o.startsWith("vbox:");

export class SheetCanvas {
  readonly items: DrawItem[];
  protected readonly frames: Set<DrawItem>;  // card frames: not thickened when lit (paint.cardFrames)
  readonly has3d: boolean;  // the drawing has 3D (the wiring sheet scene), on any tab
  page!: Page;
  index!: PageIndex;
  protected own = new Set<string>();
  onZoom: (zoom: Zoom) => void = () => {};
  protected step = 0;  // zoom step (zoom.ts)
  protected ctx: CanvasRenderingContext2D;
  protected w = 1; protected h = 1; protected dpr = 1;
  protected scale = 1; protected ox = 0; protected oy = 0;
  protected frame = 0;
  // Floor highlight under the cursor: share shown per floor, its frame and the last step time
  protected fades = new Map<string, number>(); protected fadeFrame = 0; protected fadeAt = 0;
  protected readonly layerOf: Map<string, string>;
  protected readonly lines: Record<string, string[]>;
  // Socket stacks (stacks.ts): all of the drawing, those of this view, a hidden socket → its
  // stack, the open share of each stack, its frame and the last step time, the one the pointer holds
  protected readonly allStacks: Stack[];
  protected stacks: Stack[] = [];
  protected stackOf = new Map<string, Stack>();
  protected opens = new Map<string, number>(); protected openFrame = 0; protected openAt = 0;
  protected held: string | null = null;
  protected labelGaps = new Map<string, number>();  // a point label's gap to its symbols on screen (labelGrowth)
  protected pulled = new Map<DrawItem, Path2D>();  // labels moved to the symbols this view shows (labelPulls)
  protected readonly paper: Path2D;  // the flat: plain paper, no grid (grid.ts)
  protected marks: SpliceMark<DrawItem>[] = [];  // joint marks of this page's points (splices.ts)
  protected pins: Pin[] = [];  // note pins of this tab (notes.ts)
  protected draft: Pin | null = null;  // the pin of the open note draft, not clickable
  protected readonly font = getComputedStyle(document.body).fontFamily || "sans-serif";

  constructor(protected readonly canvas: HTMLCanvasElement, readonly drawing: Drawing, page: Page, index: PageIndex) {
    // Point and box symbols are larger on screen, each about its own centre; so are labels
    // (TEXT_GROW), each string about the centre of its box, and outlined (LABEL_BOLD_MM): semi-bold
    const raw = drawing.items.map((i) => ({ ...i, w: i.w && i.w * i.shift.f, path: pathOf(i) }));
    const centers = symbolCenters(raw);
    const growth = labelGrowth(raw, TEXT_GROW, SYMBOL_GROW);
    this.labelGaps = new Map([...growth].map(([o, g]) => [o, g.gap]));
    // A card (a frame round its white backdrop: the floor heating zone) grows as one, about its
    // centre — backdrop, frame and text together, so the frame keeps its margin round the text
    const cards = [...cardFrames(raw)].map(({ o, box }) => ({ o, box, mid: [(box[0] + box[2]) / 2, (box[1] + box[3]) / 2] as [number, number] }));
    const cardOf = (it: (typeof raw)[number]) => cards.find((k) => k.o === it.o && boxWithin(it.box, k.box));
    this.items = raw.map((it) => {
      const card = it.o ? cardOf(it) : undefined;
      if (card) {
        const [mx, my] = card.mid;
        const w = isLabel(it) && !isBackdrop(it) ? LABEL_BOLD_MM * it.shift.f : it.w;
        return { ...it, w, path: movedPath(it.path, TEXT_GROW, mx, my), box: grownBox(it.box, card.mid, TEXT_GROW) };
      }
      const c = isSymbol(it) ? centers.get(it.o!) : undefined;
      if (c) return { ...it, path: movedPath(it.path, SYMBOL_GROW, c[0], c[1]), box: grownBox(it.box, c, SYMBOL_GROW) };
      if (!isLabel(it)) return it;
      // A point label grows away from its symbols (labelGrowth), any other about its centre
      const g = it.o ? growth.get(it.o) : undefined;
      const m: [number, number] = g?.at ?? [(it.box[0] + it.box[2]) / 2, (it.box[1] + it.box[3]) / 2];
      const [dx, dy] = g?.shift ?? [0, 0];
      const b = grownBox(it.box, m, TEXT_GROW);
      return { ...it, w: LABEL_BOLD_MM * it.shift.f, path: movedPath(it.path, TEXT_GROW, m[0], m[1], dx, dy),
               box: [b[0] + dx, b[1] + dy, b[2] + dx, b[3] + dy] as Box };
    });
    this.frames = cardFrames(this.items);
    this.allStacks = pointStacks(this.items);
    this.has3d = !!sceneOf(drawing);
    this.paper = floorPath(paperRings(drawing));
    this.layerOf = objectLayers(drawing);
    this.lines = wiringChains(drawing);
    this.setPage(page, index, false);
    this.ctx = canvas.getContext("2d")!;
  }

  // Another tab of the same drawing: its layers and hints; zoom and pan stay the same
  setPage(page: Page, index: PageIndex, redraw = true) {
    this.page = page;
    this.index = index;
    this.marks = spliceMarks(this.items, splicePoints(page));
    this.applyView();
    if (redraw) this.draw();
  }

  // Layers of this tab in the chosen view (views.ts)
  protected applyView() {
    const st = view.get();
    this.own = ownLayers(this.drawing, this.page, st.electricalView, st.cables) ?? new Set(this.items.map((i) => i.l));
    // Sockets and switches close into stacks on the electrical views; the wiring and lighting
    // sheets keep every symbol, a line runs to each
    this.stacks = this.page.stage === "electrical" ? this.allStacks.filter((s) => this.shown(s.layer)) : [];
    this.stackOf = new Map(this.stacks.flatMap((s) => s.rest.map((k) => [k, s] as const)));
    const pulls = labelPulls(this.items, this.shown, this.labelGaps);
    this.pulled = new Map(this.items.flatMap((it) => {
      const d = it.o ? pulls.get(it.o) : undefined;
      return d ? [[it, movedPath(it.path, 1, 0, 0, d[0], d[1])] as const] : [];
    }));
    if (this.held && !this.stacks.some((s) => s.label === this.held)) this.held = null;
    // Note pins: on what this tab shows, and the draft's; a crosshair while the notes mode picks
    const boxes = objectBoxes(this.items, (it) => this.shown(it.l) && this.inView(it), (o) => anchorKey(o) === o);
    this.pins = sheetPins(st.notes, this.drawing.base.model, boxes, st.notesClosed);
    this.draft = draftPin(st.noteDraft, this.drawing.base.model, boxes, this.pins);
    this.canvas.style.cursor = notePicking(st) ? "crosshair" : "";
  }

  // Stacks open: towards the wanted ones, smoothly; while one moves, the next frame is requested
  protected stepStacks() {
    const s = view.get(), now = performance.now();
    const want = openStacks(this.stacks, this.held, [s.hover, s.pinned, s.selected, s.lit]);
    const dt = this.openAt ? now - this.openAt : 0;
    const moving = stepFades(this.opens, want, dt, REDUCED_MOTION ? 0 : STACK_MS);
    this.openAt = moving ? now : 0;
    if (moving && !this.openFrame) {
      this.openFrame = requestAnimationFrame(() => { this.openFrame = 0; this.draw(); });
    }
  }

  // Closed stacks: a count on the socket at the wall, fading as the stack opens
  protected paintCounts(ctx: CanvasRenderingContext2D) {
    const r = 7 / this.scale;
    ctx.save();
    ctx.textAlign = "center"; ctx.textBaseline = "middle";
    ctx.font = `600 ${10 / this.scale}px system-ui, sans-serif`;
    const off = this.filtered();
    for (const st of this.stacks) {
      const share = this.opens.get(st.key) ?? 0;
      if (share >= 1 || off.has(st.anchor)) continue;
      const [x, y] = st.count;
      ctx.globalAlpha = 1 - share;
      ctx.fillStyle = palette.pin;
      ctx.beginPath(); ctx.arc(x, y, r, 0, 2 * Math.PI); ctx.fill();
      ctx.fillStyle = palette.paper;
      ctx.fillText(String(st.rest.length + 1), x, y + 0.5 / this.scale);
    }
    ctx.restore();
  }

  // Joint marks (wiring sheet): a dot on the corner of the symbol with a paper ring, the colour,
  // highlight and dimming of the symbol; with its layer and group, never smaller than MARK_MIN_PX
  protected paintMarks(ctx: CanvasRenderingContext2D, off: Set<string>) {
    if (!this.marks.length) return;
    ctx.save();
    for (const m of this.marks) {
      if (off.has(m.key) || !this.shown(m.item.l)) continue;
      const [c, alpha, k] = this.lookOf(m.item);
      const r = Math.max(m.size * MARK_SHARE, MARK_MIN_PX / this.scale) * (k > 1 ? 1.2 : 1);
      ctx.globalAlpha = alpha;
      ctx.beginPath(); ctx.arc(m.at[0], m.at[1], r, 0, 2 * Math.PI);
      ctx.fillStyle = c; ctx.fill();
      ctx.lineWidth = 1.2 / this.scale; ctx.strokeStyle = palette.paper; ctx.stroke();
    }
    ctx.restore();
  }

  // A label or a box on the electrics views: only with its object
  protected readonly inView = (it: { o?: string; l: string }) => !repeatsNumbers(this.page, it)
    && (!scoped(this.page) || !it.o || !followsObject(it.l) || objectVisible(it.o, this.shown, this.layerOf, this.lines));

  // Objects of the groups switched off in the side panel
  protected filtered() {
    return filteredKeys(this.page.groups, view.get().filter3d.groups);
  }

  // A layer is visible on this tab: its own until switched off, one from another sheet if switched on
  readonly shown = (l: string) => {
    const { hidden, extra } = view.get();
    return layerShown(this.own, hidden, extra, l);
  };

  protected isLit(o: string | undefined): boolean {
    if (!o) return false;
    const { hover, lit, pinned } = view.get();
    if (o === hover || (o === pinned && onView(o))) return true;
    if (!lit) return false;
    // A question about a room (room:hall) also lights the zones of it on the plan
    const room = o.startsWith("zone:") ? `room:${o.slice(5, o.lastIndexOf("."))}` : null;
    return (linkEnds(o) ?? expand(o)).some((k) => lit.has(k)) || (!!room && lit.has(room));
  }

  // Floors filled now: the room or zone under the cursor and the lit ones (table row, question)
  protected litFloors(): Set<string> {
    return new Set(Object.keys(this.index.floors).filter((k) => this.isLit(k)));
  }

  // Floor fills under the drawing; while one is fading, the next frame is requested
  protected paintFloors(ctx: CanvasRenderingContext2D) {
    const now = performance.now();
    const dt = this.fadeAt ? now - this.fadeAt : 0;
    const moving = stepFades(this.fades, this.litFloors(), dt, REDUCED_MOTION ? 0 : FLOOR_FADE_MS);
    this.fadeAt = moving ? now : 0;
    ctx.save();
    ctx.fillStyle = palette.hl;
    for (const [key, share] of this.fades) {
      const rings = this.index.floors[key];
      if (!rings) continue;
      ctx.globalAlpha = FLOOR_ALPHA * share;
      ctx.fill(floorPath(rings), "evenodd");
    }
    ctx.restore();
    if (moving && !this.fadeFrame) {
      this.fadeFrame = requestAnimationFrame(() => { this.fadeFrame = 0; this.draw(); });
    }
  }

  // How to draw a primitive: colour, opacity, how much thicker; a socket of a stack slides out
  // from the socket at the wall and shows as the stack opens
  protected look(it: DrawItem): [string, number, number, Path2D?] {
    const st = it.o ? this.stackOf.get(it.o) : undefined;
    if (!st) {
      const moved = this.pulled.get(it);
      return moved ? [...this.lookOf(it), moved] : this.lookOf(it);
    }
    const share = this.opens.get(st.key) ?? 0;
    if (!share) return ["", 0, 1];
    const [c, alpha, k] = this.lookOf(it);
    if (share >= 1) return [c, alpha, k];
    const [dx, dy] = st.shift[it.o!], back = 1 - easeOut(share);
    return [c, alpha * share, k, movedPath(it.path, 1, 0, 0, dx * back, dy * back)];
  }

  protected lookOf(it: DrawItem): [string, number, number] {
    const o = it.o;
    // A floor under the cursor is shown by its fill: its outline (along the walls) and label stay
    const floorHover = !!o && o === view.get().hover && o in this.index.floors;
    const c = screenItemColor(it);
    // A white fill is a backdrop (the frame under a cable length label, the inside of a fixture):
    // lit, it keeps the paper colour, or it would cover its own text with the highlight
    // A see-through area (the heated floor) stays see-through, in the highlight colour, as a
    // floor under the cursor; a card frame keeps its width so it does not cover the card's text
    if (!floorHover && this.isLit(o)) {
      if (isBackdrop(it)) return [c, 1, 1];
      if (isTint(it)) return [palette.hl, FLOOR_ALPHA, 1];
      return [palette.hl, 1, this.frames.has(it) ? 1 : 2];
    }
    const { selected, neighbors, pinned } = view.get();
    // A line pinned on a ceiling view: the other lanes and scale values are dimmed
    if (o && (o.startsWith("lane:") || o.startsWith("dim:"))) {
      const focus = this.focusOf(pinned);
      if (focus) return focus.has(o) ? [c, 1, 1] : [c, DIM_ALPHA, 1];
    }
    if (!selected) return [c, 1, 1];
    // A light link is in its switch bundle (chains of the lighting sheet); a build without
    // them lights it by its points. The rest are dimmed with the drawing
    const ends = linkEnds(o);
    if (ends) return selected.has(o!) || ends.some((e) => selected.has(e)) ? [c, 1, 1.8] : [c, DIM_ALPHA, 1];
    if (!this.index.interactive(o)) return [c, 1, 1];
    if (selected.has(o)) return [c, 1, 1.8];
    return neighbors && neighbors.has(o) ? [c, NEIGHBOR_ALPHA, 1] : [c, DIM_ALPHA, 1];
  }

  // What a pinned ceiling line keeps undimmed (laneFocus), counted once per pinned line and page
  protected focus: { page: Page | null; pinned: string | null; keys: Set<string> | null } = { page: null, pinned: null, keys: null };

  protected focusOf(pinned: string | null): Set<string> | null {
    const f = this.focus;
    if (f.page !== this.page || f.pinned !== pinned) this.focus = { page: this.page, pinned, keys: laneFocus(this.page, pinned) };
    return this.focus.keys;
  }

  // Faint squares over the whole block, a round number of model mm each (grid.ts); a sheet
  // without a plan counts in sheet mm
  protected paintGrid(ctx: CanvasRenderingContext2D) {
    const [m, tx, ty] = this.drawing.base.model ?? [1, 0, 0];
    const k = this.dpr * this.scale;
    paintGrid(ctx, this.dpr * this.ox + tx * k, this.dpr * this.oy + ty * k, gridStep(k * m) * m * k);
  }

  draw() {
    if (view.get().show3d && this.has3d) return;  // the drawing is covered by 3D
    const { ctx } = this;
    refreshPalette();
    ctx.setTransform(1, 0, 0, 1, 0, 0);
    ctx.fillStyle = palette.paper;  // the block and drawing background are the same
    ctx.fillRect(0, 0, this.canvas.width, this.canvas.height);
    this.paintGrid(ctx);
    const k = this.dpr * this.scale;
    ctx.setTransform(k, 0, 0, k, this.dpr * this.ox, this.dpr * this.oy);
    ctx.fillStyle = palette.paper;  // the flat itself stays plain
    ctx.fill(this.paper);
    const [x0, y0, x1, y1] = this.drawing.view;
    ctx.save();
    ctx.beginPath(); ctx.rect(x0, y0, x1 - x0, y1 - y0); ctx.clip();
    const skip = this.filtered();
    const { selected } = view.get();
    const items = this.items.filter((it) => this.inView(it) && (!it.o || !skip.has(it.o))
      && !lengthHidden(it.o, selected, skip));
    this.paintFloors(ctx);
    this.stepStacks();
    paint(ctx, items, k, (it) => this.look(it), this.shown, CABLE_MIN_PX * this.dpr, SCREEN_BOLD, LINE_MIN_PX * this.dpr);
    this.paintMarks(ctx, skip);
    this.paintCounts(ctx);
    ctx.restore();
    paintPins(ctx, this.draft ? [...this.pins, this.draft] : this.pins, this.scale, view.get().noteOpen, this.font);
    // Scale bar in model mm (a sheet without a plan has none)
    const m = this.drawing.base.model?.[0];
    this.onZoom({ step: this.step, label: zoomLabel(this.step), pxPerMm: m ? this.scale * m : null });
  }
}
