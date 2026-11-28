// Busbars and feeds of the panel drawing (PanelPainter): the row busbars with their teeth, the
// shared RCD sections, jumpers and brackets, the input feeds and trunks (one and three phases),
// the master switch outputs; and the wire itself

import { palette } from "@/shared/palette";
import type { PanelData } from "@/shared/types";
import { clip, SCREW, text, type Pen } from "./catalog";
import { BACKUP, busBridges, busSegments, CHAIN, MODULE, rcdBlocks, rcdOf, termX, type BusRun, type PanelLayout, type Placed,
         type RcdHead, type Row } from "./layout";
import { approach, BELOW, BELOW3, BRACKET, BRACKET_TEXT, BUS3, COMB, INPUT_WIRE, INSIDE_HALO, L_COMB, MASTER, MASTER_BELOW, N, N_COMB, N_COMB_3, PHASE, PHASE_BAR, PHASES, RCD_SIDE, RCD_WIRE, RESERVE, TRUNK, TRUNK3, WIRE } from "./style";

export class PanelWiring {
  // Group → its shared RCD
  protected readonly of: Map<string, string>;

  constructor(protected readonly ctx: CanvasRenderingContext2D, protected readonly lay: PanelLayout,
              protected readonly data: PanelData, protected readonly language?: string) {
    this.of = rcdOf(data.devices);
  }

  // Busbars of a group row above the devices: phase (main and backup in sections), teeth into
  // the top terminal of the first module; RCBOs also get a neutral one, one per row, teeth into
  // the second module (N)
  protected combs(placed: Placed[], row: Row) {
    const lY = row.devTop - L_COMB, nY = row.devTop - (this.three ? N_COMB_3 : N_COMB);
    if (row.kind === "double" && placed.length) {
      for (const p of placed) this.tooth(N, p.x + p.w - MODULE / 2, nY, p.y + SCREW);
      const last = placed[placed.length - 1];
      this.bar(N, placed[0].x + 3, last.x + last.w - 3, nY);
    }
    // A section per run: the rail busbar is cut under an RCD block, the block has its own
    // section (from its left edge: the jumper from the RCD comes up there), of the RCD phase
    for (const run of row.runs) {
      const x0 = run.x0 + (run.rcd ? 1 : 3), x1 = run.x1 - 3;
      if (this.three && !run.reserve) {  // three phase busbars, a device takes its own
        const own = run.rcd ? this.rcdPhases(run.rcd) : [0, 1, 2];
        for (const k of own) this.bar(PHASE[PHASES[k]], x0, x1, row.devTop - BUS3[k], PHASE_BAR);
        for (const p of run.devs) this.phaseTeeth(p, row);
        continue;
      }
      const color = run.master ? MASTER : run.reserve ? RESERVE : COMB;
      this.bar(color, x0, x1, lY);
      for (const p of run.devs) this.tooth(color, p.x + MODULE / 2, lY, p.y + SCREW);
    }
  }

  // Phases of a shared RCD (indexes in PHASES): its own, all three for a 3P one; one phase: L1
  protected rcdPhases(id: string): number[] {
    const ph = this.data.devices.find((d) => d.id === id)?.phase;
    if (!this.three) return [0];
    return ph === "3P" ? [0, 1, 2] : [Math.max(0, PHASES.indexOf((ph ?? "L1") as typeof PHASES[number]))];
  }

  // Wire colour and busbar level of phase k on a section: three phases — the phase busbar
  // (the backup bus keeps one), one phase — the trunk colour of the bus
  protected busLevel(run: BusRun, row: Row, k: number): { color: string; y: number } {
    if (this.three && !run.reserve) return { color: PHASE[PHASES[k]], y: row.devTop - BUS3[k] };
    return { color: run.master ? MASTER : run.reserve ? RESERVE : INPUT_WIRE, y: row.devTop - L_COMB };
  }

