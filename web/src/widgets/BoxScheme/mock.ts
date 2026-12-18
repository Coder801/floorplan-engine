// Junction boxes for the tests and the Storybook stories: the shape of the box key of a box card
// (docs/epd-format.md, "objects")

import type { BoxBranch, BoxCore, BoxCoreEnd, BoxData, BoxJoint, CoreColor, CoreRole } from "@/shared/types";

export const COLORS: Record<string, string> = { QF1: "#f28e2b", QF2: "#d4a72c", QF5: "#4e79a7" };

const POINTS: [string, string, number][] = [
  ["Вимикач, Коридор", "switch", 3], ["Світильник, Коридор", "light", 4], ["Розетка, Зал", "socket", 5],
  ["Розетка подвійна, Зал", "socket", 6], ["Світильник, Зал", "light", 7], ["Вимикач прохідний, Зал", "pass_switch", 8],
  ["LED-стрічка, Зал", "led_strip", 9], ["Розетка, Балкон", "socket", 10],
];

// Past the eight points the list repeats with other numbers (№13, №14…): each cable its own point
export const branch = (i: number, over: Partial<BoxBranch> = {}): BoxBranch => {
  const [to, type, base] = POINTS[i % POINTS.length];
  const n = base + 10 * Math.floor(i / POINTS.length);
  return {
    key: `wire:wire_${i + 2}`, to, to_key: `point:p${n}`, kind: "point", point_type: type, number: n,
    group: "QF1", mark: "3x1.5", length_m: 1.6 + i * 0.7, ...over,
  };
};

export const boxData = (over: Partial<BoxData> = {}): BoxData => ({
  label: "К1", size: "100×100", mm: [100, 100],
  in: { key: "wire:wire_1", from: "ЩР", from_key: "board", group: "QF1", mark: "3x1.5", length_m: 3.9 },
  out: [
    branch(0),
    branch(1),
    { key: "wire:wire_9", to: "К2", to_key: "box:box_2", kind: "box", point_type: null, number: null, group: "QF1", mark: "3x1.5", length_m: 2.4 },
    branch(2, { group: "QF5", mark: "3x2.5" }),
  ],
  ...over,
});

// Ten cables out: the upper end of what the card is laid out for
export const manyOuts = (): BoxData => boxData({ out: Array.from({ length: 10 }, (_, i) => branch(i, i === 7 ? { number: null } : {})) });

// The joints by core (key wires): the colours of the cores and what each joins
const core = (color: CoreColor, role: CoreRole | null, over: Partial<BoxCore> = {}): BoxCore => ({ color, role, ...over });
const end = (cable: string, color: CoreColor): BoxCoreEnd => ({ cable, color });
const LINE = [core("brown", "L"), core("blue", "N"), core("yellow_green", "PE")];
// To a one-gang switch: the phase down the brown core, the switched one back up the blue core
// with brown heat shrink
const TO_SWITCH = [core("brown", "L"), core("blue", "SW", { key: 1, remark: "brown" }), core("yellow_green", "PE")];
const TO_LIGHT = (key = 1) => [core("brown", "SW", { key }), core("blue", "N"), core("yellow_green", "PE")];

// A light box: the feed from the panel, a one-gang switch №3, a light №4 and on to box К2
export const lightBox = (over: Partial<BoxData> = {}): BoxData => ({
  label: "К1", size: "100×100", mm: [100, 100],
  in: { key: "wire:wire_1", from: "ЩР", from_key: "board", group: "QF1", mark: "3x1.5", length_m: 3.9 },
  out: [
    { key: "wire:wire_9", to: "К2", to_key: "box:box_2", kind: "box", point_type: null, number: null, group: "QF1", mark: "3x1.5", length_m: 2.4 },
    branch(0),
    branch(1),
  ],
  wires: {
    cores: { "wire:wire_1": LINE, "wire:wire_9": LINE, "wire:wire_2": TO_SWITCH, "wire:wire_3": TO_LIGHT() },
    joints: [
      { role: "L", ends: [end("wire:wire_1", "brown"), end("wire:wire_2", "brown"), end("wire:wire_9", "brown")] },
      { role: "N", ends: [end("wire:wire_1", "blue"), end("wire:wire_3", "blue"), end("wire:wire_9", "blue")] },
      { role: "PE", ends: ["wire:wire_1", "wire:wire_2", "wire:wire_3", "wire:wire_9"].map((c) => end(c, "yellow_green")) },
      { role: "SW", key: 1, switch: "point:p3", assumed: false, ends: [end("wire:wire_2", "blue"), end("wire:wire_3", "brown")] },
    ],
    spare: [],
    warnings: [],
  },
  ...over,
});

