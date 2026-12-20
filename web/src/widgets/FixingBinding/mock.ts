// Fixing bindings as the build writes them (epd/fixing_cards.py), for the tests and the stories

import type { FixingData } from "@/shared/types";

const base = { room: "kitchen", surface: "ceiling" as const, row: "Р3", axis: "h", offset: 1450, first: 300, step: 500, count: 8, x_from: "1.A", y_from: "1.B" };

export const row = (over: Partial<FixingData> = {}): FixingData => ({ ...base, ...over });

export const spot = (over: Partial<FixingData> = {}): FixingData => ({
  ...base, spot: "Р3.2", x: 800, y: 1450, items: ["cable_pad", "cable_pad"],
  lines: ["wire_1", "wire_3", "wire_5", "wire_2", "wire_4"], stacks: [["wire_1", "wire_3", "wire_5"], ["wire_2", "wire_4"]], ...over,
});

export const clipSpot = (over: Partial<FixingData> = {}): FixingData =>
  spot({ items: ["conduit_clip.20", "conduit_clip.20", "conduit_clip.25"], lines: ["wire_1", "wire_2", "wire_3"], stacks: [], ...over });

export const drop = (over: Partial<FixingData> = {}): FixingData => ({
  room: "kitchen", surface: "wall", wall: "1.C", elevation: "elevation:kitchen.w3", x: 1200,
  heights: [2700, 2200, 1700], count: 2, item: "dowel_clamp", lines: ["wire_1", "wire_2"], ...over,
});