  // Shared RCD blocks of every rail: jumpers of the rail busbar over the blocks, the feed of each
  // block section from its RCD, the bracket with the RCD name
  protected rcdWires(pen: Pen) {
    const l = this.lay;
    l.rows.forEach((row, r) => {
      if (!row.rcd) return;
      const head = row.rcd, ps = l.placed.filter((p) => p.row === r);
      for (const [a, b] of busBridges(row.runs)) {
        const phases = this.three && !a.reserve ? [0, 1, 2] : [0];
        phases.forEach((k, m) => {
          const { color, y } = this.busLevel(a, row, k), up = row.devTop - (head.bridge[m] ?? head.bridge[0]);
          const from = a.x1 - 7 - 2 * m, to = b.x0 + 5 + 2 * m;
          this.wire(color, [[from, y], [from, up], [to, up], [to, y]], undefined, RCD_WIRE);
        });
      }
      for (const run of row.runs) if (run.rcd) this.rcdFeed(run, row, r, head);
      for (const b of rcdBlocks(row.runs, ps)) this.bracket(pen, b, row, head);
    });
  }

  // From the RCD output into its section: L from the bottom terminal of each pole, below the
  // device to the side of the section and up into its busbar (the left pole the lowest and the
  // furthest right: no crossings); N from the last module over the device bottom edge, up along
  // the section edge to its own lane and over the section (a tooth into a 1P+N breaker). The RCD
  // on another rail: both go down to that rail along lanes of their own (layout.rcdHead)
  protected rcdFeed(run: BusRun, row: Row, r: number, head: RcdHead) {
    const q = this.lay.placed.find((p) => p.dev.id === run.rcd);
    if (!q) return;
    const own = q.row === r, qRow = this.lay.rows[q.row];
    const from = q.y + q.h - SCREW, nY = row.devTop - head.n;
    const phases = this.rcdPhases(q.dev.id), n = phases.length;
    phases.forEach((k, m) => {
      const j = n - 1 - m, { color, y } = this.busLevel(run, row, k);
      const tx = q.x + ((q.dev.phase === "3P" ? m : 0) + 0.5) * MODULE;
      const vx = run.x0 + RCD_SIDE.x + RCD_SIDE.step * j;
      const hy = own ? qRow.gutterTop + RCD_SIDE.l + RCD_SIDE.lStep * j : row.devTop - head.tornL!;
      this.wire(color, [[tx, from], [tx, hy], [vx, hy], [vx, y]], undefined, RCD_WIRE);
    });
    const nx = q.x + q.w - MODULE / 2;
    const path: [number, number][] = own
      ? [[nx, from], [nx, qRow.gutterTop - RCD_SIDE.n], [run.x0 - RCD_SIDE.x, qRow.gutterTop - RCD_SIDE.n], [run.x0 - RCD_SIDE.x, nY]]
      : [[nx, from], [nx, row.devTop - head.tornN!], [run.x0 + 4, row.devTop - head.tornN!], [run.x0 + 4, nY]];
    this.wire(N, [...path, [run.x1 - 3, nY]], undefined, RCD_WIRE);
    for (const p of run.devs) if (p.dev.model.modules >= 2) this.tooth(N, p.x + p.w - MODULE / 2, nY, p.y + SCREW);
  }

  // Bracket over an RCD block (the RCD and its sections on this rail) with "QD1 · title" inline,
  // cut to the bracket width: it never reaches the next block
  protected bracket(pen: Pen, b: { rcd: string; x0: number; x1: number }, row: Row, head: RcdHead) {
    const { ctx } = pen, y = row.devTop - head.bracket, x0 = b.x0 + 1, x1 = b.x1 - 1;
    const rcd = this.data.devices.find((d) => d.id === b.rcd);
    const label = clip(pen, rcd?.title ? `${b.rcd} · ${rcd.title}` : b.rcd, x1 - x0 - 6, BRACKET_TEXT);
    ctx.font = `${BRACKET_TEXT}px ${pen.font}`;
    const end = x0 + 2.5 + ctx.measureText(label).width + 1;
    ctx.save();
    ctx.strokeStyle = BRACKET; ctx.lineWidth = 0.6; ctx.lineCap = "butt"; ctx.lineJoin = "miter";
    ctx.beginPath();
    ctx.moveTo(x0, y + 1); ctx.lineTo(x0, y); ctx.lineTo(x0 + 1.5, y);
    ctx.moveTo(Math.min(end, x1), y); ctx.lineTo(x1, y); ctx.lineTo(x1, y + 1);
    ctx.stroke();
    ctx.restore();
    text(pen, label, x0 + 2.5, y, BRACKET_TEXT, BRACKET, "left");
  }