// A small 80×80 box of three lines: the light box without the cable on to К2
export const smallBox = (): BoxData => {
  const box = lightBox({ size: "80×80", mm: [80, 80] });
  const gone = "wire:wire_9";
  const { [gone]: _, ...cores } = box.wires!.cores;
  const joints = box.wires!.joints.map((j) => ({ ...j, ends: j.ends.filter((e) => e.cable !== gone) }));
  return { ...box, out: box.out.filter((c) => c.key !== gone), wires: { ...box.wires!, cores, joints } };
};

// A two-gang switch №3 on a 4x1.5 (brown phase, black and grey keys, yellow-green earth): key 1
// to the light №4, key 2 to the light №7 — which key is which is assumed. The light №7 has no
// earth terminal: its yellow-green core is spare. The pass switch №8 and its light are in different boxes
export const twoGangBox = (): BoxData => lightBox({
  out: [branch(0, { mark: "4x1.5" }), branch(1), branch(4)],
  wires: {
    cores: {
      "wire:wire_1": LINE,
      "wire:wire_2": [core("brown", "L"), core("black", "SW", { key: 1 }), core("grey", "SW", { key: 2 }), core("yellow_green", "PE")],
      "wire:wire_3": TO_LIGHT(1), "wire:wire_6": [...TO_LIGHT(2).slice(0, 2), core("yellow_green", null)],
    },
    joints: [
      { role: "L", ends: [end("wire:wire_1", "brown"), end("wire:wire_2", "brown")] },
      { role: "N", ends: [end("wire:wire_1", "blue"), end("wire:wire_3", "blue"), end("wire:wire_6", "blue")] },
      { role: "PE", ends: [end("wire:wire_1", "yellow_green"), end("wire:wire_2", "yellow_green"), end("wire:wire_3", "yellow_green")] },
      { role: "SW", key: 1, switch: "point:p3", assumed: true, ends: [end("wire:wire_2", "black"), end("wire:wire_3", "brown")] },
      { role: "SW", key: 2, switch: "point:p3", assumed: true, ends: [end("wire:wire_2", "grey"), end("wire:wire_6", "brown")] },
    ],
    spare: [end("wire:wire_6", "yellow_green")],
    warnings: [{ code: "switched_elsewhere", switch: "point:p8" }],
  },
});

