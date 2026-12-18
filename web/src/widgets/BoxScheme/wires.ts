// What the box scheme reads from the wires key of a box card (docs/epd-format.md, "objects"): the
// joints with their ends tied to the cables of the box (the feed, a cable out by its point
// number), the switch of a key, the heat-shrink marks and the spare cores. Pure functions over the
// build's data: what joins what is worked out by the build, nothing is counted here

import type { BoxBranch, BoxCore, BoxCoreEnd, BoxData, BoxJoint, BoxWiresWarning, CoreColor, CoreRole } from "@/shared/types";

// A core end with what it belongs to: the feed (branch null) or a cable out of the box
export interface WireEnd {
  cable: string;
  color: CoreColor;
  part: number | null;         // the cable of a line of several, from 1; null — a line of one cable
  feed: boolean;
  branch: BoxBranch | null;    // the cable out; null for the feed or a cable the box does not list
  remark: CoreColor | null;    // heat shrink of this colour on the end
}

export interface WireNode {
  id: string;                  // React key: the place in the list and the role
  role: CoreRole;
  key: number | null;
  keys: number;                // keys of the same switch in this box: one — no key number shown
  assumed: boolean;
  switchKey: string | null;    // point:<id>
  switchBranch: BoxBranch | null;  // the cable to that switch, when it leaves this box
  ends: WireEnd[];
  cables: string[];            // cables of the joint, each once: what to light on the sheet
}

export interface WireList {
  nodes: WireNode[];
  spare: WireEnd[];
  marked: WireEnd[];           // ends with heat shrink, each once
  warnings: (BoxWiresWarning & { branch: BoxBranch | null })[];  // branch — the cable to its switch or point
}

const coreOf = (cores: Record<string, BoxCore[]>, e: BoxCoreEnd): BoxCore | undefined =>
  cores[e.cable]?.find((c) => c.color === e.color && (c.part ?? null) === (e.part ?? null));

// One core of the box: its cable, the cable of the line (part) and its colour
export const coreKey = (e: { cable: string; color: string; part?: number | null }): string =>
  `${e.cable}|${e.part ?? ""}|${e.color}`;

// The joints of a box, or null when the build did not work them out (wires null or absent)
export function readWires(box: BoxData): WireList | null {
  const w = box.wires;
  if (!w) return null;
  const byKey = new Map(box.out.map((c) => [c.key, c]));
  const byTarget = new Map(box.out.map((c) => [c.to_key, c]));
  const end = (e: BoxCoreEnd): WireEnd => ({
    cable: e.cable, color: e.color, part: e.part ?? null, feed: e.cable === box.in?.key, branch: byKey.get(e.cable) ?? null,
    remark: coreOf(w.cores, e)?.remark ?? null,
  });
  const keysOf = (sw: string | undefined) =>
    new Set(w.joints.filter((j) => j.role === "SW" && j.switch === sw).map((j) => j.key ?? 0)).size;
  const node = (j: BoxJoint, i: number): WireNode => {
    const ends = j.ends.map(end);
    return {
      id: `${i}:${j.role}`,
      role: j.role, key: j.key ?? null, keys: j.role === "SW" ? keysOf(j.switch) : 1, assumed: !!j.assumed,
      switchKey: j.switch ?? null, switchBranch: (j.switch && byTarget.get(j.switch)) || null,
      ends, cables: [...new Set(ends.map((e) => e.cable))],
    };
  };
  const nodes = w.joints.map(node);
  const spare = w.spare.map(end);
  const seen = new Set<string>();
  const marked = [...nodes.flatMap((n) => n.ends), ...spare].filter((e) => {
    const k = coreKey(e);
    if (!e.remark || seen.has(k)) return false;
    seen.add(k);
    return true;
  });
  const warnings = w.warnings.map((x) => {
    const of = x.switch ?? x.point;
    return { ...x, branch: (of && byTarget.get(of)) || null };
  });
  return { nodes, spare, marked, warnings };
}

// Cables of the spare cores, each once: what the "insulate" row lights
export const spareCables = (list: WireList): string[] => [...new Set(list.spare.map((e) => e.cable))];
