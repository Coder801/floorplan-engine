// --- Panel front view (key panel of the "Panel" sheet page) ---

export interface PanelModel {
  id: string;           // «generic.breaker»
  brand: string;
  series: string;
  modules: number;
  width: number;        // mm
  height: number;       // mm
  style: string;        // how to draw: breaker, diff, rcd, relay, spd, changeover, ats, input, feed
  body: string;
  lever: string;
  accent?: string;
}

// Panel enclosure from the catalogue (panel_catalog.Enclosure): a real panel, mm
export interface PanelEnclosure {
  id: string;           // "hager.VS212PD"; an on-site one is "fitted.7x12"
  brand: string;
  series: string;
  article: string;      // article; empty for an on-site enclosure
  title: string;        // «Hager Golf VS212PD»
  rows: number;
  per_row: number;      // modules per rail
  width: number;
  height: number;
  depth: number;
  pitch: number;        // rail step
  body: string;
}

export interface PanelDevice {
  id: string;           // QS1, KV1, QF4…
  key: string;          // device:QF4, like the table row keys
  kind: string;
  label: string;        // on the device: "C16 30 мА"
  title: string;
  name?: string;        // full name, no abbreviations, with the poles: "Дифференциальный автомат 1P+N" (absent in old .epd)
  about?: string;       // what it does, one sentence in plain words (absent in old .epd)
  model: PanelModel;
  group?: string;
  feeds?: string[];     // groups under a shared RCD or behind the master switch contactor
  assumed?: boolean;
  reserve?: boolean;
  master?: boolean;     // behind the master switch contactor (a contactor itself: master and its bus)
  row?: number;         // enclosure rail from the top, from 0
  phase?: string;       // three phases: L1, L2, L3 or 3P (all three)
}

export interface PanelGroup {
  purpose: string;
  purpose_assumed: boolean;
  cable: string;
  cable_assumed?: boolean;  // cable type not in the model: by the point kinds (absent in old .epd)
  power: number;        // W
  current: number;      // A
  assumed: boolean;
  loads: number;
  color: string | null;
  split_of: string | null;  // a line of an overloaded group split on the panel (QF8.2)
  phase?: string;       // three phases: L1, L2, L3 or 3P
}

// Device stickers (key panel.stickers, sheets/stickers.py): sizes in mm, text as curves
export interface PanelSticker {
  id: string;           // QF12
  row: number;          // rail
  title: string;        // full purpose
  icon: string;         // key in icons
  number: string;       // SVG paths of the text, in sticker mm
  name: string;
  short_id: string;     // the line number alone: 12; QS1 stays QS1
  short_number: string;  // its SVG path
  color: string;        // group colour; a device without a group is neutral
  on_color: string;     // number on that colour
}

export interface PanelStickers {
  width: number;
  height: number;
  pad: number;
  rule_y: number;
  band: string;         // SVG path of the band under the number, colour stickers
  icon: { x: number; y: number; size: number; stroke: number };
  items: PanelSticker[];
  icons: Record<string, string[]>;  // SVG paths in a 24-unit box
}

// Battery box at a hybrid inverter (key panel.dc): battery breaker, solar strings
export interface PanelDc {
  enclosure: PanelEnclosure;
  devices: PanelDevice[];
  battery: { voltage: number; voltage_assumed: boolean; capacity: number | null; power: number;
             power_assumed: boolean; current: number; rating: number; cable: number };
  pv_strings: number;
  texts: { title: string; battery: string; pv: string; kwh?: string };  // kwh is missing in an old .epd
}

// 12 V line from an LED supply in the LED box to its output (key panel.led.lines); length,
// cable and drop come from the wiring and are missing without it
export interface PanelLedLine {
  device: string;       // G1
  point: string;        // LED output id
  title?: string;       // what it lights — room: "Підсвітка кухні — Зал-вітальня" (absent in an older .epd)
  group: string;        // breaker that feeds the supply
  color: string | null; // group colour
  metres: number;       // strip, m
  metres_assumed: boolean;  // strip not described: the default length
  power: number;        // W
  power_assumed: boolean;
  supply: number;       // supply rating, W
  current: number;      // strip current at 12 V, A
  length?: number;      // line, m
  cable?: string;       // "2x2.5"
  drop?: number;        // voltage drop, %
  drop_ok?: boolean;
}

// LED supplies box under the panel (key panel.led, led_supply "board"): a supply per LED output
export interface PanelLed {
  enclosure: PanelEnclosure;
  devices: PanelDevice[];
  voltage: number;
  drop_max: number;     // %
  lines: PanelLedLine[];  // in device order
  texts: { title: string; strip: string; from: string };  // strip "лента {m} м", from "питание от {g}"
}

export interface PanelData {
  name: string;
  phases: number;
  phase_loads?: Record<string, number>;  // three phases: installed power by phase, W
  scheme: "economy" | "standard" | "premium";
  input: { label: string; assumed: boolean };
  enclosure?: PanelEnclosure | null;  // missing means an on-site enclosure (old .epd)
  devices: PanelDevice[];
  groups: Record<string, PanelGroup>;
  totals: { installed: number; demand: number; calculated: number; current: number; modules: number };
  warnings: { severity: string; text: string; group: string | null }[];
  stickers?: PanelStickers;  // an older .epd has none
  texts: { title: string; grid: string; reserve: string; master?: string };
  // to is where LOAD arrives (the QS3 output breaker or the switch directly), switch is the ATS
  // KM1 or the switch SA1: from QS3 into its input II
  external?: { id: string; kind: string; title: string; to: string; switch?: string; feed: string | null };
  dc?: PanelDc;
  led?: PanelLed;       // an older .epd has none
}
