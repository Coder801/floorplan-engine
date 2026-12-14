// What is on a wall elevation (ElevationView): the wall itself — chases, edges, openings, panel,
// boxes, points, cables, water, scales, numbers — flat or in isometry with the neighbouring wall;
// the note pins and the pin of the open note draft on top

import { draftAt, paintPins } from "@/engine/sheet/notes";
import { wallOf } from "@/shared/notes";
import { gridStep, paintGrid } from "@/engine/sheet/grid";
import { palette, refreshPalette, screenColor } from "@/shared/palette";
import { view } from "@/shared/store";
import type { ElevWall, XY } from "@/shared/types";
import { zoomLabel } from "@/shared/zoom";
import { apply, flatToIso, wallOutline, type IsoScene } from "./iso";
import { badgePlaces, handleSpan, HANDLE, leader, type Rect } from "./layout";
import { wallDraft, wallPins } from "./notes";
import { ElevationCanvas } from "./canvas";
import { BACK, BADGE_PX, CABLE_OUT, CABLE_PITCH_MM, CABLE_ROOM, CABLE_W, CHASE, CHASE_LOW, FIXING_ALPHA, FIXING_MM, GLASS, GREY, INK, LABEL_PX, LEADER, LIGHT, LOW, LOW_INK, MIN_R, PITCH_MM, SIDE_ALPHA, SWITCHES, SYMBOL_MM, WATER } from "./style";

// How to draw a wall: visible part from…to (mm), outline (mm; the neighbour has the wavy cut)
// and whether to clip by it, dimension scales and which side heights go on (null means no
// scales), outlets from the far side, fill
interface WallOpts {
  from: number; to: number; outline: XY[] | null; clip: boolean;
  rulers: "right" | "left" | null; back: boolean; alpha: number; shade: number;
}

export class ElevationPainter extends ElevationCanvas {
  // Note pins of this wall in screen px (engine/elevation/notes.ts): a point's pin on its drawn
  // block, through the isometry of the wall when it is on
  protected placePins() {
    const s = view.get();
    const d = this.data;
    const pins = wallPins(s.notes, d, s.notesClosed);
    this.pins = pins.map((p) => {
      const at = this.pinScreen(p.at, p.point);
      return { id: p.id, number: p.number, at, audience: p.audience, gone: p.gone, applied: p.applied, live: p.live, slot: p.slot };
    });
    const draft = wallDraft(s.noteDraft, d);
    this.draft = draft && draftAt(this.pinScreen(draft.at, draft.point), this.pins);
  }

  // Wall mm (or a point's drawn block) → screen px, through the isometry of the wall when it is on
  private pinScreen(at: XY, point: string | null): XY {
    const b = point ? this.blocks.get(point) : undefined;
    const flat: XY = b ? [(b[0] + b[2]) / 2, b[1]] : [this.sx(at[0]), this.sy(at[1])];
    return this.mainT ? apply(this.mainT, flat[0], flat[1]) : flat;
  }

  protected lit(): Set<string> {
    const { lit, hover, pinned } = view.get();
    const out = new Set(lit || []);
    if (hover) out.add(hover);
    if (pinned) out.add(pinned);
    return out;
  }

  draw() {
    refreshPalette();
    const { ctx } = this;
    ctx.setTransform(this.dpr, 0, 0, this.dpr, 0, 0);
    ctx.fillStyle = palette.paper || "#ffffff";
    ctx.fillRect(0, 0, this.w, this.h);
    // The grid of the sheet (sheet/grid.ts) in wall mm; the wall itself stays plain paper
    paintGrid(ctx, this.dpr * this.ox, this.dpr * this.oy, gridStep(this.dpr * this.scale) * this.dpr * this.scale);
    this.hits = [];
    const d = this.data;
    if (!this.iso) ctx.fillRect(this.sx(0), this.sy(d.height), d.length * this.scale, d.height * this.scale);
    this.blocks = new Map(); this.mainInv = null; this.mainT = null;
    if (this.iso) this.paintIso(this.iso, this.lit());
    else this.paintWall(d, this.lit(), { from: 0, to: d.length, outline: null, clip: false, rulers: "right", back: true, alpha: 1, shade: 0 });
    this.placePins();
    paintPins(ctx, this.draft ? [...this.pins, this.draft] : this.pins, 1, view.get().noteOpen, this.font);
    this.onZoom({ step: this.step, label: zoomLabel(this.step), pxPerMm: this.scale });
  }

