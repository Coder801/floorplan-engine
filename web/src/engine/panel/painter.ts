// The panel drawing on the current canvas transform, in panel mm: devices on their rails,
// busbars, feeds and group wires, the input, the inverter and the battery box. Power from the
// top: main switch → relay with a jumper on the bottom terminals; from the relay output, the
// shared device busbar and trunks along the left wall to the row busbars (main; backup from the
// ATS; N from the N input to the N terminal block and branches to the neutral busbars). A group
// wire is a thin line in the group colour from the bottom terminal into a bundle under the rail,
// as a bundle to the right wall, and past the enclosure at an angle to its label; L, N, PE input
// from the top, PE terminal block at the top and N at the bottom of the enclosure. A hybrid
// inverter gets a battery box: battery and solar string wires go up into the inverter's BAT and
// PV inputs, the battery sits under the box. LED supplies in the panel stand in a box of their
// own under it: the feed from the group breaker comes from the top (a tag in the group colour),
// the 12 V line goes from the bottom terminal in the group colour to its label.
// Three phases (data.phases 3): L1, L2, L3 and N from the top into the 3P+N main switch, a jumper
// per phase into its relay (KV1–KV3), from each relay a trunk of its own along the left wall;
// above every rail three thin phase busbars, a device takes the one of its phase (a 3P device
// all three); the backup bus keeps one phase.
// A shared RCD (QD1…) cuts the rail busbar: over its breakers a busbar section of its own, fed by
// a jumper from the RCD output (bottom terminal L, around the RCD side up into the section), N
// from the output as a wire of its own above the section; the rail busbar jumps over the block,
// the block gets a bracket "QD1 · title" above. A block split between rails: a section on each,
// the jumpers from the RCD go down to the next rail. Three phases: the section is the RCD phase.

import { cableMark } from "@/shared/cable";
import type { PanelData, PanelLedLine } from "@/shared/types";
import { clip, plate, rendererFor, SCREW, text, type Pen } from "./catalog";
import { busSegments, groupPath, LABELS, MODULE, STUB, termX, type Placed } from "./layout";
import { batteryCabinet, enclosureBox, inverterBody, LABEL, rail, terminalBlock } from "./parts";
import { BELOW, BELOW3, CORE, DC_MINUS, DC_PLUS, DROP_BAD, GROUP_WIRE, ID, INPUT_WIRE, MASTER, N, N_BODY, PE, PE_BODY, PE_STRIPE, PE_TRUNK, PHASE, PHASES, RESERVE, THICK_WIRE, TITLE, TRUNK, WIRE } from "./style";
import { PanelWiring } from "./wiring";

export { TITLE, WIRE } from "./style";
export { tracePath } from "./wiring";

export class PanelPainter extends PanelWiring {
  // Devices, wires, the input and the inverter; the highlight on top is PanelView's
  paint(pen: Pen) {
    const l = this.lay, d = this.data;
    const enc = l.enclosure;
    text(pen, `${d.texts.title} · ${enc.title} · ${d.totals.modules}/${enc.rows * enc.per_row} DIN`,
         0, -TITLE, TITLE, pen.ink, "left");

    const b = l.box;
    enclosureBox(pen, b, enc);
    terminalBlock(pen, l.pe, "PE", PE_BODY, l.terminals);
    terminalBlock(pen, l.n, "N", N_BODY, l.terminals);

    const byId = new Map(l.placed.map((p) => [p.dev.id, p]));
    for (const y of l.rails) rail(pen, b.x + 12, b.x + b.w - 12, y);  // including empty ones
    l.rows.forEach((row, r) => {
      const placed = l.placed.filter((p) => p.row === r);
      for (const [x0, x1, reserve, master] of busSegments(placed)) {
        if (master) this.frame(pen, x0, x1, row.top + (reserve ? 2 : 0), row.gutterTop + (reserve ? 2 : 4), MASTER, d.texts.master ?? "", reserve);
        else if (reserve) this.frame(pen, x0, x1, row.top, row.gutterTop + 4, RESERVE, d.texts.reserve);
      }
      for (const p of placed) this.device(pen, p);
      if (row.kind === "common") this.commonComb(placed, row);
      else this.combs(placed, row);
    });
    this.feeds();
    this.rcdWires(pen);
    for (const p of l.placed) this.outWire(pen, p);

    // Input from the top: L and N into the main switch, PE into the input terminal of the PE block
    const qs = byId.get("QS1");
    const peX = termX(l.pe, 0);
    this.wire(PE, [[peX, 0], [peX, l.pe.y + 6]], PE_STRIPE);
    if (qs) {
      const nx = qs.x + qs.w - MODULE / 2;
      const phases = this.three ? PHASES : (["L1"] as const);
      phases.forEach((ph, k) => {
        const lx = qs.x + (k + 0.5) * MODULE;
        this.wire(PHASE[ph], [[lx, 0], [lx, qs.y + SCREW]]);
      });
      this.wire(N, [[nx, 0], [nx, qs.y + SCREW]]);
      text(pen, d.texts.grid, nx + 6, 12, LABEL, pen.ink, "left");
    }
    if (l.external && d.external) this.external(pen, byId);
    if (l.led && d.led) this.ledBox(pen);
  }

