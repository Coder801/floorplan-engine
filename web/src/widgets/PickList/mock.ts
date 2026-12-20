// Pages for the chooser stories and tests: cables of a stack on one pad (wiring sheet, groups with
// their colours; two of them out of box К3, which also has its feed), eight of them for "N more",
// and two lanes of a ceiling view

import type { BoxBranch, ObjectCard, Page } from "@/shared/types";

export const COLORS: Record<string, string> = { QF3: "#4e79a7", QF4: "#f28e2b", QF6: "#59a14f", QF8: "#e15759" };

const wire = (group: string, from: string, to: string, cable: string): ObjectCard => ({
  title: `${group}: ${from} → ${to}`,
  rows: [["Автомат (группа)", group], ["Кабель", cable]],
  brief: { title: `${from} → ${to}`, rows: [] },
});

const STACK: [string, string, string, string, string][] = [
  ["wire:w12", "QF4", "К3", "Розетка 12, Кухня", "3x2.5"],
  ["wire:w13", "QF4", "К3", "Розетка 13, Кухня", "3x2.5"],
  ["wire:w7", "QF3", "Выключатель 4", "Светильник 9, Коридор", "3x1.5"],
  ["wire:w21", "QF8", "Щит", "Варочная панель, Кухня", "3x6"],
  ["wire:w22", "QF6", "К5", "Розетка 2, Спальня", "3x2.5"],
  ["wire:w23", "QF6", "К5", "Розетка 3, Спальня", "3x2.5"],
  ["wire:w24", "QF6", "К5", "Розетка 4, Спальня", "3x2.5"],
  ["wire:w25", "QF6", "К5", "Розетка 5, Спальня", "3x2.5"],
];

export const stackKeys = (n = 4) => STACK.slice(0, n).map(([k]) => k);
export const FEED = "wire:w11";  // into box К3

// Box К3 knows its feed and two of the cables of the stack: rows with the point numbers
const out = (key: string, to: string, number: number, length: number): BoxBranch => ({
  key, group: "QF4", mark: "3x2.5", length_m: length, to, to_key: `point:s${number}`, kind: "point", point_type: "socket", number,
});
const BOX_K3: ObjectCard = {
  title: "Коробка К3", rows: [],
  box: {
    label: "К3", size: "100×100",
    in: { key: "wire:w11", group: "QF4", mark: "3x2.5", length_m: 9.6, from: "ЩР", from_key: "board" },
    out: [out("wire:w12", "Розетка, Кухня", 12, 4.2), out("wire:w13", "Розетка, Кухня", 13, 5.75)],
  },
};

export const wiringPage = (): Page => ({
  name: "Проводка", format: "A3", size: [420, 297], background: "#ffffff", stage: "wiring", items: [],
  objects: {
    ...Object.fromEntries(STACK.map(([k, g, from, to, cable]) => [k, wire(g, from, to, cable)])),
    "box:b3": BOX_K3, "wire:w11": wire("QF4", "ЩР", "К3", "3x2.5"),
  },
  groups: STACK.reduce<Record<string, string[]>>((out, [k, g]) => ({ ...out, [g]: [...(out[g] ?? []), k] }), {}),
});

export const ceilingPage = (): Page => ({
  name: "Развёртки", format: "A3", size: [420, 297], background: "#ffffff", stage: "elevations", items: [],
  objects: {
    "lane:k.ceiling.wire_68": wire("QF6", "4 · Выключатель", "5 · Вывод для подсветки", "3x1.5+2x1.5"),
    "lane:k.ceiling.wire_70": wire("QF13", "К7", "Розетка, Санузел", "3x2.5"),
  },
  ceilings: [{
    key: "elevation:k.ceiling", plane: "ceiling", lines: [
      { key: "lane:k.ceiling.wire_68", group: "QF6", color: "#59a14f", from: "4 · Выключатель", to: "5 · Вывод для подсветки", mark: "3x1.5+2x1.5", length: 2519 },
      { key: "lane:k.ceiling.wire_70", group: "QF13", color: null, from: "К7", to: "Розетка, Санузел", mark: "3x2.5", length: 1888 },
    ],
  }],
});