  // Busbar of the shared devices after the main switch and relay (surge protector, ATS input I,
  // inverter feed, master switch contactor of the main bus); the inverter output is not fed
  // from the grid, nor is the backup bus contactor
  protected commonComb(placed: Placed[], row: Row) {
    const xs = placed.filter((p) => !CHAIN.has(p.dev.kind) && p.dev.kind !== "output"
      && !(p.dev.kind === "contactor" && p.dev.reserve));
    if (!xs.length) return;
    const lY = row.devTop - L_COMB, color = COMB;
    const last = xs[xs.length - 1];
    if (this.three) {
      PHASES.forEach((ph, k) => this.bar(PHASE[ph], xs[0].x - 2 * k, last.x + MODULE / 2 + 2, row.devTop - BUS3[k], PHASE_BAR));
      for (const p of xs) this.phaseTeeth(p, row);
      return;
    }
    this.bar(color, xs[0].x + 3, last.x + MODULE / 2 + 2, lY);
    for (const p of xs) this.tooth(color, p.x + MODULE / 2, lY, p.y + SCREW);
  }

  // Teeth from the phase busbars into the top terminals: a 3P device (or a 3P+N surge protector)
  // takes all three into its first modules, any other the one of its phase
  protected phaseTeeth(p: Placed, row: Row) {
    const all = p.dev.phase === "3P" || (!p.dev.phase && p.dev.kind === "spd");
    const phases = all ? [0, 1, 2] : [Math.max(0, PHASES.indexOf((p.dev.phase ?? "L1") as typeof PHASES[number]))];
    phases.forEach((k, m) => {
      const x = p.x + ((all ? m : 0) + 0.5) * MODULE;
      this.tooth(PHASE[PHASES[k]], x, row.devTop - BUS3[k], p.y + SCREW);
    });
  }

  protected get three() { return this.data.phases === 3; }

  protected bar(color: string, x0: number, x1: number, y: number, width = 3) {
    const { ctx } = this;
    ctx.strokeStyle = color; ctx.lineWidth = width; ctx.lineCap = "butt";
    ctx.beginPath(); ctx.moveTo(x0, y); ctx.lineTo(x1, y); ctx.stroke();
  }

  protected tooth(color: string, x: number, y0: number, y1: number) {
    const { ctx } = this;
    ctx.strokeStyle = color; ctx.lineWidth = 2;
    ctx.beginPath(); ctx.moveTo(x, y0); ctx.lineTo(x, y1); ctx.stroke();
  }

  // Wire with an underlay in the background colour, so a crossing shows which is on top; inside
  // the enclosure the underlay is light (the interior is light in any theme), outside it is the
  // paper colour; stripe adds stripes of a second colour (PE)
  protected wire(color: string, pts: [number, number][], stripe?: string, width = WIRE) {
    const { ctx } = this, boxes = [this.lay.box, ...[this.lay.dc, this.lay.led].flatMap((b) => (b ? [b.box] : []))];
    ctx.lineJoin = "round"; ctx.lineCap = "round";
    ctx.beginPath();
    tracePath(ctx, pts);
    // A thin wire's underlay is narrower, so in a bundle it does not cover its neighbours
    ctx.strokeStyle = palette.paper || "#ffffff"; ctx.lineWidth = width + Math.min(1.6, width * 0.4); ctx.stroke();
    ctx.save();
    const clip = new Path2D();
    for (const b of boxes) clip.roundRect(b.x, b.y, b.w, b.h, 6);
    ctx.clip(clip);
    ctx.strokeStyle = INSIDE_HALO; ctx.stroke();
    ctx.restore();
    ctx.strokeStyle = color; ctx.lineWidth = width; ctx.stroke();
    if (stripe) {
      ctx.save();
      ctx.setLineDash([5, 5]); ctx.lineCap = "butt";
      ctx.strokeStyle = stripe; ctx.stroke();
      ctx.restore();
    }
  }