  // LED supplies box under the panel: the title, the enclosure and the supplies; from the top
  // terminal a feed wire out of the box to the tag of its group breaker, from the bottom one the
  // 12 V line into the bundle, through the right wall and on to its label
  protected ledBox(pen: Pen) {
    const led = this.lay.led!, data = this.data.led!;
    const enc = led.enclosure, right = led.box.x + led.box.w;
    const used = data.devices.reduce((s, d) => s + d.model.modules, 0);
    text(pen, `${data.texts.title} · ${enc.title} · ${used}/${enc.rows * enc.per_row} DIN`,
         led.box.x, led.title, TITLE, pen.ink, "left");
    enclosureBox(pen, led.box, enc);
    for (const y of led.rails) rail(pen, led.box.x + 12, right - 12, y);
    for (const p of led.placed) {
      this.device(pen, p);
      const ln = this.ledLine(p.dev.id);
      if (!ln || p.lane === null) continue;
      const color = ln.color || pen.ink, cx = p.x + MODULE / 2;
      this.wire(color, [[cx, p.y + SCREW], [cx, led.feed + 4]], undefined, GROUP_WIRE);
      text(pen, ln.group, cx, led.feed, 5, color);
      const pts: [number, number][] = [[cx, p.y + p.h - SCREW], [cx, p.lane], [right + STUB, p.lane]];
      if (p.label !== null) pts.push([this.lay.labelX - 3, p.label]);
      this.wire(color, pts, undefined, GROUP_WIRE);
      if (p.label !== null) this.ledLabel(pen, p, ln, color);
    }
  }

  protected ledLine(id: string): PanelLedLine | undefined {
    return this.data.led?.lines.find((ln) => ln.device === id);
  }

  // "G1  Подсветка кухни — Кухня · лента 5 м* · 72 Вт* · 2×2,5 · 12,4 м · ΔU 3,2 %": what it lights in ink,
  // the rest in the group colour, a voltage drop above the limit in red
  protected ledLabel(pen: Pen, p: Placed, ln: PanelLedLine, color: string) {
    const { ctx } = pen, texts = this.data.led!.texts;
    const dec = (x: number) => String(x).replace(".", ",");
    const star = (b: boolean) => (b ? "*" : "");
    const parts = [
      texts.strip.replace("{m}", dec(ln.metres)) + star(ln.metres_assumed),
      `${dec(ln.power)} Вт${star(ln.power_assumed)}`,
      ...(ln.cable ? [cableMark(ln.cable)] : []),
      ...(ln.length !== undefined ? [`${dec(ln.length)} м`] : []),
    ];
    const tail = ` · ${parts.join(" · ")}`;
    const drop = ln.drop !== undefined ? ` · ΔU ${dec(ln.drop)} %` : "";
    ctx.font = `${LABEL}px ${pen.font}`;
    const room = LABELS - 8 - ctx.measureText(tail + drop).width;
    const lead = clip(pen, `${p.dev.id}  ${ln.title ?? ln.point}`, room, LABEL);
    const x = this.lay.labelX + 1;
    ctx.fillStyle = color;
    ctx.beginPath(); ctx.arc(this.lay.labelX - 3, p.label!, 1.4, 0, 2 * Math.PI); ctx.fill();
    text(pen, lead, x, p.label!, LABEL, pen.ink, "left");
    ctx.font = `${LABEL}px ${pen.font}`;
    const at = x + ctx.measureText(lead).width;
    text(pen, tail, at, p.label!, LABEL, color, "left");
    ctx.font = `${LABEL}px ${pen.font}`;
    if (drop) text(pen, drop, at + ctx.measureText(tail).width, p.label!, LABEL, ln.drop_ok === false ? DROP_BAD : color, "left");
  }

