// Cable passes for the tests and the Storybook stories: the shape of the sleeves key of a pass
// card (docs/epd-format.md, "objects")

import type { PassSleeves, SleeveCable } from "@/shared/types";

export const COLORS: Record<string, string> = { QF1: "#d4a72c", QF2: "#4e79a7", QF3: "#f28e2b", QF4: "#59a14f" };

const flat = (id: number, group: string, mark = "3x2.5"): SleeveCable => ({ key: `wire:wire_${id}`, group, mark, shapes: ["flat"] });

// Over a door: two sleeves, a full Ø40 and a Ø25 with the rest; a line of two cables among them
export const doorPass = (over: Partial<PassSleeves> = {}): PassSleeves => ({
  circuit: "power", wall_mm: 120, wall_assumed: false, out_mm: 10,
  items: [
    { d: 40, inner: 36.7, by_section: false,
      cables: [flat(1, "QF1"), flat(2, "QF2", "3x1.5"), flat(3, "QF3"), flat(4, "QF4", "3x1.5"),
               { key: "wire:wire_5", group: "QF2", mark: "3x1.5+2x1.5", shapes: ["flat", "flat"] }] },
    { d: 25, inner: 22.7, by_section: false, cables: [flat(6, "QF3"), flat(7, "QF1", "3x1.5")] },
  ],
  ...over,
});

// Internet and TV through a partition by the floor
export const lowPass = (): PassSleeves => ({
  circuit: "low", wall_mm: 0, wall_assumed: false, out_mm: 10,
  items: [{ d: 20, inner: 17.6, by_section: false, cables: [
    { key: "wire:wire_8", group: "LAN", mark: "UTP cat.6", shapes: ["round"] },
    { key: "wire:wire_9", group: "TV", mark: "RG-6", shapes: ["round"] },
  ] }],
});