  // The wall in flat view px (in isometry, under the plane matrix): chases, edges, openings,
  // panel, dashes to the scales, boxes, points, scales, numbers. Highlighted items last, on top
  protected paintWall(e: ElevWall, lit: Set<string>, o: WallOpts) {
    const { ctx } = this, d = this.data, s = this.scale;
    this.painting = e === d;
    const x0 = this.sx(o.from), x1 = this.sx(o.to), floor = this.sy(0), ceil = this.sy(d.height), top = this.sy(d.top);
    const r = Math.max(SYMBOL_MM * s, MIN_R), pitch = Math.max(PITCH_MM * s, 2 * r + 1);
    // The cable goes into a block at its side (decision 2026-11-17): symbols are drawn no
    // smaller than MIN_R, so a block may be wider on screen than on the wall, and a drop at its
    // side stays at the side of the drawn one
    const frames = e.points.map((p) => [p.x, p.block ?? p.posts] as const);
    this.fx = (x) => {
      for (const [cx, n] of frames) if (Math.abs(x - cx) <= (n * PITCH_MM) / 2 + 0.5) return this.sx(cx) + ((x - cx) / PITCH_MM) * pitch;
      return this.sx(x);
    };
    const seen = (x: number) => x >= o.from - 1 && x <= o.to + 1;
    const edge = o.rulers === "left" ? x0 : x1;  // the edge with the height scale
    const taken: Rect[] = [];
    const layers = view.get().wallLayers;
    const elec = layers.electrical;
    const points = elec ? e.points.filter((p) => seen(p.x)) : [];
    const boxes = elec ? e.boxes.filter((b) => seen(b.x)) : [];
    const board = elec && e.board && seen(e.board.x) ? e.board : null;
    const last = <T extends { key: string }>(xs: T[]) => [...xs.filter((x) => !lit.has(x.key)), ...xs.filter((x) => lit.has(x.key))];

    ctx.save();
    ctx.globalAlpha = o.alpha;
    // Wall outline: fill and clip (the neighbour gets a wavy cut)
    if (o.outline) {
      ctx.beginPath();
      o.outline.forEach(([x, y], i) => (i ? ctx.lineTo(this.sx(x), this.sy(y)) : ctx.moveTo(this.sx(x), this.sy(y))));
      ctx.closePath();
      ctx.fillStyle = palette.paper || "#ffffff"; ctx.globalAlpha = 1; ctx.fill(); ctx.globalAlpha = o.alpha;  // no grid through a wall
      if (o.shade) { ctx.fillStyle = screenColor(INK); ctx.globalAlpha = o.alpha * o.shade; ctx.fill(); ctx.globalAlpha = o.alpha; }
      ctx.save();
      ctx.strokeStyle = screenColor(INK); ctx.lineWidth = 1.4; ctx.stroke();
      ctx.restore();
      if (o.clip) ctx.clip();
    }

    // Chases under everything
    for (const c of elec ? e.chases : []) {
      const half = Math.max(((c.wide ? 50 : 30) / 2) * s, 1.5);
      ctx.fillStyle = screenColor(c.low ? CHASE_LOW : CHASE);
      if (c.x1 !== undefined && c.y1 !== c.y0) {  // the 45° entry into a wall light
        ctx.save();
        ctx.strokeStyle = ctx.fillStyle; ctx.lineWidth = 2 * half; ctx.lineCap = "butt";
        ctx.beginPath(); ctx.moveTo(this.fx(c.x), this.sy(c.y0)); ctx.lineTo(this.fx(c.x1), this.sy(c.y1)); ctx.stroke();
        ctx.restore();
        continue;
      }
      if (c.x1 !== undefined) {  // the turn past an opening, along the wall
        const a = Math.min(this.fx(c.x), this.fx(c.x1)), b = Math.max(this.fx(c.x), this.fx(c.x1));
        ctx.fillRect(a - half, this.sy(c.y0) - half, b - a + 2 * half, 2 * half);
        continue;
      }
      ctx.fillRect(this.fx(c.x) - half, this.sy(c.y1), 2 * half, (c.y1 - c.y0) * s);
    }
    // Cables along the wall, those of one drop side by side in their group colour; a fixing is
    // one line across the cables of its drop, their number "×5" at the top one (the clips snap
    // together: decision 2026-11-12)
    const lane = Math.max(CABLE_PITCH_MM * s, 3);
    const drops = new Map<number, number>();
    const cables = elec ? e.cables ?? [] : [];
    for (const c of cables) if (c.x1 === undefined) drops.set(c.x, (drops.get(c.x) ?? 0) + 1);
    const placed = new Map<number, number>();
    // The turn past an opening: from the foot of its drop along the wall to the point
    const lanes = new Map<string, number>();
    for (const c of cables) {
      if (c.x1 !== undefined) continue;
      const n = drops.get(c.x)!, k = placed.get(c.x) ?? 0;
      placed.set(c.x, k + 1);
      lanes.set(`${c.key}@${c.x}`, (k - (n - 1) / 2) * lane);
    }
    // A turn past an opening is an arc of its bend radius round one centre for the bundle: the
    // inner lane (nearest the side it turns to) at its radius, each outer one a lane further;
    // the radius never takes more than the arms have. "R130–160" outside the corner
    const turns = this.turns(cables, lanes);
    placed.clear();
    for (const c of cables) {
      const turn = turns.get(`${c.key}@${c.x}`);
      if (c.x1 !== undefined && c.y1 !== c.y0) {  // into a wall light at 45°, no bend radius
        const ax = this.fx(c.x), ay = this.sy(c.y0), bx = this.fx(c.x1), by = this.sy(c.y1);
        this.line(ax, ay, bx, by, c.color ?? INK, CABLE_W);
        taken.push([Math.min(ax, bx) - CABLE_ROOM, Math.min(ay, by), Math.max(ax, bx) + CABLE_ROOM, Math.max(ay, by)]);
        continue;
      }
      if (c.x1 !== undefined) {
        if (!turn) continue;
        const { cx, cy, kx, ky, r: rr } = turn;
        ctx.save();
        ctx.strokeStyle = screenColor(c.color ?? INK); ctx.lineWidth = CABLE_W;
        ctx.beginPath(); ctx.moveTo(kx, cy); ctx.arcTo(kx, ky, cx, ky, Math.max(rr, 0.01)); ctx.lineTo(this.fx(c.x1), ky); ctx.stroke();
        ctx.restore();
        const ex = this.fx(c.x1);
        taken.push([Math.min(kx, cx) - CABLE_ROOM, Math.min(cy, ky) - CABLE_ROOM, Math.max(kx, cx) + CABLE_ROOM, Math.max(cy, ky) + CABLE_ROOM]);
        taken.push([Math.min(cx, ex), ky - CABLE_ROOM, Math.max(cx, ex), ky + CABLE_ROOM]);
        continue;
      }
      const n = drops.get(c.x)!, k = placed.get(c.x) ?? 0;
      placed.set(c.x, k + 1);
      const x = this.fx(c.x) + (k - (n - 1) / 2) * lane;
      // The end on the route plane goes on past the wall: the cable runs on in the floor or
      // ceiling; the end at a turn stops where its arc starts
      let lo = this.sy(c.y0) + (c.y0 <= 0.5 ? CABLE_OUT : 0);
      let hi = this.sy(c.y1) - (c.y1 >= d.height - 0.5 ? CABLE_OUT : 0);
      if (turn) { if (turn.cy < turn.ky) lo = turn.cy; else hi = turn.cy; }
      this.line(x, lo, x, hi, c.color ?? INK, CABLE_W);
      taken.push([x - CABLE_ROOM, Math.min(lo, hi), x + CABLE_ROOM, Math.max(lo, hi)]);
    }
    // Plain labels (fixing counts, turn radii) go after the numbers, where there is room
    const notes: { key: string; text: string; anchor: Rect }[] = [];
    for (const b of new Map([...turns.values()].map((t) => [t.group, t])).values()) {
      if (!b.label) continue;
      // Anchor: the middle of the outer lane's arc
      const k = Math.abs(b.cx - b.ox) * Math.SQRT1_2, mx = b.cx - Math.sign(b.cx - b.ox) * k, my = b.cy - Math.sign(b.cy - b.oy) * k;
      notes.push({ key: `bend:${b.group}`, text: b.label, anchor: [mx - 1, my - 1, mx + 1, my + 1] });
    }
    const fixings = elec ? e.fixings ?? [] : [];
    const tops = new Map<number, number>();
    for (const f of fixings) tops.set(f.x, Math.max(tops.get(f.x) ?? -Infinity, f.y));
    for (const f of fixings) {
      const spread = (Math.max(f.n ?? 1, drops.get(f.x) ?? 1) - 1) / 2 * lane;
      const half = Math.max(FIXING_MM * s, 3) + spread, x = this.fx(f.x), y = this.sy(f.y);
      ctx.save(); ctx.globalAlpha *= FIXING_ALPHA;
      this.line(x - half, y, x + half, y, INK, 1.2);
      ctx.restore();
      if ((f.n ?? 1) > 1 && f.y === tops.get(f.x)) notes.push({ key: `fix:${f.x}`, text: `×${f.n}`, anchor: [x - half, y - 1, x + half, y + 1] });
    }

    // Wall: floor and ceiling lines thicker, ends are the room corners
    this.line(x0, floor, x1, floor, INK, 2.5);
    this.line(x0, ceil, x1, ceil, INK, 2.5);
    if (!o.outline) {
      this.line(x0, top, x0, floor, INK, 1.4);
      this.line(x1, top, x1, floor, INK, 1.4);
    }

    for (const op of e.openings) {
      const a = this.sx(op.x0), b = this.sx(op.x1), y0 = this.sy(op.y0), y1 = this.sy(op.y1);
      const color = op.assumed ? GREY : INK;
      ctx.fillStyle = op.kind === "window" ? GLASS : palette.paper || "#ffffff";
      ctx.fillRect(a, y1, b - a, y0 - y1);
      ctx.strokeStyle = screenColor(color); ctx.lineWidth = 1.4;
      ctx.strokeRect(a, y1, b - a, y0 - y1);
      if (op.kind === "window") this.line((a + b) / 2, y0, (a + b) / 2, y1, color);
      if (op.kind === "door") {
        this.line(a, y0, (a + b) / 2, y1, LIGHT);
        this.line(b, y0, (a + b) / 2, y1, LIGHT);
        if (op.hinge) {
          const [from, to] = handleSpan(op.x0, op.x1, op.hinge), y = this.sy(HANDLE.height);
          this.line(this.sx(from), y, this.sx(to), y, INK, 3);
          ctx.fillStyle = screenColor(INK);
          ctx.beginPath(); ctx.arc(this.sx(from), y, 3, 0, 2 * Math.PI); ctx.fill();
        }
      }
      if (op.assumed) this.text("*", b - 3, y1 + 8, LABEL_PX, color, "right");
    }

    if (board) {
      const b = board;
      const a = this.sx(b.x - b.width / 2), c = this.sx(b.x + b.width / 2);
      const y1 = this.sy(b.y + b.height / 2), y0 = this.sy(b.y - b.height / 2);
      const on = lit.has(b.key);
      ctx.fillStyle = palette.paper || "#ffffff";
      ctx.fillRect(a, y1, c - a, y0 - y1);
      ctx.strokeStyle = on ? palette.hl : screenColor(INK); ctx.lineWidth = on ? 3 : 1.4;
      ctx.strokeRect(a, y1, c - a, y0 - y1);
      this.text(b.name, (a + c) / 2, (y0 + y1) / 2, BADGE_PX, on ? palette.hl : INK, "center");
      taken.push([a, y1, c, y0]);
      this.hit(b.key, [a, y1, c, y0]);
    }

    // Outlets on the far side: faint, without dimensions
    if (o.back && elec) for (const p of d.back) this.symbol(p.type, p.posts, this.sx(p.x) + (p.slot ?? 0) * pitch, this.sy(p.y), r, pitch, BACK, 1, false);

    // Dashes from points to the scales, under the symbols
    if (o.rulers) {
      for (const p of last(points)) {
        // From the middle of the block: the offset in the model is to it
        const cx = this.sx(p.x), cy = this.sy(p.y), half = r + (pitch * ((p.block ?? p.posts) - 1)) / 2;
        const on = lit.has(p.key);
        const color = on ? palette.hl : GREY;
        this.line(cx, cy + r, cx, floor, color, on ? 1.2 : 0.8, [3, 3]);
        this.line(o.rulers === "left" ? cx - half : cx + half, cy, edge, cy, color, on ? 1.2 : 0.8, [3, 3]);
      }
    }

    const boxRects = new Map<string, Rect>();
    for (const b of last(boxes)) {
      const cx = this.sx(b.x), cy = this.sy(b.y), half = Math.max((b.size / 2) * s, 4);
      const on = lit.has(b.key);
      ctx.fillStyle = palette.paper || "#ffffff";
      ctx.fillRect(cx - half, cy - half, 2 * half, 2 * half);
      ctx.strokeStyle = on ? palette.hl : palette.sheetBox; ctx.lineWidth = on ? 3 : 1.6;
      ctx.strokeRect(cx - half, cy - half, 2 * half, 2 * half);
      const box: Rect = [cx - half, cy - half, cx + half, cy + half];
      taken.push(box);
      boxRects.set(b.key, box);
      this.hit(b.key, box);
    }

    // Points: each frame post gets its own symbol; the outline is the group colour, thicker when highlighted.
    // Points at one spot are side by side in one frame (slot: shift from the block centre in posts)
    const blocks = new Map<string, Rect>();
    for (const p of last(points)) {
      const cx = this.sx(p.x) + (p.slot ?? 0) * pitch, cy = this.sy(p.y), half = r + (pitch * (p.posts - 1)) / 2;
      const on = lit.has(p.key);
      if (on) {
        ctx.fillStyle = palette.hl; ctx.globalAlpha = 0.18 * o.alpha;
        ctx.beginPath(); ctx.roundRect(cx - half - 5, cy - r - 5, 2 * half + 10, 2 * r + 10, r + 5); ctx.fill();
        ctx.globalAlpha = o.alpha;
      }
      const color = on ? palette.hl : LOW.has(p.type) ? LOW_INK : INK;
      this.symbol(p.type, p.posts, cx, cy, r, pitch, color, on ? 2.4 : 1.4, true);
      const rect: Rect = [cx - half, cy - r, cx + half, cy + r];
      taken.push(rect);
      blocks.set(p.key, rect);
      if (this.painting) this.blocks.set(p.key, rect);
      this.hit(p.key, rect);
    }

    // Plumbing: pipe rise from the floor in the network colour, a water outlet is a filled circle,
    // a drain a ring of its diameter; fixture number ("Plumbing" sheet) as a badge at the top supply
    const water = layers.water ? (e.water ?? []).filter((v) => seen(v.x)) : [];
    const fixtures = new Map<string, { key: string; n: number; assumed: boolean; rect: Rect }>();
    for (const v of water) {
      const cx = this.sx(v.x), cy = this.sy(v.y);
      const on = lit.has(v.key);
      const color = on ? palette.hl : WATER[v.kind];
      const rr = v.kind === "sewer" ? Math.max((v.d / 2) * s, 4) : Math.max(15 * s, 3);
      this.line(cx, floor, cx, cy + rr, color, on ? 2.4 : 1.6);
      if (o.rulers) this.line(o.rulers === "left" ? cx - rr : cx + rr, cy, edge, cy, on ? palette.hl : GREY, 0.8, [3, 3]);
      ctx.beginPath(); ctx.arc(cx, cy, rr, 0, 2 * Math.PI);
      if (v.kind === "sewer") { ctx.strokeStyle = screenColor(color); ctx.lineWidth = on ? 3 : 2; ctx.stroke(); }
      else { ctx.fillStyle = screenColor(color); ctx.fill(); }
      const rect: Rect = [cx - rr, cy - rr, cx + rr, cy + rr];
      taken.push(rect);
      this.hit(v.key, rect);
      const was = fixtures.get(v.fixture);
      if (!was || rect[1] < was.rect[1]) fixtures.set(v.fixture, { key: v.key, n: v.n, assumed: v.assumed || !!was?.assumed, rect });
      else if (v.assumed) was.assumed = true;
    }

    // Scales before numbers: their space is taken
    if (o.rulers) {
      const shown = { ...e, points, boxes, board: board ?? undefined, water };
      taken.push(this.ordinatesX(shown, floor, x0, x1), this.ordinatesY(shown, edge, floor, top, o.rulers === "left" ? -1 : 1));
    }

    // Numbers: a badge in the group colour next to the symbol where there is room (spots in model
    // order so they do not jump); highlighted ones are drawn last, over those that covered them
    ctx.font = `600 ${BADGE_PX}px ${this.font}`;
    const labels = [
      ...points.map((p) => ({ key: p.key, text: String(p.n), color: p.color || INK, box: false, anchor: blocks.get(p.key)! })),
      ...boxes.map((b) => ({ key: b.key, text: b.label, color: palette.sheetBox, box: true, anchor: boxRects.get(b.key)! })),
      ...[...fixtures.values()].map((f) => ({ key: f.key, text: `${f.n}${f.assumed ? "*" : ""}`, color: WATER.sewer, box: false, anchor: f.rect })),
    ].map((l) => ({ ...l, w: ctx.measureText(l.text).width + 10 }));
    const places = badgePlaces(labels, BADGE_PX + 6, taken);
    ctx.font = `${LABEL_PX}px ${this.font}`;
    const plain = notes.map((n) => ({ ...n, w: ctx.measureText(n.text).width + 2 }));
    badgePlaces(plain, LABEL_PX + 2, taken, [x0, top, x1, floor]).forEach((p, k) => {
      if (p.far) this.line(...leader(p.at, plain[k].anchor), LEADER, 0.8, [3, 3]);
      this.text(plain[k].text, p.at[0] + 1, (p.at[1] + p.at[3]) / 2, LABEL_PX, INK, "left");
    });
    for (const l of last(labels.map((l, k) => ({ ...l, at: places[k].at, far: places[k].far })))) {
      const on = lit.has(l.key);
      if (l.far) this.line(...leader(l.at, l.anchor), LEADER, 0.8, [3, 3]);
      if (l.box) this.text(l.text, (l.at[0] + l.at[2]) / 2, (l.at[1] + l.at[3]) / 2, BADGE_PX, on ? palette.hl : palette.sheetBox, "center");
      else this.badge(l.text, l.at, on ? palette.hl : l.color, on);
      this.hit(l.key, l.at);
    }
    // Numbers of the far side's outlets: faint, after our own
    if (o.back && elec) {
      for (const p of d.back) {
        const cx = this.sx(p.x) + r + (pitch * ((p.block ?? p.posts) - 1)) / 2 + 3;
        this.text(String(p.n), cx, this.sy(p.y), LABEL_PX, BACK);
      }
    }
    // The notes mode: the wall under the cursor takes the pin, its outline lights up
    const own = wallOf(d.key);
    if (this.painting && own && lit.has(`wall:${own}`)) {
      ctx.strokeStyle = palette.hl; ctx.lineWidth = 3;
      ctx.strokeRect(x0, ceil, x1 - x0, floor - ceil);
    }
    ctx.restore();
  }