  protected device(pen: Pen, p: Placed) {
    const { ctx } = pen, dev = p.dev;
    rendererFor(dev)(pen, dev, p);
    // Marking on the cover plate: the designation on the group colour, like its lines on the
    // sheets; an LED supply takes the colour of the group that feeds it
    const color = (dev.group && this.data.groups[dev.group]?.color) || this.ledLine(dev.id)?.color || null;
    const t = plate(p);
    if (color) { ctx.fillStyle = color; ctx.fillRect(t.x, t.y, t.w, t.h); }
    // Narrow plate: first drop the "*" (the assumption shows in the group label), then go smaller
    ctx.font = `${ID}px ${pen.font}`;
    const id = dev.assumed && ctx.measureText(dev.id + "*").width <= t.w ? dev.id + "*" : dev.id;
    const size = Math.min(ID, (ID * t.w) / ctx.measureText(id).width);
    text(pen, id, t.x + t.w / 2, t.y + t.h / 2 + 0.2, size, color && dark(color) ? "#ffffff" : "#1e1e1e");
    if (dev.kind === "spd") {  // surge protector to the PE block
      // Up along the left wall and through the gap under the terminal block: never crosses the group lanes
      const pe = this.lay.pe, cx = p.x + p.w / 2, x = termX(pe, 1);
      const y = this.lay.rows[p.row].gutterTop + (this.three ? BELOW3.spd : BELOW.spd);
      const band = pe.y + pe.h + 6, side = TRUNK.spd;
      this.wire(PE, [[cx, p.y + p.h - SCREW], [cx, y], [side, y], [side, band], [x, band], [x, pe.y + pe.h - 6]],
                PE_STRIPE);
    }
  }

  // Group wire: a thin line in the group colour along the bundle (groupPath), the label in the
  // column on the right. Inverter feed: L and N along the same lane, then on to the inverter (external)
  protected outWire(pen: Pen, p: Placed) {
    if (p.lane === null) return;
    const g = p.dev.group ? this.data.groups[p.dev.group] : undefined;
    const cx = p.x + MODULE / 2, right = this.lay.box.x + this.lay.box.w, from = p.y + p.h - SCREW;
    if (!g) {  // inverter feed 2P
      const nx = p.x + 1.5 * MODULE;
      this.wire(N, [[nx, from], [nx, p.lane + CORE], [right, p.lane + CORE]]);
      this.wire(INPUT_WIRE, [[cx, from], [cx, p.lane], [right, p.lane]]);
      return;
    }
    const color = g.color || pen.ink;
    const pts = groupPath(this.lay, p);
    this.wire(color, pts, undefined, Math.min(GROUP_WIRE, this.lay.rows[p.row].pitch * 0.7));
    if (p.label === null) return;
    const { ctx } = pen, [ex, ey] = pts[pts.length - 1];
    ctx.fillStyle = color;
    ctx.beginPath(); ctx.arc(ex, ey, 1.4, 0, 2 * Math.PI); ctx.fill();
    // "QF6 Освітлення — Санвузол · 3x1.5 · 0,50 кВт* · L2": the purpose in ink, cable, power and
    // the phase (three phases) in the group colour
    const phase = g.phase ? ` · ${g.phase}` : "";
    const tail = ` · ${g.cable || "—"}${g.cable_assumed ? "*" : ""} · ${(g.power / 1000).toFixed(2).replace(".", ",")} кВт${g.assumed ? "*" : ""}${phase}`;
    ctx.font = `${LABEL}px ${pen.font}`;
    const room = LABELS - 8 - ctx.measureText(tail).width;
    const lead = clip(pen, `${p.dev.id}  ${g.purpose}`, room, LABEL);
    const x = this.lay.labelX + 1;
    text(pen, lead, x, p.label, LABEL, pen.ink, "left");
    ctx.font = `${LABEL}px ${pen.font}`;
    text(pen, tail, x + ctx.measureText(lead).width, p.label, LABEL, color, "left");
  }

  // Dashed frame around a bus section with its name above: the backup bus, or the groups behind
  // the master switch (inside a backup frame, its name on the right)
  protected frame(pen: Pen, x0: number, x1: number, y0: number, y1: number, color: string, label: string, right = false) {
    const { ctx } = pen;
    ctx.save();
    ctx.setLineDash([6, 4]);
    ctx.strokeStyle = color; ctx.lineWidth = 1.2;
    ctx.strokeRect(x0 - 4, y0, x1 - x0 + 8, y1 - y0);
    ctx.restore();
    if (right) text(pen, label, x1 + 2, y0 - 2.8, 4.5, color, "right");
    else text(pen, label, x0 - 2, y0 - 2.8, 4.5, color, "left");
  }

