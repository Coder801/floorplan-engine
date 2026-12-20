// Three cables on one pad of the wiring sheet: two lighting lines and a socket line
import { PageIndex } from "@/shared/page";
import { page } from "@/shared/testData";

export const COLORS: Record<string, string> = { QF1: "#d9822b", QF4: "#2b7bd9" };

export const KEYS = ["wire:w1", "wire:w2", "wire:w3"];

export const stackIndex = () => new PageIndex(page({
  stage: "wiring",
  objects: {
    "wire:w1": { title: "QF1: К1 → Светильник, Кухня", rows: [["Кабель", "3×1,5"]], brief: { title: "Кухня: к светильнику", rows: [] } },
    "wire:w2": { title: "QF1: К1 → Бра, Кухня", rows: [["Кабель", "3×1,5"]] },
    "wire:w3": { title: "QF4: К2 → Розетка, Кухня", rows: [["Кабель", "3×2,5"]] },
    "wire:w9": { title: "QF4: щит → К2", rows: [] },
  },
  chains: { "wire:w3": ["wire:w3", "point:s1", "box:b2", "wire:w9"] },
  groups: { QF1: ["wire:w1", "wire:w2"], QF4: ["wire:w3", "wire:w9", "box:b2", "point:s1"] },
}));
