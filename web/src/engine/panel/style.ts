// Wire widths, colours and lanes of the panel drawing (PanelPainter), panel mm

import type { Row } from "./layout";

export const WIRE = 2.2;   // wire width, panel mm
export const TITLE = 9;
export const THICK_WIRE = WIRE * 1.6;  // battery cables
export const INPUT_WIRE = "#8b4513";
export const RESERVE = "#2e8b57";
export const MASTER = "#c77700";  // busbar behind the master switch contactor
export const PE = "#2e8b2e";
export const PE_STRIPE = "#e3c200";  // PE is yellow-green
// The enclosure interior is light in any theme: busbars and the wire underlay inside use light
// theme colours, not screenColor
export const INSIDE_HALO = "#ffffff", COMB = "#5a5a5a";
export const N = "#1f5fbf";
// Phase conductors L1, L2, L3: brown, black, grey (IEC 60445)
export const PHASE: Record<string, string> = { L1: INPUT_WIRE, L2: "#1e1e1e", L3: "#8a8a8a" };
export const PHASES = ["L1", "L2", "L3"] as const;
export const PHASE_BAR = 1.6;     // a thin phase busbar: three of them above a rail
export const PE_BODY = "#3f9b4a";    // PE terminal block body
export const N_BODY = "#2f6fc4";     // N terminal block body
export const ID = 4.4;            // designation on the device plate
// Above the devices: phase busbar, neutral busbar (for RCBOs), backup feed entry
export const L_COMB = 5, N_COMB = 10;
export const approach = (row: Row) => row.devTop - (row.kind === "double" ? 15 : 11);
// Under the shared devices, jumper lanes: input N, input → relay and the shared busbar,
// main network trunk, backup trunk, surge protector PE (below: inverter feed, layout.FEED_LANE)
export const BELOW = { n: 2.5, chain: 5.5, main: 8.5, reserve: 11.5, spd: 14.5 } as const;
// Trunks along the left wall (no group lanes left of the devices); master switch contactor
// outputs: of the main bus (KM2) and of the backup one (KM3)
export const TRUNK = { n: 10, main: 18, reserve: 26, spd: 4, master: 30, rmaster: 33 } as const;
// Under the shared devices: master switch contactor output lanes, after the others (one phase,
// three phases), below them the inverter feed (layout.feedLane)
export const MASTER_BELOW = { 1: [17, 20], 3: [26, 29] } as const;
// Three phases: busbars above the devices, L1 lowest; under the shared devices a jumper (main
// switch → relay) and a trunk lane per phase, L1 deepest; trunks along the left wall, L1 outermost
export const BUS3 = [5, 7, 9], N_COMB_3 = 12;
export const BELOW3 = { n: 2.5, chain: [9.5, 7, 4.5], main: [19, 16.5, 14], reserve: 21.5, spd: 24 } as const;
export const TRUNK3 = [14, 18, 22];
// Inverter feed: N under L; inverter PE as a trunk along the right wall (PE_TRUNK from it)
export const CORE = 2.5;
export const PE_TRUNK = 8;
export const GROUP_WIRE = 1.4;    // group wire, panel mm: no thicker than the bundle step
export const DC_PLUS = "#c62828", DC_MINUS = "#1e1e1e";  // DC wires: "+" red, "−" black
export const DROP_BAD = "#c62828";  // a 12 V voltage drop above the limit
// Shared RCD block: jumper wires (they run 2.2 mm apart, layout.RCD_LANE), the jumper side of the
// RCD (a step per phase), the output lanes under it (L below the device, N over its bottom edge)
export const RCD_WIRE = 1.6;
export const RCD_SIDE = { x: 1.5, step: 1.8, l: 1, lStep: 1.5, n: 2.2 } as const;
export const BRACKET = "#3a3a3a", BRACKET_TEXT = 4;