  // Inverter or generator plug right of the labels; five wires from the bottom, no crossings:
  // GRID L, N from the inverter feed along its lane; LOAD L, N through the gap left of the
  // inverter and above the ATS row into input II (the last two modules); PE as a trunk along the
  // right wall into the last terminal of the PE block
  protected external(pen: Pen, byId: Map<string, Placed>) {
    const e = this.lay.external!, x = this.data.external!;
    const t = inverterBody(pen, e, x);
    const right = this.lay.box.x + this.lay.box.w, bottom = e.y + e.h;
    const feed = x.feed ? byId.get(x.feed) : undefined;
    if (feed && feed.lane !== null && t.gridL !== null && t.gridN !== null) {
      this.wire(N, [[right, feed.lane + CORE], [t.gridN, feed.lane + CORE], [t.gridN, bottom]]);
      this.wire(INPUT_WIRE, [[right, feed.lane], [t.gridL, feed.lane], [t.gridL, bottom]]);
    }
    const to = byId.get(x.to);
    if (to) {
      const top = this.lay.rows[to.row].top;
      const xl = to.x + to.w - 1.5 * MODULE, xn = to.x + to.w - MODULE / 2;
      this.wire(N, [[t.loadN, bottom], [t.loadN, bottom + 8], [e.x - 14, bottom + 8], [e.x - 14, top + 7],
                    [xn, top + 7], [xn, to.y + SCREW]]);
      this.wire(RESERVE, [[t.loadL, bottom], [t.loadL, bottom + 4], [e.x - 10, bottom + 4], [e.x - 10, top + 3],
                          [xl, top + 3], [xl, to.y + SCREW]]);
      const sw = x.switch && x.switch !== x.to ? byId.get(x.switch) : undefined;
      if (sw) this.outputJumper(to, sw);
    }
    // PE goes up along the right wall of the panel to the last terminal of the PE block
    const pe = this.lay.pe, last = termX(pe, this.lay.terminals), peY = pe.y + pe.h + 4;
    const trunk = right - PE_TRUNK, y = bottom + 12;
    this.wire(PE, [[t.pe, bottom], [t.pe, y], [trunk, y], [trunk, peY], [last, peY], [last, pe.y + pe.h - 6]],
              PE_STRIPE);
    if (this.lay.dc && this.data.dc && t.glands) this.dcBox(pen, bottom, t.glands);
  }

  // Battery box: enclosure and devices; from the top terminals up along their own lanes and left
  // into the inverter inputs (battery into BAT+ and BAT−, a solar string as a pair into its PV
  // input); from the bottom terminals of the battery breaker, cables to the battery, solar
  // strings go down and right to their label; a string's surge protector is jumpered to its
  // breaker terminals, PE goes down to its mark
  protected dcBox(pen: Pen, invBottom: number, glands: { bat: [number, number]; pv: number[] }) {
    const dc = this.lay.dc!, data = this.data.dc!;
    const enc = dc.enclosure;
    const used = data.devices.reduce((s, d) => s + d.model.modules, 0);
    // Label under the battery: wires to the inverter run above the enclosure, to the battery and panels below it
    text(pen, `${data.texts.title} · ${enc.title} · ${used}/${enc.rows * enc.per_row} DIN`,
         dc.battery.x, dc.battery.y + dc.battery.h + 8, LABEL, pen.ink, "left");
    enclosureBox(pen, dc.box, enc);
    for (const y of dc.rails) rail(pen, dc.box.x + 12, dc.box.x + dc.box.w - 12, y);
    for (const p of dc.placed) this.device(pen, p);
    const poles = (p: Placed) => [p.x + MODULE / 2, p.x + p.w - MODULE / 2];  // "+" and "−"
    // Up to the inverter: in order left to right, the right-hand wire gets the higher lane
    const ups: { x: number; y: number; to: number; color: string; width: number }[] = [];
    const battery = dc.placed.find((p) => p.dev.kind === "dc_battery");
    const strings = dc.placed.filter((p) => p.dev.kind === "dc_breaker");
        if (battery) {
      const [xp, xm] = poles(battery);
      ups.push({ x: xp, y: battery.y + SCREW, to: glands.bat[0], color: DC_PLUS, width: THICK_WIRE });
      ups.push({ x: xm, y: battery.y + SCREW, to: glands.bat[1], color: DC_MINUS, width: THICK_WIRE });
    }
    strings.forEach((p, k) => {
      const [xp, xm] = [p.x + MODULE / 2, p.x + 1.5 * MODULE], g = glands.pv[k] ?? glands.pv[0];
      ups.push({ x: xp, y: p.y + SCREW, to: g - 1.5, color: DC_PLUS, width: WIRE });
      ups.push({ x: xm, y: p.y + SCREW, to: g + 1.5, color: DC_MINUS, width: WIRE });
    });
    ups.forEach((u, k) => {
      const lane = dc.lanes[k];
      this.wire(u.color, [[u.x, u.y], [u.x, lane], [u.to, lane], [u.to, invBottom]], undefined, u.width);
    });
    // String surge protector: jumpers to the string breaker terminals, PE down to its mark
    dc.placed.filter((p) => p.dev.kind === "dc_spd").forEach((f, k) => {
      const q = strings[k];
      if (q) {
        const y = f.y + SCREW;
        this.wire(DC_MINUS, [[f.x + 1.5 * MODULE, y], [f.x + 1.5 * MODULE, y - 13], [q.x + 1.5 * MODULE, y - 13]], undefined, 1.2);
        this.wire(DC_PLUS, [[f.x + MODULE / 2, y], [f.x + MODULE / 2, y - 16], [q.x + MODULE / 2, y - 16]], undefined, 1.2);
      }
      const cx = f.x + f.w / 2, from = f.y + f.h - SCREW;
      this.wire(PE, [[cx, from], [cx, from + 16]], PE_STRIPE, 1.6);
      text(pen, "PE", cx, from + 21, 4.5, PE);
    });
    // Solar strings: from the bottom terminals down under the enclosure and right to the label
    const end = dc.box.x + dc.box.w + 10;
    strings.forEach((p, k) => {
      const from = p.y + p.h - SCREW;
      const [lp, lm] = [dc.pvLanes[2 * k], dc.pvLanes[2 * k + 1]];
      this.wire(DC_PLUS, [[p.x + MODULE / 2, from], [p.x + MODULE / 2, lp], [end, lp]]);
      this.wire(DC_MINUS, [[p.x + 1.5 * MODULE, from], [p.x + 1.5 * MODULE, lm], [end, lm]]);
      text(pen, `PV${k + 1} · ${data.texts.pv}`, end + 3, (lp + lm) / 2, LABEL, pen.ink, "left");
    });
    if (battery) this.battery(pen, battery, poles(battery), data);
  }