// Light from three places, each switch on two 2x1.5 (decision 2026-12-18): pass switch A №3 —
// cable 1 brown L, blue spare, cable 2 brown T1, blue T2; the intermediate switch №5 — cable 1
// brown T1, blue T2 (in from A), cable 2 brown T1', blue T2' (out to B); pass switch B №8 —
// cable 1 brown switched phase to the light №4, blue spare, cable 2 brown T1', blue T2'. A blue
// core as a traveller gets brown heat shrink
export const crossBox = (): BoxData => {
  const pair = "2x1.5+2x1.5";
  const a = branch(0, { mark: pair });
  const cross = branch(2, { to: "Вимикач перехресний, Зал", point_type: "cross_switch", mark: pair });
  const b = branch(5, { mark: pair });
  const two = (one: [BoxCore, BoxCore], second: [BoxCore, BoxCore]) =>
    [...one.map((c) => ({ ...c, part: 1 })), ...second.map((c) => ({ ...c, part: 2 }))];
  const blue = (role: CoreRole | null) => core("blue", role, role ? { remark: "brown" } : {});
  const p = (cable: string, color: CoreColor, part: number): BoxCoreEnd => ({ cable, color, part });
  return lightBox({
    out: [a, cross, b, branch(1)],
    wires: {
      cores: {
        "wire:wire_1": LINE,
        [a.key]: two([core("brown", "L"), blue(null)], [core("brown", "T1"), blue("T2")]),
        [cross.key]: two([core("brown", "T1"), blue("T2")], [core("brown", "T1'"), blue("T2'")]),
        [b.key]: two([core("brown", "SW", { key: 1 }), blue(null)], [core("brown", "T1'"), blue("T2'")]),
        "wire:wire_3": TO_LIGHT(),
      },
      joints: [
        { role: "L", ends: [end("wire:wire_1", "brown"), p(a.key, "brown", 1)] },
        { role: "N", ends: [end("wire:wire_1", "blue"), end("wire:wire_3", "blue")] },
        { role: "PE", ends: [end("wire:wire_1", "yellow_green"), end("wire:wire_3", "yellow_green")] },
        { role: "SW", key: 1, switch: "point:p8", ends: [p(b.key, "brown", 1), end("wire:wire_3", "brown")] },
        { role: "T1", switch: "point:p3", ends: [p(a.key, "brown", 2), p(cross.key, "brown", 1)] },
        { role: "T2", switch: "point:p3", ends: [p(a.key, "blue", 2), p(cross.key, "blue", 1)] },
        { role: "T1'", switch: "point:p3", ends: [p(cross.key, "brown", 2), p(b.key, "brown", 2)] },
        { role: "T2'", switch: "point:p3", ends: [p(cross.key, "blue", 2), p(b.key, "blue", 2)] },
      ],
      spare: [p(a.key, "blue", 1), p(b.key, "blue", 1)],
      warnings: [],
    },
  });
};

// A socket box: the feed 3x2.5 and three sockets on, phase, neutral and earth joined
export const socketBox = (): BoxData => {
  const outs = [branch(2, { group: "QF5", mark: "3x2.5" }), branch(3, { group: "QF5", mark: "3x2.5" }), branch(7, { group: "QF5", mark: "3x2.5" })];
  const cables = ["wire:wire_20", ...outs.map((c) => c.key)];
  return lightBox({
    in: { key: "wire:wire_20", from: "ЩР", from_key: "board", group: "QF5", mark: "3x2.5", length_m: 7.2 },
    out: outs,
    wires: {
      cores: Object.fromEntries(cables.map((c) => [c, LINE])),
      joints: (["L", "N", "PE"] as const).map((role, i) => ({ role, ends: cables.map((c) => end(c, LINE[i].color)) })),
      spare: [],
      warnings: [],
    },
  });
};

// Ten cables out with their joints: switches (a phase down, the switched phase back with heat
// shrink) take the lights and the LED strip by turns, the sockets share the phase. A joint has two
// ends or more (the contract): a switch left with no light gives its switched core to spare
export const manyWires = (): BoxData => {
  const box = manyOuts();
  const feed = box.in!.key;
  const kind = (c: BoxBranch) => (c.point_type?.includes("switch") ? "switch" : c.point_type === "socket" ? "socket" : "light");
  const switches = box.out.filter((c) => kind(c) === "switch");
  const cores: Record<string, BoxCore[]> = { [feed]: LINE };
  const sw: BoxJoint[] = switches.map((s) => ({ role: "SW", key: 1, switch: s.to_key, assumed: false, ends: [end(s.key, "blue")] }));
  let lights = 0;
  box.out.forEach((c) => {
    const k = kind(c);
    cores[c.key] = k === "switch" ? TO_SWITCH : k === "socket" ? LINE : TO_LIGHT();
    if (k === "light") sw[lights++ % sw.length].ends.push(end(c.key, "brown"));
  });
  const all = [feed, ...box.out.map((c) => c.key)];
  const role = (r: CoreRole, color: CoreColor) =>
    ({ role: r, ends: all.filter((k) => cores[k].some((x) => x.role === r && x.color === color)).map((k) => end(k, color)) });
  const joints = [role("L", "brown"), role("N", "blue"), role("PE", "yellow_green"), ...sw];
  return {
    ...box, size: "190×140", mm: [190, 140],
    wires: { cores, joints: joints.filter((j) => j.ends.length > 1), spare: joints.filter((j) => j.ends.length === 1).flatMap((j) => j.ends), warnings: [] },
  };
};
