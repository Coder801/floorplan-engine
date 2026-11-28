// The cards of a wiring page for the route tests and stories: the panel feeds К1 (lightBox), К1
// sends a cable on to К2, К2 — to the socket №5 and on to К3, К3 — to the socket №10; К3 has no
// joints worked out. A line straight from the panel to a point is on no box card

import type { BoxData, ObjectCard } from "@/shared/types";
import { branch, lightBox } from "@/widgets/BoxScheme/mock";

const card = (box: BoxData): ObjectCard => ({ title: `Коробка ${box.label}`, rows: [], box });

export const routeCards = (): Record<string, ObjectCard> => ({
  "box:box_1": card(lightBox()),
  "box:box_2": card({
    label: "К2", size: "100×100", mm: [100, 100],
    in: { key: "wire:wire_9", from: "К1", from_key: "box:box_1", group: "QF1", mark: "3x1.5", length_m: 2.4 },
    out: [
      { key: "wire:wire_11", to: "К3", to_key: "box:box_3", kind: "box", point_type: null, number: null, group: "QF1", mark: "3x1.5", length_m: 3.1 },
      branch(2, { key: "wire:wire_10", length_m: 1.2 }),
    ],
  }),
  "box:box_3": card({
    label: "К3", size: "80×80", mm: [80, 80],
    in: { key: "wire:wire_11", from: "К2", from_key: "box:box_2", group: "QF1", mark: "3x1.5", length_m: 3.1 },
    out: [branch(7, { key: "wire:wire_12", length_m: 0.8 })],
    wires: null,
  }),
  "wire:wire_12": { title: "QF1: К3 → Розетка, Балкон", rows: [] },
  "wire:wire_20": { title: "QF2: ЩР → Розетка, Кухня", rows: [] },
});