  // The battery cabinet; "+" and "−" terminals on top under the battery breaker poles, cables to
  // its bottom terminals
  protected battery(pen: Pen, qb: Placed, [xp, xm]: number[], data: NonNullable<PanelData["dc"]>) {
    const { ctx } = pen, r = this.lay.dc!.battery, b = data.battery;
    batteryCabinet(pen, r, data, this.language);
    const from = qb.y + qb.h - SCREW;
    for (const [x, color, sign] of [[xp, DC_PLUS, "+"], [xm, DC_MINUS, "−"]] as const) {
      ctx.fillStyle = color;
      ctx.beginPath(); ctx.roundRect(x - 5, r.y - 6, 10, 7, 1.5); ctx.fill();
      text(pen, sign, x, r.y - 2.6, 6, "#ffffff");
      this.wire(color, [[x, r.y - 6], [x, from]], undefined, THICK_WIRE);
    }
    const box = this.lay.dc!.box;
    // Left of the battery cables: the solar string wires run on the right
    text(pen, `2×${String(b.cable).replace(".", ",")} мм² · ${b.rating} А`, xp - 7, (box.y + box.h + r.y) / 2,
         5.5, pen.ink, "right");
  }

  // Inverter output breaker → input II of the ATS or switch: from the bottom terminals under
  // the rail left into the last two switch modules from below; L (left pole) higher and into
  // the outermost module, N lower and into the next one: the jumpers do not cross
  protected outputJumper(out: Placed, sw: Placed) {
    const y = this.lay.rows[out.row].gutterTop, from = out.y + out.h - SCREW;
    const l = out.x + MODULE / 2, n = out.x + 1.5 * MODULE;
    const tl = sw.x + sw.w - MODULE / 2, tn = sw.x + sw.w - 1.5 * MODULE, into = sw.y + sw.h - SCREW;
    this.wire(N, [[n, from], [n, y + 6.5], [tn, y + 6.5], [tn, into]]);
    this.wire(RESERVE, [[l, from], [l, y + 3], [tl, y + 3], [tl, into]]);
  }
}

// A dark colour gets white text on it
function dark(hex: string): boolean {
  const n = parseInt(hex.replace("#", "").slice(0, 6), 16);
  return 0.299 * (n >> 16) + 0.587 * ((n >> 8) & 255) + 0.114 * (n & 255) < 150;
}