  // Power distribution in the panel. Under the shared devices: main switch → relay via the
  // bottom terminals; from the output of the last of them (phase in the first module for the
  // main switch, the last module for the relay) into the shared busbar and as a trunk along the
  // left wall to the phase busbars of the group rows; from the ATS output, a backup trunk to the
  // backup sections (entering above the busbar); input N along the wall to the N terminal block,
  // with branches to the RCBO neutral busbars
  protected feeds() {
    if (this.three) { this.feeds3(); return; }
    const l = this.lay, rows = l.rows;
    const common = l.placed.filter((p) => rows[p.row].kind === "common");
    const below = (p: Placed, k: keyof typeof BELOW) => rows[p.row].gutterTop + BELOW[k];
    const bottom = (p: Placed, x: number): [number, number] => [x, p.y + p.h - SCREW];
    const chain = common.filter((p) => CHAIN.has(p.dev.kind));
    chain.slice(1).forEach((q, k) => {
      const p = chain[k], out = p.x + MODULE / 2, into = q.x + MODULE / 2;
      this.wire(INPUT_WIRE, [bottom(p, out), [out, below(p, "chain")], [into, below(p, "chain")], bottom(q, into)]);
    });
    const comb = (reserve: boolean) => rows.flatMap((row, r) => row.kind === "common" ? [] :
      busSegments(l.placed.filter((p) => p.row === r), this.of).filter((s) => s[2] === reserve && !s[3])
        .map((s) => ({ row, x: s[0] + 3 })));
    const src = chain[chain.length - 1];
    if (src) {
      const out = src.dev.kind === "input" ? src.x + MODULE / 2 : src.x + src.w - MODULE / 2;
      const first = common.find((p) => !CHAIN.has(p.dev.kind));
      if (first) {
        const y = below(src, "chain"), top = rows[first.row].devTop - L_COMB;
        this.wire(INPUT_WIRE, [bottom(src, out), [out, y], [first.x, y], [first.x, top], [first.x + 3, top]]);
      }
      const y = below(src, "main");
      for (const t of comb(false)) {
        // Something left of the section (an RCD block from the rail above): over it on a lane of its own
        const top = t.row.devTop - L_COMB, over = t.row.rcd?.entry[0];
        const into: [number, number][] = over === undefined ? [[TRUNK.main, top], [t.x, top]]
          : [[TRUNK.main, t.row.devTop - over], [t.x, t.row.devTop - over], [t.x, top]];
        this.wire(INPUT_WIRE, [bottom(src, out), [out, y], [TRUNK.main, y], ...into]);
      }
    }
    const backup = common.find((p) => BACKUP.has(p.dev.kind));
    if (backup) {
      const out = backup.x + MODULE / 2, y = below(backup, "reserve");
      for (const t of comb(true)) {
        const a = approach(t.row), top = t.row.devTop - L_COMB;
        this.wire(RESERVE, [bottom(backup, out), [out, y], [TRUNK.reserve, y], [TRUNK.reserve, a], [t.x, a], [t.x, top]]);
      }
    }
    this.masterFeeds(backup ? bottom(backup, backup.x + MODULE / 2) : null, below(backup ?? common[0], "reserve"));
    this.neutral(chain.find((p) => p.dev.kind === "input"), BELOW.n, N_COMB);
  }

  // Input N along the wall to the N terminal block, branches to the RCBO neutral busbars
  protected neutral(qs: Placed | undefined, lane: number, comb: number) {
    if (!qs) return;
    const l = this.lay;
    const nx = qs.x + qs.w - MODULE / 2, y = l.rows[qs.row].gutterTop + lane, nIn = termX(l.n, 0), over = l.n.y - 6;
    this.wire(N, [[nx, qs.y + qs.h - SCREW], [nx, y], [TRUNK.n, y], [TRUNK.n, over], [nIn, over], [nIn, l.n.y + 6]]);
    l.rows.forEach((row, r) => {
      const first = l.placed.find((p) => p.row === r);
      if (row.kind !== "double" || !first) return;
      const nY = row.devTop - comb;
      this.wire(N, [[TRUNK.n, nY], [first.x + 3, nY]]);
    });
  }