  protected symbol(type: string, posts: number, cx: number, cy: number, r: number, pitch: number,
                 color: string, width: number, fill: boolean) {
    const { ctx } = this;
    const first = cx - (pitch * (posts - 1)) / 2;
    ctx.strokeStyle = screenColor(color); ctx.lineWidth = width;
    ctx.fillStyle = palette.paper || "#ffffff";
    for (let k = 0; k < posts; k++) {
      const x = first + k * pitch;
      ctx.beginPath();
      if (SWITCHES.has(type) || type === "thermostat") ctx.rect(x - r, cy - r, 2 * r, 2 * r);
      else ctx.arc(x, cy, r, 0, 2 * Math.PI);
      if (fill) ctx.fill();
      ctx.stroke();
      // Floor heating thermostat: a plate with a circle inside, as on the sheet (drawing/elevations.py)
      if (type === "thermostat") { ctx.beginPath(); ctx.arc(x, cy, r * 0.55, 0, 2 * Math.PI); ctx.stroke(); }
    }
  }

  // Isometry: floor by the walls, the neighbour at the corner (translucent, no scales, wavy
  // cut), the elevation wall with scales at the edge far from the corner
  protected paintIso(iso: IsoScene, lit: Set<string>) {
    const { ctx } = this, d = this.data;
    ctx.beginPath();
    iso.floor.map(this.toScreen).forEach(([x, y], i) => (i ? ctx.lineTo(x, y) : ctx.moveTo(x, y)));
    ctx.closePath();
    ctx.fillStyle = palette.paper || "#ffffff"; ctx.fill();  // no grid through the floor
    ctx.fillStyle = screenColor(INK); ctx.globalAlpha = 0.05; ctx.fill(); ctx.globalAlpha = 1;
    const side = iso.side;
    if (side) {
      this.onWall(side.mat, () => this.paintWall(side.wall, lit, {
        from: side.from, to: side.to, outline: wallOutline(side, 6 / this.scale), clip: true,
        rulers: null, back: false, alpha: SIDE_ALPHA, shade: 0.1,
      }));
    }
    this.onWall(iso.main.mat, () => {
      this.mainInv = this.inv;
      this.mainT = flatToIso(iso.main.mat, this.scale, this.ox, this.oy);
      this.paintWall(d, lit, {
        from: 0, to: d.length, outline: wallOutline(iso.main, 0), clip: false,
        rulers: iso.corner === "left" ? "right" : "left", back: true, alpha: 1, shade: 0.03,
      });
    });
  }
}