  // Three phases: main switch pole k → relay KV(k+1) through the bottom terminals; from each
  // relay output a lane of its own to the shared busbar of its phase (right) and to the trunk
  // of its phase along the left wall, from there into that busbar above every group rail; the
  // backup trunk from the ATS as on one phase. Without relays the poles of the main switch feed
  // the lanes directly
  protected feeds3() {
    const l = this.lay, rows = l.rows;
    const common = l.placed.filter((p) => rows[p.row].kind === "common");
    const below = (p: Placed, y: number) => rows[p.row].gutterTop + y;
    const bottom = (p: Placed, x: number): [number, number] => [x, p.y + p.h - SCREW];
    const qs = common.find((p) => p.dev.kind === "input");
    const relays = common.filter((p) => p.dev.kind === "relay");
    const first = common.find((p) => !CHAIN.has(p.dev.kind) && p.dev.kind !== "output");
    PHASES.forEach((ph, k) => {
      const color = PHASE[ph];
      const relay = relays.find((p) => p.dev.phase === ph);
      let src: [number, number] | null = qs ? bottom(qs, qs.x + (k + 0.5) * MODULE) : null;
      if (qs && relay && src) {
        const into = relay.x + MODULE / 2, y = below(qs, BELOW3.chain[k]);
        this.wire(color, [src, [src[0], y], [into, y], bottom(relay, into)]);
        src = bottom(relay, relay.x + relay.w - MODULE / 2);
      }
      if (!src || !qs) return;
      const y = below(qs, BELOW3.main[k]);
      if (first) {
        const x = first.x - 2 * k, top = rows[first.row].devTop - BUS3[k];
        this.wire(color, [src, [src[0], y], [x, y], [x, top]]);
      }
      for (const row of rows) {
        if (row.kind === "common") continue;
        const r = rows.indexOf(row);
        const seg = busSegments(l.placed.filter((p) => p.row === r), this.of).find((s) => !s[2]);
        if (!seg) continue;
        const top = row.devTop - BUS3[k], over = row.rcd?.entry[k];
        const into: [number, number][] = over === undefined ? [[TRUNK3[k], top], [seg[0] + 3, top]]
          : [[TRUNK3[k], row.devTop - over], [seg[0] + 3 + 2 * k, row.devTop - over], [seg[0] + 3 + 2 * k, top]];
        this.wire(color, [src, [src[0], y], [TRUNK3[k], y], ...into]);
      }
    });
    const backup = common.find((p) => BACKUP.has(p.dev.kind));
    if (backup) {
      const out = backup.x + MODULE / 2, y = below(backup, BELOW3.reserve);
      rows.forEach((row, r) => {
        if (row.kind === "common") return;
        const seg = busSegments(l.placed.filter((p) => p.row === r), this.of).find((s) => s[2]);
        if (!seg) return;
        const a = approach(row), top = row.devTop - L_COMB;
        this.wire(RESERVE, [bottom(backup, out), [out, y], [TRUNK.reserve, y], [TRUNK.reserve, a], [seg[0] + 3, a], [seg[0] + 3, top]]);
      });
    }
    if (common.length) {
      this.masterFeeds(backup ? bottom(backup, backup.x + MODULE / 2) : null, below(backup ?? common[0], BELOW3.reserve));
    }
    this.neutral(qs, BELOW3.n, N_COMB_3);
  }

  // Master switch contactors: KM2 takes the grid from the shared busbar (commonComb); KM3 takes
  // the backup bus from the ATS (or switch) output, from below (a contactor may be fed either
  // way), along the backup lane. From the output of each (its last module), a lane of its own
  // and a trunk along the left wall into its busbar sections; one trunk on three phases too
  // (a schematic: the phase busbars of the section show the phases)
  protected masterFeeds(backupOut: [number, number] | null, backupLane: number) {
    const l = this.lay, rows = l.rows;
    const lanes = MASTER_BELOW[this.three ? 3 : 1];
    const bottom = (p: Placed, x: number): [number, number] => [x, p.y + p.h - SCREW];
    for (const reserve of [false, true]) {
      const km = l.placed.find((p) => p.dev.kind === "contactor" && !!p.dev.reserve === reserve);
      if (!km) continue;
      if (reserve && backupOut) {
        const into = km.x + MODULE / 2;
        this.wire(RESERVE, [backupOut, [backupOut[0], backupLane], [into, backupLane], bottom(km, into)]);
      }
      const out = km.x + km.w - MODULE / 2, y = rows[km.row].gutterTop + lanes[reserve ? 1 : 0];
      const trunk = reserve ? TRUNK.rmaster : TRUNK.master;
      rows.forEach((row, r) => {
        if (row.kind === "common") return;
        const seg = busSegments(l.placed.filter((p) => p.row === r), this.of).find((s) => s[2] === reserve && s[3]);
        if (!seg) return;
        const a = approach(row) + (reserve ? 2 : 0), top = row.devTop - L_COMB;
        this.wire(MASTER, [bottom(km, out), [out, y], [trunk, y], [trunk, a], [seg[0] + 3, a], [seg[0] + 3, top]]);
      });
    }
  }
}

// The polyline as the current canvas path
export function tracePath(ctx: CanvasRenderingContext2D, pts: [number, number][]) {
  pts.forEach(([x, y], k) => (k ? ctx.lineTo(x, y) : ctx.moveTo(x, y)));
}
